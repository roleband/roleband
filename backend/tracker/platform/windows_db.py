"""Authenticated Windows embedded PostgreSQL initialization and endpoint ownership."""

from __future__ import annotations

import logging
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import uuid
from collections.abc import Mapping
from pathlib import Path

import psutil

from tracker.platform.embedded_db import START_TIMEOUT_SECONDS
from tracker.platform.windows_leases import lease
from tracker.platform.windows_private import native_path, private_directory, require_private
from tracker.platform.windows_process import CANCELLABLE_ENV

if sys.platform != "win32":
    raise ImportError("Windows embedded database requires Windows")

_HBA = "host all all 127.0.0.1/32 scram-sha-256\n"
_RESERVED_SETTINGS = {"data_directory", "config_file", "hba_file", "listen_addresses", "port", "password_encryption"}
logger = logging.getLogger("tracker.platform.embedded_db")


class WindowsDbError(RuntimeError):
    """A Windows cluster or endpoint cannot safely be opened."""


def _write(path: Path, content: str) -> None:
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".write-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            # The password file is written here: its ACL, inherited from the directory, is checked before it is.
            require_private(Path(name))
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def _run(bin_dir: Path, tool: str, *args: str) -> None:
    # pg_ctl's server inherits output handles. Files let pg_ctl finish without
    # waiting for the lifetime of the detached postmaster's inherited pipe.
    with tempfile.TemporaryFile() as output:
        result = subprocess.run(
            [native_path(bin_dir / f"{tool}.exe"), *args], stdout=output, stderr=output,
            timeout=120, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW,
        )
        if result.returncode:
            output.seek(0)
            detail = output.read().decode("utf-8", errors="replace")[-1500:]
            raise WindowsDbError(f"{tool} failed: {detail}")


def verified_port(pgdata: Path, bin_dir: Path) -> int:
    """Verify the pidfile against the owned binary, process start and TCP listener."""
    try:
        lines = (pgdata / "postmaster.pid").read_text(encoding="utf-8").splitlines()
        pid, recorded_path, started, port = lines[:4]
        process = psutil.Process(int(pid))
        arguments = process.cmdline()
        owned = (
            Path(recorded_path).resolve() == pgdata.resolve()
            and Path(process.exe()).resolve() == (bin_dir / "postgres.exe").resolve()
            and process.username() == psutil.Process().username()
            and abs(process.create_time() - int(started)) < 3
            and "-D" in arguments[:-1]
            and Path(arguments[arguments.index("-D") + 1]).resolve() == pgdata.resolve()
            and lines[5] == "127.0.0.1"
            and lines[7].strip() == "ready"
        )
        listeners = [
            connection for connection in psutil.net_connections(kind="tcp")
            if connection.status == psutil.CONN_LISTEN and connection.laddr.port == int(port)
        ]
        if not owned or not listeners or any(
            connection.pid != process.pid or connection.laddr.ip != "127.0.0.1"
            for connection in listeners
        ):
            raise WindowsDbError("database endpoint does not belong to the expected postmaster")
        return int(port)
    except (OSError, ValueError, IndexError, psutil.Error) as exc:
        raise WindowsDbError(f"cannot verify the database process at {pgdata}") from exc


