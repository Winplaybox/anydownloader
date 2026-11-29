#!/usr/bin/env sh
# Nightly consistent backup of OVD's SQLite databases (users, credits, payments, jobs, autoclip)
# with optional free off-box tarball shipping (rclone, rsync, or scp) and optional GPG encryption.
#
# Cron on the VPS host (local + off-box):
#   17 3 * * * BACKUP_OFFBOX_REQUIRED=1 BACKUP_OFFBOX_DEST=gdrive:ovd-backups /opt/ovd/deploy/backup.sh >> /var/log/ovd-backup.log 2>&1
#
# Optional environment variables (keep credentials on the VPS with chmod 600, never in git):
#   BACKUP_DIR                 Local backup dir (default: /opt/ovd-backups)
#   KEEP_DAYS                  Local retention in days, 0 disables prune (default: 14)
#   BACKUP_OFFBOX_DEST         Off-box destination (e.g. gdrive:ovd-backups or user@host:/backups/ovd)
#   BACKUP_OFFBOX_MODE         Off-box transport: rclone | rsync | scp (default: rclone)
#   BACKUP_OFFBOX_REQUIRED     Set to 1 to fail if BACKUP_OFFBOX_DEST is unset (default: 0)
#   OFFBOX_KEEP_DAYS           Remote rclone retention in days, 0 disables prune (default: KEEP_DAYS)
#   BACKUP_GPG_PASSPHRASE_FILE Path to a chmod 600 passphrase file for AES-256 symmetric encryption
#   BACKUP_SSH_KEY             Optional chmod 600 SSH private key path for rsync/scp
#   BACKUP_SSH_PORT            Optional SSH port (1-65535) for rsync/scp
set -eu
umask 077

cd "$(dirname "$0")/.."

STAMP=$(date -u +%Y%m%dT%H%M%SZ)
DEST=${BACKUP_DIR:-/opt/ovd-backups}
KEEP_DAYS=${KEEP_DAYS:-14}
OFFBOX_DEST=${BACKUP_OFFBOX_DEST:-}
OFFBOX_MODE=${BACKUP_OFFBOX_MODE:-rclone}
OFFBOX_REQUIRED=${BACKUP_OFFBOX_REQUIRED:-0}
OFFBOX_KEEP_DAYS=${OFFBOX_KEEP_DAYS:-$KEEP_DAYS}
GPG_PASSFILE=${BACKUP_GPG_PASSPHRASE_FILE:-}
SSH_KEY=${BACKUP_SSH_KEY:-}
SSH_PORT=${BACKUP_SSH_PORT:-}

is_uint() {
    case "$1" in
        ''|*[!0-9]*) return 1 ;;
        *) return 0 ;;
    esac
}

check_private_file() {
    _file=$1
    _label=$2
    if [ ! -f "$_file" ] || [ ! -r "$_file" ] || [ ! -s "$_file" ]; then
        echo "backup FAILED: $_label must be a readable non-empty file: $_file" >&2
        exit 1
    fi
    _perms=$(ls -lLd "$_file" | awk '{print $1}')
    case "$_perms" in
        ????------*) ;;
        *)
            echo "backup FAILED: $_label must not be group- or world-accessible (run chmod 600): $_file" >&2
            exit 1
            ;;
    esac
}

if ! is_uint "$KEEP_DAYS"; then
    echo "backup FAILED: KEEP_DAYS must be a non-negative integer" >&2
    exit 1
fi
if ! is_uint "$OFFBOX_KEEP_DAYS"; then
    echo "backup FAILED: OFFBOX_KEEP_DAYS must be a non-negative integer" >&2
    exit 1
fi
case "$OFFBOX_REQUIRED" in
    0|1) ;;
    *)
        echo "backup FAILED: BACKUP_OFFBOX_REQUIRED must be 0 or 1" >&2
        exit 1
        ;;
esac
case "$DEST" in
    ''|-*)
        echo "backup FAILED: BACKUP_DIR must be non-empty and not start with '-'" >&2
        exit 1
        ;;
esac

if [ "$OFFBOX_REQUIRED" = "1" ] && [ -z "$OFFBOX_DEST" ]; then
    echo "backup FAILED: BACKUP_OFFBOX_REQUIRED=1 but BACKUP_OFFBOX_DEST is not set" >&2
    exit 1
fi

