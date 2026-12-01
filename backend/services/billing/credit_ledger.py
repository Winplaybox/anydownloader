"""Track provenance for v2 credits while retaining the existing append-only ledger."""
import calendar
import datetime as dt
import time

from backend.services import auth_service as auth


def init(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS ovd_credit_lots (
      id TEXT PRIMARY KEY, payment_id TEXT NOT NULL, user_id TEXT NOT NULL,
      remaining INTEGER NOT NULL CHECK (remaining>=0), starts_at REAL NOT NULL, ends_at REAL, state TEXT NOT NULL)""")
    conn.execute("CREATE INDEX IF NOT EXISTS ovd_lots_user ON ovd_credit_lots(user_id,state,ends_at)")
    conn.execute("""CREATE TABLE IF NOT EXISTS ovd_debit_allocations (
      job_id TEXT NOT NULL, lot_id TEXT NOT NULL, amount INTEGER NOT NULL, PRIMARY KEY(job_id,lot_id))""")


def add_months(epoch, count):
    date = dt.datetime.fromtimestamp(epoch, tz=dt.timezone.utc)
    year, month = divmod(date.year * 12 + date.month - 1 + count, 12)
    return date.replace(year=year, month=month+1, day=min(date.day, calendar.monthrange(year, month+1)[1])).timestamp()


def monthly_renewal_start(conn, subscription):
    lot = conn.execute("""SELECT l.ends_at FROM ovd_credit_lots l JOIN payment_grants p ON p.payment_id=l.payment_id
        WHERE p.subscription_id=? ORDER BY l.starts_at DESC LIMIT 1""", (subscription,)).fetchone()
    return lot["ends_at"] if lot else None


def schedule(conn, user, payment, offer, now, next_billing_at=None, period_start=None):
    cadence = offer["cadence"]
    months = 12 if cadence == "yearly" else 1
    for n in range(months):
        starts = period_start if period_start is not None else now if n == 0 else add_months(now, n)
        ends = add_months(starts, 1) if cadence == "monthly" else add_months(now, n+1) if cadence == "yearly" else None
        if cadence == "monthly" and next_billing_at and next_billing_at > starts:
            ends = next_billing_at
        lot = f"{payment}:{n}"
        active = starts <= now
        conn.execute("INSERT INTO ovd_credit_lots VALUES (?,?,?,?,?,?,?)",
                     (lot, payment, user, offer["credits"], starts, ends, "active" if active else "pending"))
        if active:
            auth._change_balance(conn, "user", user, offer["credits"], "payment_grant", payment, "OVD v2 " + offer["name"])


def sync_monthly_expiry(conn, subscription, next_billing_at, period_start, event_at):
    conn.execute("""UPDATE ovd_credit_lots SET ends_at=? WHERE state IN ('active','pending') AND starts_at<?
      AND id=(SELECT l.id FROM payment_grants p JOIN ovd_credit_lots l ON l.id=p.payment_id || ':0'
        WHERE p.subscription_id=? AND p.status='granted'
          AND (l.starts_at=? OR (l.starts_at<=p.created_at AND p.created_at>=? AND p.created_at<=?))
        ORDER BY (l.starts_at=?) DESC, p.created_at DESC LIMIT 1)""",
                 (next_billing_at, next_billing_at, subscription, period_start, period_start, event_at, period_start))


def refresh(conn, user, now=None):
    now = now if now is not None else time.time()
    for lot in conn.execute("""SELECT * FROM ovd_credit_lots WHERE user_id=? AND
        ((state='active' AND ends_at<=?) OR (state='pending' AND starts_at<=?)) ORDER BY starts_at""", (user,now,now)).fetchall():
        expired = lot["ends_at"] is not None and lot["ends_at"] <= now
        if expired:
            if lot["state"] == "active" and lot["remaining"]:
                remove(conn,user,lot["remaining"],"v2_credit_expiry",lot["id"])
            conn.execute("UPDATE ovd_credit_lots SET state='expired', remaining=0 WHERE id=?", (lot["id"],))
        else:
            if lot["id"] == f"{lot['payment_id']}:0":
                auth._change_balance(conn,"user",user,lot["remaining"],"payment_grant",lot["payment_id"],"OVD monthly renewal credits")
            else:
                auth._change_balance(conn,"user",user,lot["remaining"],"v2_credit_cycle",lot["id"],"Yearly plan monthly credits")
            conn.execute("UPDATE ovd_credit_lots SET state='active' WHERE id=?", (lot["id"],))


def remove(conn, user, amount, event, ref):
    balance = conn.execute("SELECT credits FROM users WHERE id=?", (user,)).fetchone()["credits"]
    auth._change_balance(conn, "user", user, -min(balance,amount), event, ref, "OVD credit adjustment")


def allocate(conn, user, job, cost):
    if not job:
        return
    for lot in conn.execute("""SELECT id,remaining FROM ovd_credit_lots WHERE user_id=? AND state='active' AND remaining>0
            ORDER BY ends_at IS NULL, ends_at, starts_at""", (user,)).fetchall():
        part = min(cost, lot["remaining"])
        if not part:
            break
        conn.execute("UPDATE ovd_credit_lots SET remaining=remaining-? WHERE id=?", (part,lot["id"]))
        conn.execute("INSERT INTO ovd_debit_allocations VALUES (?,?,?)", (job,lot["id"],part))
        cost -= part


def release(conn, user, job, amount):
    if not job:
        return amount
    rows = conn.execute("""SELECT a.amount,l.id,l.state,l.ends_at FROM ovd_debit_allocations a JOIN ovd_credit_lots l ON l.id=a.lot_id
        WHERE a.job_id=? AND l.user_id=? ORDER BY l.ends_at IS NULL,l.ends_at,l.starts_at""", (job,user)).fetchall()
    lost = 0
    left = amount
    for row in rows:
        part = min(left, row["amount"])
        if row["state"] == "active" and (row["ends_at"] is None or row["ends_at"] > time.time()):
            conn.execute("UPDATE ovd_credit_lots SET remaining=remaining+? WHERE id=?", (part,row["id"]))
        else:
            lost += part
        left -= part
    return amount-lost


def reverse(conn,user,payment):
    remaining = conn.execute("""SELECT COALESCE(SUM(remaining),0) AS credits FROM ovd_credit_lots
      WHERE payment_id=? AND state='active'""", (payment,)).fetchone()["credits"]
    remove(conn,user,remaining,"payment_reversal",payment)
    conn.execute("UPDATE ovd_credit_lots SET state='reversed',remaining=0 WHERE payment_id=?", (payment,))