def _retire_dead_pid(pgdata: Path) -> bool:
    path = pgdata / "postmaster.pid"
    require_private(path)
    original = path.read_bytes()
    try:
        if len(original) > 8192:
            raise ValueError("oversized pidfile")
        lines = original.decode("utf-8").splitlines()
        pid, recorded_path, started = int(lines[0]), Path(lines[1]), int(lines[2])
        if pid <= 0 or started <= 0 or recorded_path.resolve() != pgdata.resolve():
            raise ValueError("invalid database identity")
        try:
            process = psutil.Process(pid)
            if abs(process.create_time() - started) < 3:
                return False
        except psutil.NoSuchProcess:
            pass
        # A dead process record does not prove that no other postmaster owns
        # the directory. Inspect parsed -D arguments before allowing a start.
        # The image is read from the command line too: process_iter keeps each
        # Process between calls with the name it first reported, and on Windows
        # a reused PID keeps the name of the process that had it before.
        for candidate in psutil.process_iter():
            try:
                arguments = candidate.cmdline()
            except psutil.NoSuchProcess:
                continue
            except psutil.AccessDenied:
                # Another account's process, such as a PostgreSQL service. Only
                # this account and SYSTEM may open the directory, and PostgreSQL
                # itself refuses to start while an earlier postmaster still holds
                # the directory's shared memory.
                continue
            if (
                arguments and Path(arguments[0]).name.lower() in ("postgres", "postgres.exe")
                and "-D" in arguments[:-1]
                and Path(arguments[arguments.index("-D") + 1]).resolve() == pgdata.resolve()
            ):
                raise WindowsDbError("a live database process owns the directory despite its stale pidfile")
        if path.read_bytes() != original:
            raise WindowsDbError("database pidfile changed during ownership verification")
        retained = path.with_name("postmaster.pid.stale-" + uuid.uuid4().hex)
        path.rename(retained)
        logger.info("retained dead database process record at %s", retained)
        return True
    except (OSError, ValueError, IndexError, psutil.Error) as exc:
        raise WindowsDbError("cannot establish that the recorded database process is dead") from exc


def _set_aside_unfinished(pgdata: Path, auth: Path) -> None:
    """Keep what a first setup left when it stopped before recording its cluster, out of the way.

    The cluster record is written last, after initdb, and no server starts before it, so a
    password file without one, beside a data folder no server has run, belongs to a setup
    that never finished and holds no history. Everything is renamed, nothing deleted. The data folder goes first and the password file
    last: an interruption here leaves the password file to repeat this on the next start.
    """
    from tracker.platform.windows_fs import move

    suffix = "unfinished-" + uuid.uuid4().hex
    if pgdata.exists() or pgdata.is_symlink():
        move(pgdata, pgdata.with_name(f"{pgdata.name}.{suffix}"))
    for name in ("initdb-password", "pgpass.conf"):
        path = auth / name
        if path.exists() or path.is_symlink():
            move(path, auth / f"{name}.{suffix}")
    logger.warning("first database setup at %s never finished; kept its files as *.%s and starting over",
                   pgdata, suffix)


def _initialize(pgdata: Path, auth: Path, bin_dir: Path, version: int, locale: str) -> None:
    from tracker.platform.windows_storage import metadata, read_json, validate, write_json

    marker = auth / "cluster.json"
    passfile = auth / "pgpass.conf"
    # The postmaster writes postmaster.opts on every start and initdb never does, so a cluster
    # that has run keeps it even after losing its record, and stays refused below.
    if (passfile.is_file() and not passfile.is_symlink() and not (marker.exists() or marker.is_symlink())
            and not any((pgdata / name).exists() for name in ("postmaster.opts", "postmaster.pid"))):
        _set_aside_unfinished(pgdata, auth)
    if (pgdata / "PG_VERSION").exists():
        try:
            require_private(pgdata)
            require_private(marker)
            require_private(passfile)
            record = validate(read_json(marker), pgdata, version)
            valid = (pgdata / "PG_VERSION").read_text().strip() == str(version)
            valid = valid and (pgdata / "pg_hba.conf").read_text(encoding="utf-8") == _HBA
        except (OSError, ValueError) as exc:
            raise WindowsDbError("existing Windows cluster has no verified SCRAM credentials") from exc
        if not valid:
            raise WindowsDbError("existing Windows cluster has unsafe authentication or incompatible identity")
        if record["format"] == 1:
            previous = marker.with_name("cluster.legacy-" + uuid.uuid4().hex + ".json")
            write_json(previous, record)
            write_json(marker, metadata(pgdata, version))
        return
    if pgdata.exists() and any(pgdata.iterdir()):
        raise WindowsDbError("incomplete Windows cluster is preserved; choose fresh storage for a new trial")
    private_directory(pgdata)
    # A marker belongs to a particular initialized cluster. Its presence beside
    # a missing cluster is a recovery case, never a reason to generate new data.
    if marker.exists() or passfile.exists():
        raise WindowsDbError("Windows cluster credentials already exist; recover the original cluster")
    password = secrets.token_urlsafe(48)
    _write(passfile, f"127.0.0.1:*:*:postgres:{password}\n")
    transient = auth / "initdb-password"
    _write(transient, password + "\n")
    try:
        _run(
            bin_dir, "initdb", "-D", native_path(pgdata), "-U", "postgres", "--encoding=UTF8",
            f"--locale={locale}", "--auth=scram-sha-256", f"--pwfile={native_path(transient)}",
        )
    finally:
        transient.unlink(missing_ok=True)
    _write(pgdata / "pg_hba.conf", _HBA)
    with (pgdata / "postgresql.conf").open("a", encoding="utf-8") as config:
        config.write("\ninclude = 'roleband-runtime.conf'\n")
    write_json(marker, metadata(pgdata, version))


