"""Tests for deploy/backup.sh (consistent SQLite backup + free off-box tarball shipping)."""
from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKUP_SCRIPT = REPO_ROOT / "deploy" / "backup.sh"


def _write_executable(path: Path, content: str) -> Path:
    path.write_text(content, encoding="utf-8")
    path.chmod(0o755)
    return path


def _make_fake_docker(bin_dir: Path, data_dir: Path) -> Path:
    """Create a stub `docker` CLI that executes the python backup snippet against a temp /data dir."""
    python_exe = sys.executable
    script = f"""#!{python_exe}
import os, shutil, subprocess, sys

DATA_DIR = {str(data_dir)!r}
args = sys.argv[1:]

if args[:4] == ["compose", "exec", "-T", "api"] and args[4:6] == ["python", "-"]:
    code = sys.stdin.read()
    # Redirect container /data paths to our test data_dir
    patched = code.replace('"/data/', '"' + DATA_DIR + '/')
    proc = subprocess.run([sys.executable, "-"], input=patched, text=True)
    sys.exit(proc.returncode)

if args[:2] == ["compose", "cp"] and len(args) == 4 and args[2] == "api:/data/backup":
    src = os.path.join(DATA_DIR, "backup")
    dst = args[3]
    if not os.path.isdir(src):
        sys.exit("docker cp failed: missing /data/backup")
    shutil.copytree(src, dst)
    sys.exit(0)

sys.exit(f"unexpected docker args: {{args!r}}")
"""
    return _write_executable(bin_dir / "docker", script)


def _seed_sqlite_dbs(data_dir: Path) -> None:
    for rel in ("db/auth.db", "jobs/jobs.db", "jobs/autoclip/autoclip.db"):
        db_path = data_dir / rel
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(db_path)
        conn.execute("CREATE TABLE IF NOT EXISTS t (id INTEGER PRIMARY KEY, val TEXT)")
        conn.execute("INSERT INTO t (val) VALUES (?)", (rel,))
        conn.commit()
        conn.close()


def _run_backup(
    tmp_path: Path,
    extra_env: dict[str, str] | None = None,
    seed_dbs: bool = True,
) -> tuple[subprocess.CompletedProcess[str], Path, Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    data_dir = tmp_path / "container_data"
    data_dir.mkdir(exist_ok=True)
    backup_dir = tmp_path / "backups"

    _make_fake_docker(bin_dir, data_dir)
    if seed_dbs:
        _seed_sqlite_dbs(data_dir)

    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}:{env.get('PATH', '')}"
    env["BACKUP_DIR"] = str(backup_dir)
    for k in (
        "KEEP_DAYS",
        "BACKUP_OFFBOX_DEST",
        "BACKUP_OFFBOX_MODE",
        "BACKUP_OFFBOX_REQUIRED",
        "OFFBOX_KEEP_DAYS",
        "BACKUP_GPG_PASSPHRASE_FILE",
        "BACKUP_SSH_KEY",
        "BACKUP_SSH_PORT",
    ):
        env.pop(k, None)
    if extra_env:
        env.update(extra_env)

    res = subprocess.run(
        ["sh", str(BACKUP_SCRIPT)],
        env=env,
        capture_output=True,
        text=True,
    )
    return res, backup_dir, bin_dir