if [ -n "$OFFBOX_DEST" ]; then
    case "$OFFBOX_DEST" in
        -*)
            echo "backup FAILED: BACKUP_OFFBOX_DEST must not start with '-'" >&2
            exit 1
            ;;
    esac
    case "$OFFBOX_MODE" in
        rclone|rsync|scp) ;;
        *)
            echo "backup FAILED: BACKUP_OFFBOX_MODE must be rclone, rsync, or scp (got: $OFFBOX_MODE)" >&2
            exit 1
            ;;
    esac
    if ! command -v "$OFFBOX_MODE" >/dev/null 2>&1; then
        echo "backup FAILED: required off-box tool '$OFFBOX_MODE' not found in PATH" >&2
        exit 1
    fi
    if [ "$OFFBOX_MODE" = "rsync" ] || [ "$OFFBOX_MODE" = "scp" ]; then
        if [ -n "$SSH_PORT" ]; then
            if ! is_uint "$SSH_PORT" || [ "$SSH_PORT" -lt 1 ] || [ "$SSH_PORT" -gt 65535 ]; then
                echo "backup FAILED: BACKUP_SSH_PORT must be an integer between 1 and 65535" >&2
                exit 1
            fi
        fi
        if [ -n "$SSH_KEY" ]; then
            case "$SSH_KEY" in
                *[[:space:]\'\"\`\$\\]*)
                    echo "backup FAILED: BACKUP_SSH_KEY contains unsupported characters" >&2
                    exit 1
                    ;;
            esac
            check_private_file "$SSH_KEY" "BACKUP_SSH_KEY"
        fi
    fi
fi

if [ -n "$GPG_PASSFILE" ]; then
    if ! command -v gpg >/dev/null 2>&1; then
        echo "backup FAILED: BACKUP_GPG_PASSPHRASE_FILE is set but 'gpg' is not installed" >&2
        exit 1
    fi
    check_private_file "$GPG_PASSFILE" "BACKUP_GPG_PASSPHRASE_FILE"
fi

STAGE="$DEST/ovd-$STAMP"
ARCHIVE="$DEST/ovd-$STAMP.tar.gz"
ENC_ARCHIVE="$ARCHIVE.gpg"
UPLOAD_FILE="$ARCHIVE"
CHECKSUM_FILE=""

cleanup() {
    rm -rf "$STAGE" "$ARCHIVE.tmp" "$ENC_ARCHIVE.tmp"
    if [ -n "$CHECKSUM_FILE" ]; then
        rm -f "$CHECKSUM_FILE.tmp"
    fi
}
trap cleanup EXIT INT TERM

mkdir -p "$DEST"

# sqlite3's online backup API gives a consistent copy while the app keeps writing (WAL mode).
docker compose exec -T api python - <<'PY'
import glob, os, sqlite3, sys
paths = sorted(
    path
    for pattern in ("/data/db/*.db", "/data/jobs/*.db", "/data/jobs/autoclip/*.db")
    for path in glob.glob(pattern)
    if os.path.isfile(path)
)
if not paths:
    sys.exit("backup FAILED: no SQLite databases found in /data/db or /data/jobs")
os.makedirs("/data/backup", exist_ok=True)
seen = {}
for path in paths:
    name = os.path.basename(path)
    if name in seen:
        sys.exit(f"backup FAILED: duplicate database filename {name}: {seen[name]} and {path}")
    seen[name] = path
    out = os.path.join("/data/backup", name)
    src, dst = sqlite3.connect(path), sqlite3.connect(out + ".tmp")
    with dst:
        src.backup(dst)
    src.close(); dst.close()
    os.replace(out + ".tmp", out)
    print("backed up", path)
PY

docker compose cp api:/data/backup "$STAGE"

if ! tar -czf "$ARCHIVE.tmp" -C "$DEST" "ovd-$STAMP"; then
    echo "backup FAILED: tar could not create $ARCHIVE" >&2
    exit 1
fi
if ! tar -tzf "$ARCHIVE.tmp" | grep -q '\.db$'; then
    echo "backup FAILED: archive $ARCHIVE contains no .db files" >&2
    exit 1
fi
mv "$ARCHIVE.tmp" "$ARCHIVE"
rm -rf "$STAGE"

if [ -n "$GPG_PASSFILE" ]; then
    if ! gpg --batch --yes --pinentry-mode loopback \
        --symmetric --cipher-algo AES256 \
        --passphrase-file "$GPG_PASSFILE" \
        --output "$ENC_ARCHIVE.tmp" -- "$ARCHIVE"; then
        echo "backup FAILED: gpg encryption failed for $ARCHIVE" >&2
        exit 1
    fi
    mv "$ENC_ARCHIVE.tmp" "$ENC_ARCHIVE"
    rm -f "$ARCHIVE"
    UPLOAD_FILE="$ENC_ARCHIVE"
fi

CHECKSUM_FILE="$UPLOAD_FILE.sha256"
UPLOAD_DIR=$(dirname "$UPLOAD_FILE")
UPLOAD_NAME=$(basename "$UPLOAD_FILE")
if command -v sha256sum >/dev/null 2>&1; then
    (cd "$UPLOAD_DIR" && sha256sum -- "$UPLOAD_NAME") > "$CHECKSUM_FILE.tmp"
elif command -v shasum >/dev/null 2>&1; then
    (cd "$UPLOAD_DIR" && shasum -a 256 -- "$UPLOAD_NAME") > "$CHECKSUM_FILE.tmp"
else
    echo "backup FAILED: neither sha256sum nor shasum found in PATH" >&2
    exit 1
fi
mv "$CHECKSUM_FILE.tmp" "$CHECKSUM_FILE"

if [ -n "$OFFBOX_DEST" ]; then
    case "$OFFBOX_MODE" in
        rclone)
            if ! rclone copy -- "$UPLOAD_FILE" "$OFFBOX_DEST"; then
                echo "backup FAILED: rclone copy failed for $UPLOAD_FILE" >&2
                exit 1
            fi
            if ! rclone copy -- "$CHECKSUM_FILE" "$OFFBOX_DEST"; then
                echo "backup FAILED: rclone copy failed for $CHECKSUM_FILE" >&2
                exit 1
            fi
            if [ "$OFFBOX_KEEP_DAYS" -gt 0 ]; then
                if ! rclone delete --min-age "${OFFBOX_KEEP_DAYS}d" \
                    --include "ovd-*.tar.gz" \
                    --include "ovd-*.tar.gz.gpg" \
                    --include "ovd-*.tar.gz.sha256" \
                    --include "ovd-*.tar.gz.gpg.sha256" \
                    -- "$OFFBOX_DEST"; then
                    echo "backup FAILED: rclone retention prune failed on $OFFBOX_DEST" >&2
                    exit 1
                fi
            fi
            ;;
        rsync)
            SSH_CMD="ssh -o BatchMode=yes"
            if [ -n "$SSH_PORT" ]; then
                SSH_CMD="$SSH_CMD -p $SSH_PORT"
            fi
            if [ -n "$SSH_KEY" ]; then
                SSH_CMD="$SSH_CMD -i $SSH_KEY"
            fi
            if ! rsync -az --chmod=F600 -e "$SSH_CMD" -- "$UPLOAD_FILE" "$CHECKSUM_FILE" "${OFFBOX_DEST%/}/"; then
                echo "backup FAILED: rsync upload failed to $OFFBOX_DEST" >&2
                exit 1
            fi
            ;;
        scp)
            set -- -B
            if [ -n "$SSH_PORT" ]; then
                set -- "$@" -P "$SSH_PORT"
            fi
            if [ -n "$SSH_KEY" ]; then
                set -- "$@" -i "$SSH_KEY"
            fi
            if ! scp "$@" -- "$UPLOAD_FILE" "$CHECKSUM_FILE" "${OFFBOX_DEST%/}/"; then
                echo "backup FAILED: scp upload failed to $OFFBOX_DEST" >&2
                exit 1
            fi
            ;;
    esac
    echo "backup off-box ok: $OFFBOX_MODE -> $OFFBOX_DEST/$UPLOAD_NAME"
else
    echo "backup warning: BACKUP_OFFBOX_DEST not set; local backup only"
fi

if [ "$KEEP_DAYS" -gt 0 ]; then
    find "$DEST" -maxdepth 1 -type f \( \
        -name 'ovd-*.tar.gz' -o \
        -name 'ovd-*.tar.gz.gpg' -o \
        -name 'ovd-*.tar.gz.sha256' -o \
        -name 'ovd-*.tar.gz.gpg.sha256' \
    \) -mtime +"$KEEP_DAYS" -delete
fi

echo "backup ok: $UPLOAD_FILE"