def ensure_cluster(
    pgdata: Path, bin_dir: Path, version: int, locale: str, settings: Mapping[str, str],
) -> tuple[int, Path]:
    """Initialize once under an account-private lock, then start or verify the server."""
    auth = pgdata.parent / f"{pgdata.name}.auth"
    private_directory(auth)
    with lease(auth / "startup.lock", blocking=True):
        if os.environ.get(CANCELLABLE_ENV) == "1" and not (pgdata / "postmaster.pid").exists():
            raise WindowsDbError("start PostgreSQL in the engine host before launching a cancellable process")
        _initialize(pgdata, auth, bin_dir, version, locale)
        if (pgdata / "postmaster.pid").exists():
            if os.environ.get(CANCELLABLE_ENV) == "1" or not _retire_dead_pid(pgdata):
                return verified_port(pgdata, bin_dir), Path(native_path(auth / "pgpass.conf"))
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
        config = {
            **settings, "listen_addresses": "127.0.0.1", "port": str(port),
            "password_encryption": "scram-sha-256", "hba_file": native_path(pgdata / "pg_hba.conf"),
        }
        if _RESERVED_SETTINGS.intersection(settings):
            raise WindowsDbError("server settings cannot override database identity or authentication")
        lines = []
        for name, value in config.items():
            if not re.fullmatch(r"[a-z_][a-z0-9_.]*", name) or any(c in value for c in "\r\n\x00"):
                raise WindowsDbError("invalid PostgreSQL server setting")
            escaped = value.replace("\\", "\\\\").replace("'", "''")
            lines.append(f"{name} = '{escaped}'\n")
        _write(pgdata / "roleband-runtime.conf", "".join(lines))
        logger.info("starting embedded Postgres at %s with %s", pgdata,
                    " ".join(f"{name}={value}" for name, value in settings.items()) or "stock settings")
        native_pgdata = native_path(pgdata)
        # Crash recovery fsyncs PGDATA. An open log there can cause Windows
        # sharing violations and exhaust the database's startup deadline.
        log = auth / "postgres.log"
        if log.exists():
            require_private(log)
        _run(
            bin_dir, "pg_ctl", "-D", native_pgdata, "-w", "-t", str(START_TIMEOUT_SECONDS),
            "-l", native_path(auth) + "/postgres.log", "start",
        )
        return verified_port(pgdata, bin_dir), Path(native_path(auth / "pgpass.conf"))


def stop_cluster(pgdata: Path, bin_dir: Path) -> None:
    """Stop only a verified postmaster, with narrow-argv-compatible storage paths."""
    verified_port(pgdata, bin_dir)
    _run(bin_dir, "pg_ctl", "-D", native_path(pgdata), "-w", "stop")