def test_backup_script_posix_syntax():
    res = subprocess.run(["sh", "-n", str(BACKUP_SCRIPT)], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr


def test_local_backup_creates_0600_tarball_and_valid_sha256(tmp_path: Path):
    res, backup_dir, _ = _run_backup(tmp_path)
    assert res.returncode == 0, res.stderr
    assert "BACKUP_OFFBOX_DEST not set; local backup only" in res.stdout

    tarballs = list(backup_dir.glob("ovd-*.tar.gz"))
    checksums = list(backup_dir.glob("ovd-*.tar.gz.sha256"))
    assert len(tarballs) == 1
    assert len(checksums) == 1

    tarball = tarballs[0]
    checksum_file = checksums[0]

    # Strict 0600 permissions from umask 077
    assert stat.S_IMODE(tarball.stat().st_mode) == 0o600
    assert stat.S_IMODE(checksum_file.stat().st_mode) == 0o600

    # Verify tarball contains all 3 databases and no leftover staging directory
    with tarfile.open(tarball, "r:gz") as tf:
        names = {Path(m.name).name for m in tf.getmembers() if m.isfile()}
    assert {"auth.db", "jobs.db", "autoclip.db"} <= names
    assert not [p for p in backup_dir.iterdir() if p.is_dir()]

    # Verify SHA-256 matches
    digest, filename = checksum_file.read_text(encoding="utf-8").strip().split(None, 1)
    assert filename == tarball.name
    expected = hashlib.sha256(tarball.read_bytes()).hexdigest()
    assert digest == expected


def test_backup_fails_when_no_sqlite_dbs_found(tmp_path: Path):
    res, backup_dir, _ = _run_backup(tmp_path, seed_dbs=False)
    assert res.returncode != 0
    assert "no SQLite databases found" in res.stderr
    assert not list(backup_dir.glob("ovd-*.tar.gz"))


def test_offbox_required_fails_without_dest(tmp_path: Path):
    res, _, _ = _run_backup(tmp_path, extra_env={"BACKUP_OFFBOX_REQUIRED": "1"})
    assert res.returncode != 0
    assert "BACKUP_OFFBOX_REQUIRED=1" in res.stderr


def test_rclone_offbox_uploads_and_prunes(tmp_path: Path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log_file = tmp_path / "rclone.log"
    _write_executable(
        bin_dir / "rclone",
        f"#!/usr/bin/env sh\necho \"$@\" >> {str(log_file)!r}\n",
    )

    res, backup_dir, _ = _run_backup(
        tmp_path,
        extra_env={
            "BACKUP_OFFBOX_DEST": "gdrive:ovd-backups",
            "BACKUP_OFFBOX_MODE": "rclone",
            "OFFBOX_KEEP_DAYS": "30",
        },
    )
    assert res.returncode == 0, res.stderr
    assert "backup off-box ok: rclone -> gdrive:ovd-backups/" in res.stdout

    calls = log_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(calls) == 3
    assert calls[0].startswith("copy -- ") and calls[0].endswith(".tar.gz gdrive:ovd-backups")
    assert calls[1].startswith("copy -- ") and calls[1].endswith(".tar.gz.sha256 gdrive:ovd-backups")
    assert calls[2].startswith("delete --min-age 30d ") and calls[2].endswith("-- gdrive:ovd-backups")


def test_rclone_failure_fails_loud(tmp_path: Path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _write_executable(bin_dir / "rclone", "#!/usr/bin/env sh\nexit 1\n")

    res, _, _ = _run_backup(
        tmp_path,
        extra_env={
            "BACKUP_OFFBOX_DEST": "gdrive:ovd-backups",
            "BACKUP_OFFBOX_MODE": "rclone",
        },
    )
    assert res.returncode != 0
    assert "rclone copy failed" in res.stderr


def test_rsync_and_scp_offbox_modes(tmp_path: Path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    ssh_key = tmp_path / "id_ed25519"
    ssh_key.write_text("dummy-key-material\n", encoding="utf-8")
    ssh_key.chmod(0o600)

    rsync_log = tmp_path / "rsync.log"
    _write_executable(bin_dir / "rsync", f"#!/usr/bin/env sh\necho \"$@\" >> {str(rsync_log)!r}\n")

    res, _, _ = _run_backup(
        tmp_path,
        extra_env={
            "BACKUP_OFFBOX_MODE": "rsync",
            "BACKUP_OFFBOX_DEST": "backup@host:/srv/ovd-backups",
            "BACKUP_SSH_KEY": str(ssh_key),
            "BACKUP_SSH_PORT": "2222",
        },
    )
    assert res.returncode == 0, res.stderr
    rsync_call = rsync_log.read_text(encoding="utf-8").strip()
    assert "-az --chmod=F600" in rsync_call
    assert "BatchMode=yes" in rsync_call
    assert "-p 2222" in rsync_call
    assert f"-i {ssh_key}" in rsync_call
    assert rsync_call.endswith("backup@host:/srv/ovd-backups/")

    scp_log = tmp_path / "scp.log"
    _write_executable(bin_dir / "scp", f"#!/usr/bin/env sh\necho \"$@\" >> {str(scp_log)!r}\n")

    res_scp, _, _ = _run_backup(
        tmp_path,
        extra_env={
            "BACKUP_OFFBOX_MODE": "scp",
            "BACKUP_OFFBOX_DEST": "backup@host:/srv/ovd-backups/",
            "BACKUP_SSH_KEY": str(ssh_key),
            "BACKUP_SSH_PORT": "2222",
        },
    )
    assert res_scp.returncode == 0, res_scp.stderr
    scp_call = scp_log.read_text(encoding="utf-8").strip()
    assert scp_call.startswith("-B -P 2222")
    assert f"-i {ssh_key}" in scp_call
    assert scp_call.endswith("backup@host:/srv/ovd-backups/")


@pytest.mark.skipif(shutil.which("gpg") is None, reason="gpg not installed")
def test_gpg_encryption_ships_only_encrypted_archive_and_decrypts(tmp_path: Path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    rclone_log = tmp_path / "rclone.log"
    _write_executable(bin_dir / "rclone", f"#!/usr/bin/env sh\necho \"$@\" >> {str(rclone_log)!r}\n")

    passfile = tmp_path / "passphrase"
    passfile.write_text("test-only-passphrase-not-a-secret\n", encoding="utf-8")

    # Loose permissions must be rejected
    passfile.chmod(0o644)
    res_bad, _, _ = _run_backup(
        tmp_path,
        extra_env={
            "BACKUP_GPG_PASSPHRASE_FILE": str(passfile),
            "BACKUP_OFFBOX_DEST": "gdrive:ovd-backups",
        },
    )
    assert res_bad.returncode != 0
    assert "chmod 600" in res_bad.stderr

    # Strict 0600 permissions succeed and encrypt
    passfile.chmod(0o600)
    res, backup_dir, _ = _run_backup(
        tmp_path,
        extra_env={
            "BACKUP_GPG_PASSPHRASE_FILE": str(passfile),
            "BACKUP_OFFBOX_DEST": "gdrive:ovd-backups",
            "OFFBOX_KEEP_DAYS": "0",
        },
    )
    assert res.returncode == 0, res.stderr

    # Plaintext tarball removed; only .tar.gz.gpg + .tar.gz.gpg.sha256 remain
    assert not list(backup_dir.glob("ovd-*.tar.gz"))
    enc_files = list(backup_dir.glob("ovd-*.tar.gz.gpg"))
    assert len(enc_files) == 1
    enc_file = enc_files[0]
    assert stat.S_IMODE(enc_file.stat().st_mode) == 0o600

    # rclone uploaded the .gpg file and its .sha256, never plaintext
    calls = rclone_log.read_text(encoding="utf-8").strip().splitlines()
    assert len(calls) == 2
    assert calls[0].endswith(".tar.gz.gpg gdrive:ovd-backups")
    assert calls[1].endswith(".tar.gz.gpg.sha256 gdrive:ovd-backups")

    # Decrypt and verify archive contents
    decrypted = tmp_path / "restored.tar.gz"
    dec = subprocess.run(
        [
            "gpg",
            "--batch",
            "--yes",
            "--pinentry-mode",
            "loopback",
            "--passphrase-file",
            str(passfile),
            "--decrypt",
            "--output",
            str(decrypted),
            "--",
            str(enc_file),
        ],
        capture_output=True,
        text=True,
    )
    assert dec.returncode == 0, dec.stderr
    with tarfile.open(decrypted, "r:gz") as tf:
        names = {Path(m.name).name for m in tf.getmembers() if m.isfile()}
    assert {"auth.db", "jobs.db", "autoclip.db"} <= names


@pytest.mark.parametrize(
    "bad_env,expected_err",
    [
        ({"KEEP_DAYS": "abc"}, "KEEP_DAYS"),
        ({"OFFBOX_KEEP_DAYS": "-5"}, "OFFBOX_KEEP_DAYS"),
        ({"BACKUP_OFFBOX_REQUIRED": "yes"}, "BACKUP_OFFBOX_REQUIRED"),
        ({"BACKUP_OFFBOX_DEST": "-bad"}, "BACKUP_OFFBOX_DEST"),
        ({"BACKUP_OFFBOX_DEST": "gdrive:ovd", "BACKUP_OFFBOX_MODE": "s3"}, "BACKUP_OFFBOX_MODE"),
        ({"BACKUP_OFFBOX_DEST": "u@h:/d", "BACKUP_OFFBOX_MODE": "scp", "BACKUP_SSH_PORT": "99999"}, "BACKUP_SSH_PORT"),
    ],
)
def test_validation_rejects_invalid_inputs(tmp_path: Path, bad_env: dict[str, str], expected_err: str):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    for tool in ("rclone", "rsync", "scp"):
        _write_executable(bin_dir / tool, "#!/usr/bin/env sh\nexit 0\n")

    res, _, _ = _run_backup(tmp_path, extra_env=bad_env)
    assert res.returncode != 0
    assert expected_err in res.stderr
