"""Private discovery and request-bound authentication for an account's HTTP or HTTPS engine."""

from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import logging
import os
import re
import secrets
import ssl
import stat
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit

from tracker.platform import filelock
from tracker.platform.paths import PACKAGED, RELEASE

SCHEME = "RoleBand"
PROOF_HEADER = "X-RoleBand-Proof"
TICKET_PATH = "/api/local-auth/browser-ticket"
SESSION_PATH = "/api/local-auth/browser-session"
MAX_BODY = 16 * 1024 * 1024
WINDOW_SECONDS = 45
#: Clock corrections up to this, backwards, keep the keys (see `Authority._wall`).
TOLERATED_STEP_SECONDS = WINDOW_SECONDS
_NONCE_RETENTION = 2 * WINDOW_SECONDS + TOLERATED_STEP_SECONDS
#: Browser sessions one engine keeps; opening another ends the oldest.
BROWSER_SESSIONS = 32
#: Set by the desktop supervisor for its API: adopt the engine's browser address and keys.
ENGINE_SESSION_ENV = "ROLEBAND_ENGINE_SESSION"
#: The exact hostname a Windows engine serves HTTPS for, given by the native host. Without it, with a hostname this
#: engine may not claim (`tls_host`), or with an identity that cannot be served, the engine serves plain HTTP: at
#: `RELEASE_HOST` for an installed release, at its random instance host for trials and source runs.
TLS_HOST_ENV = "ROLEBAND_TLS_HOST"
_ISSUER_LIMIT = 4096
_CERTIFICATE = re.compile(r"-----BEGIN CERTIFICATE-----\n[A-Za-z0-9+/=\n]+-----END CERTIFICATE-----\n")
_SESSION_LIMIT = 64 * 1024
_HEX = re.compile(r"^[0-9a-f]{64}$")
_NONCE = re.compile(r"^[0-9a-f]{32}$")
#: The browser hostname of an installed Windows release, the same for every engine of the
#: account, so its address (with the saved port) is the one the person keeps.
RELEASE_HOST = "roleband.localhost"
logger = logging.getLogger(__name__)


class AuthenticationError(ValueError):
    """The endpoint or request cannot prove possession of this account's key."""


def _elapsed() -> float:
    """Seconds on a clock that wall-clock changes cannot move: lifetimes and replay memory."""
    return time.monotonic()


def required() -> bool:
    return (sys.platform == "win32" and PACKAGED) or os.environ.get("ROLEBAND_LOCAL_AUTH") == "1"


def origin(host: str, port: int) -> str:
    if host != "127.0.0.1" or type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Authenticated engine HTTP requires 127.0.0.1 and a valid port")
    return f"http://127.0.0.1:{port}"


def stable_host() -> bool:
    """Whether this process serves the release hostname; trials and source runs serve
    their engine's random one."""
    return sys.platform == "win32" and RELEASE


def tls_host() -> str | None:
    """The hostname the native host asks this engine to serve HTTPS for, if the engine may claim it.

    An installed release claims `RELEASE_HOST` and nothing else; trials and source runs claim a trial hostname, never
    the release's. The engine checks this against its own release identity, so the variable alone cannot move a trial
    or source engine onto the release address. A name it may not claim leaves it on plain HTTP."""
    from tracker.platform.local_tls import hostname

    value = os.environ.get(TLS_HOST_ENV)
    if not value:
        return None
    try:
        hostname(value)
    except ValueError:
        logger.warning("The engine serves plain HTTP: %s names no local TLS hostname", TLS_HOST_ENV)
        return None
    if (value == RELEASE_HOST) != RELEASE:
        logger.warning("The engine serves plain HTTP: %s is %s, which %s", TLS_HOST_ENV, value,
                       "an installed release does not serve" if RELEASE else "only an installed release serves")
        return None
    return value


def _endpoint(value: str, instance: object) -> tuple[str, int]:
    """The host and port of a plain-HTTP discovered origin, which names the engine's own random host or the
    release host."""
    parsed = urlsplit(value)
    host, port = parsed.hostname or "", parsed.port or 0
    if (not isinstance(instance, str) or not _NONCE.fullmatch(instance)
            or host not in {RELEASE_HOST, f"{instance}.localhost"}
            or not 1 <= port <= 65535 or value != f"http://{host}:{port}"):
        raise AuthenticationError("Invalid engine discovery origin")
    return host, port


def _tls_endpoint(value: str) -> tuple[str, int]:
    from tracker.platform.local_tls import hostname

    parsed = urlsplit(value)
    host, port = parsed.hostname or "", parsed.port or 0
    try:
        hostname(host)
    except ValueError:
        raise AuthenticationError("Invalid engine discovery origin") from None
    if not 1 <= port <= 65535 or value != f"https://{host}:{port}":
        raise AuthenticationError("Invalid engine discovery origin")
    return host, port


@dataclass(frozen=True)
class Tls:
    """What an engine serving HTTPS tells its clients: the exact hostname, and the issuer they verify it against."""

    host: str
    issuer: str


_serving: Tls | None = None


def serve_tls(tls: Tls | None) -> None:
    """Set by the API process before its app starts, once its server context holds the identity."""
    global _serving
    _serving = tls


def serving_tls() -> Tls | None:
    return _serving


def _pinned(issuer: str) -> ssl.SSLContext:
    """Trust the engine's own issuer and nothing else: not the system store, where a browser trust enrolment may or may
    not be."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_verify_locations(cadata=issuer)
    return context


class _TlsConnection(http.client.HTTPConnection):
    """HTTPS to the numeric loopback, verified as the engine's exact hostname: a name resolver never chooses the
    address, and the certificate is checked for the name the browser uses."""

    def __init__(self, port: int, server_name: str, context: ssl.SSLContext, timeout: float) -> None:
        super().__init__("127.0.0.1", port, timeout=timeout)
        self._server_name, self._context = server_name, context

    def connect(self) -> None:
        super().connect()
        self.sock = self._context.wrap_socket(self.sock, server_hostname=self._server_name)


def _private(path: Path, *, directory: bool = False) -> None:
    if sys.platform == "win32":
        from tracker.platform.windows_private import private_directory, require_private

        if directory:
            private_directory(path)
        else:
            require_private(path)
        return
    if directory:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    wanted = stat.S_ISDIR if directory else stat.S_ISREG
    if not wanted(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError("HTTP discovery must be private to this account")


def record_path(data: Path) -> Path:
    return data / "launcher" / "http-engine.json"


def session_path(data: Path) -> Path:
    return data / "launcher" / "engine-session.json"


def _write(path: Path, payload: bytes) -> None:
    if sys.platform == "win32":
        from tracker.platform.windows_fs import publish

        publish(path, payload)
        return
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}-")
    try:
        with os.fdopen(fd, "wb") as output:
            output.write(payload)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


#: The engine session record's format. The earlier one, 1, names no origin for its browser keys.
_SESSION_FORMAT = 2


def _session_record(instance: str, browser: dict[str, dict[str, str]], accepted: int) -> bytes:
    return json.dumps({"format": _SESSION_FORMAT, "instance": instance, "browser": browser,
                       "accepted": accepted}).encode()


def begin_engine_session(data: Path) -> None:
    """Give one engine a fresh browser address and no browser keys.

    Its API processes adopt both, so restarting the API keeps open tabs working;
    the next engine starts over.
    """
    path = session_path(data)
    for folder in (data, path.parent):
        _private(folder, directory=True)
    if path.exists() or path.is_symlink():
        _private(path)
    _write(path, _session_record(secrets.token_hex(16), {}, 0))


def end_engine_session(data: Path) -> None:
    session_path(data).unlink(missing_ok=True)


@dataclass(frozen=True)
class _EngineSession:
    instance: str
    #: Key ID: the secret and the origin the key was issued at.
    browser: dict[str, tuple[str, str]]
    #: The highest stamp an API process of this engine recorded accepting from a browser key.
    accepted: int
    #: Written in an earlier format, whose keys name no origin and are never adopted.
    earlier: bool


def _session(path: Path) -> _EngineSession:
    _private(path)
    if path.stat().st_size > _SESSION_LIMIT:
        raise ValueError("The engine session record exceeds its size limit")
    record = json.loads(path.read_bytes())
    damaged = ValueError("The engine session record is damaged")
    if not isinstance(record, dict) or not isinstance(record.get("instance"), str) or not _NONCE.fullmatch(record["instance"]):
        raise damaged
    browser = record.get("browser")
    if (not isinstance(browser, dict) or len(browser) > BROWSER_SESSIONS
            or not all(isinstance(key, str) and _NONCE.fullmatch(key) for key in browser)):
        raise damaged
    if record.get("format") == 1:
        if not all(isinstance(value, str) and _HEX.fullmatch(value) for value in browser.values()):
            raise damaged
        return _EngineSession(record["instance"], {}, 0, earlier=True)
    accepted = record.get("accepted")
    if (record.get("format") != _SESSION_FORMAT or type(accepted) is not int or accepted < 0
            or not all(isinstance(value, dict) and set(value) == {"secret", "origin"}
                       and isinstance(value["secret"], str) and _HEX.fullmatch(value["secret"])
                       and isinstance(value["origin"], str) for value in browser.values())):
        raise damaged
    return _EngineSession(record["instance"], {key: (value["secret"], value["origin"]) for key, value in browser.items()},
                          accepted, earlier=False)


def _mac(secret: str, message: str) -> str:
    return hmac.new(bytes.fromhex(secret), message.encode("utf-8"), hashlib.sha256).hexdigest()


def signature(secret: str, key_id: str, stamp: str, nonce: str, method: str,
              target: str, endpoint: str, body: bytes) -> str:
    digest = hashlib.sha256(body).hexdigest()
    return _mac(secret, "\n".join(("request-v1", key_id, stamp, nonce, method, endpoint, target, digest)))


def authorization(secret: str, key_id: str, method: str, target: str, endpoint: str,
                  body: bytes = b"") -> str:
    stamp, nonce = str(int(time.time())), secrets.token_hex(16)
    signed = signature(secret, key_id, stamp, nonce, method, target, endpoint, body)
    return f"{SCHEME} {key_id}:{stamp}:{nonce}:{signed}"


def response_proof(secret: str, authorization_header: str, status: int, body: bytes = b"") -> str:
    return _mac(secret, f"response-v1\n{authorization_header}\n{status}\n{hashlib.sha256(body).hexdigest()}")


@dataclass(frozen=True)
class Credential:
    secret: str
    expires: float
    #: Signatures stamped at or before this second may have been accepted by another API
    #: process, whose replay memory this one does not have. A browser refused for this
    #: signs again in a later second.
    not_before: int = 0


class Authority:
    """One process owns discovery, ephemeral browser keys and replay memory."""

    def __init__(self, data: Path, endpoint: str, *, engine_session: bool = False,
                 stable: bool | None = None, tls: Tls | None = None) -> None:
        parsed = urlsplit(endpoint)
        if endpoint != origin(parsed.hostname or "", parsed.port or 0):
            raise ValueError("Invalid authenticated engine origin")
        self.secret = secrets.token_hex(32)
        self._session_path = session_path(data) if engine_session else None
        self.tls = tls
        self._guard = threading.RLock()
        self._used: dict[tuple[str, str], float] = {}
        self._tickets: dict[str, float] = {}
        self._highest_wall = time.time()
        #: The highest stamp accepted from a browser key, by this process or, as recorded, by an earlier one of this
        #: engine; and the value the session record holds.
        self._accepted = self._recorded = 0
        self.path = record_path(data)
        self._lock: int | None = None
        for folder in (data, self.path.parent):
            _private(folder, directory=True)
        lock = self.path.with_suffix(".lock")
        if lock.exists() or lock.is_symlink():
            _private(lock)
        flags = os.O_CREAT | os.O_RDWR
        if sys.platform != "win32":
            flags |= os.O_NOFOLLOW
        descriptor = os.open(lock, flags, 0o600)
        try:
            filelock.lock(descriptor, blocking=False)
            self._lock = descriptor
            # The session is read only under the discovery lock: the API process before this one records what it
            # accepted as it closes, before it lets the lock go.
            self._adopt(parsed.port, stable)
            if self.path.exists() or self.path.is_symlink():
                _private(self.path)
            self._publish(self.secret)
        except BaseException:
            self._lock = None
            os.close(descriptor)
            raise

    def _adopt(self, port: int | None, stable: bool | None) -> None:
        """Take the engine's browser address, and the browser keys issued at the origin this process serves.

        A key belongs to the origin it was issued at. After a port move another account's process can listen at the
        old address and read a tab's stored key there; the key is refused here, and dropped from the record, so a
        later move back to that port cannot revive it either."""
        session = _session(self._session_path) if self._session_path is not None else None
        self.instance = session.instance if session is not None else secrets.token_hex(16)
        if self.tls is not None:
            self.endpoint = f"https://{self.tls.host}:{port}"
        else:
            host = RELEASE_HOST if (stable_host() if stable is None else stable) else f"{self.instance}.localhost"
            self.endpoint = f"http://{host}:{port}"
        self._keys = {"control": Credential(self.secret, float("inf"))}
        if session is None:
            return
        self._accepted = self._recorded = session.accepted
        # Signatures the previous process may have accepted: stamped in or before this second, or at or before the
        # highest stamp it recorded.
        not_before = max(int(time.time()), session.accepted)
        self._keys.update({key: Credential(secret, float("inf"), not_before)
                           for key, (secret, issued) in session.browser.items() if issued == self.endpoint})
        if session.earlier or len(self._keys) - 1 != len(session.browser):
            self._remember(self._keys, self._accepted)

    @property
    def host(self) -> str:
        """The `Host` a request to this engine names: the endpoint's host and port."""
        return urlsplit(self.endpoint).netloc

    def _publish(self, secret: str) -> None:
        # The native host reads discovery before every request. Format 2 is an HTTPS engine: its clients verify the
        # issuer named here; format 1 is plain HTTP, which every client still reads.
        record: dict[str, object] = {"format": 1, "origin": self.endpoint, "instance": self.instance,
                                     "secret": secret, "pid": os.getpid()}
        if self.tls is not None:
            record.update(format=2, issuer=self.tls.issuer)
        _write(self.path, json.dumps(record).encode())

    def _remember(self, keys: dict[str, Credential], accepted: int) -> None:
        """Record the browser keys a later API process of this engine adopts, each with the origin this process serves,
        and the highest stamp accepted from one, before using them."""
        if self._session_path is not None:
            browser = {name: {"secret": key.secret, "origin": self.endpoint} for name, key in keys.items() if name != "control"}
            _write(self._session_path, _session_record(self.instance, browser, accepted))
            self._recorded = accepted

    def _record_accepted(self) -> None:
        """Record the highest stamp accepted since the session was last written, for the next API process.

        Only into this engine's own session: an engine that ended has none, and a new one has another instance. A
        process that ends without closing records nothing, and the next one knows only what was written before."""
        if self._session_path is None or self._accepted == self._recorded:
            return
        try:
            if _session(self._session_path).instance == self.instance:
                self._remember(self._keys, self._accepted)
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            logger.warning("The engine session could not record the browser signatures it accepted", exc_info=True)

    def close(self) -> None:
        with self._guard:
            if self._lock is not None:
                try:
                    self._record_accepted()
                    self.path.unlink(missing_ok=True)
                finally:
                    os.close(self._lock)
                    self._lock = None
            self._keys.clear()
            self._tickets.clear()
            self._used.clear()

    def authenticate(self, header: str, method: str, target: str, body: bytes) -> Credential:
        with self._guard:
            try:
                scheme, value = header.split(" ", 1)
                key_id, stamp, nonce, signed = value.split(":")
                try:
                    wall = self._wall()
                except OSError as error:
                    # A clock step that cannot publish its new key leaves the old one in use;
                    # this request is refused like any other that cannot be verified.
                    logger.warning("cannot replace the engine key after a clock step: %s", error)
                    raise AuthenticationError("Invalid authentication") from error
                elapsed = _elapsed()
                key = self._keys[key_id]
                if (scheme != SCHEME or not stamp.isascii() or not stamp.isdecimal()
                        or abs(wall - int(stamp)) > WINDOW_SECONDS or key.expires <= elapsed
                        or int(stamp) <= key.not_before
                        or not _NONCE.fullmatch(nonce) or not _HEX.fullmatch(signed)
                        or len(body) > MAX_BODY):
                    raise AuthenticationError("Invalid authentication")
                expected = signature(key.secret, key_id, stamp, nonce, method, target, self.endpoint, body)
                if not hmac.compare_digest(expected, signed):
                    raise AuthenticationError("Invalid authentication")
                if key_id != "control" and unquote(target.partition("?")[0]).startswith("/api/local-auth/"):
                    raise AuthenticationError("Browser sessions cannot issue handoffs")
                self._used = {item: until for item, until in self._used.items() if until > elapsed}
                token = (key_id, nonce)
                if token in self._used or len(self._used) >= 8192:
                    raise AuthenticationError("Replayed authentication or replay memory full")
                self._used[token] = elapsed + _NONCE_RETENTION
                if key_id != "control":
                    self._accepted = max(self._accepted, int(stamp))
                return key
            except (KeyError, ValueError, OverflowError) as error:
                raise AuthenticationError("Invalid authentication") from error

    def issue_ticket(self) -> dict[str, str | int]:
        with self._guard:
            self._wall()
            elapsed = _elapsed()
            self._tickets = {ticket: until for ticket, until in self._tickets.items() if until > elapsed}
            if len(self._tickets) >= 16:
                raise AuthenticationError("Too many pending browser handoffs")
            ticket = secrets.token_hex(32)
            self._tickets[ticket] = elapsed + 60
            return {"url": f"{self.endpoint}/#roleband={ticket}", "expires_in": 60}

    def redeem(self, ticket: str) -> dict[str, str]:
        with self._guard:
            self._wall()
            elapsed = _elapsed()
            if not _HEX.fullmatch(ticket) or self._tickets.pop(ticket, 0) <= elapsed:
                raise AuthenticationError("Invalid browser handoff")
            keys = dict(self._keys)
            browser = [name for name in keys if name != "control"]
            for name in browser[:max(0, len(browser) - BROWSER_SESSIONS + 1)]:
                del keys[name]
            key_id, secret = secrets.token_hex(16), secrets.token_hex(32)
            keys[key_id] = Credential(secret, float("inf"))
            self._remember(keys, self._accepted)
            self._keys = keys
            return {"key_id": key_id, "secret": secret, "origin": self.endpoint}

    def _wall(self) -> float:
        """The wall clock that signature stamps are checked against.

        Nonces are kept long enough that a backward step of up to
        `TOLERATED_STEP_SECONDS` in all cannot make a used signature fresh again.
        A larger step replaces the control key and ends browser sessions instead,
        so nothing signed before it verifies; clients read the new key from
        discovery on their next request."""
        now = time.time()
        if now < self._highest_wall - TOLERATED_STEP_SECONDS:
            if self._lock is None:
                raise AuthenticationError("The engine authority is closed")
            # Stored browser keys are dropped first, so no later API process adopts one from
            # before the step; the stamps accepted from them bound no later key. Discovery is
            # published before the swap: if it fails, the advertised key is still the one in use.
            self._remember({}, 0)
            replacement = secrets.token_hex(32)
            self._publish(replacement)
            self.secret = replacement
            self._keys = {"control": Credential(replacement, float("inf"))}
            self._tickets.clear()
            self._used.clear()
            self._accepted = 0
            self._highest_wall = now
        self._highest_wall = max(self._highest_wall, now)
        return now


class Client:
    """A native client sends signatures, never the private discovery key."""

    def __init__(self, data: Path) -> None:
        path = record_path(data)
        for folder in (data, path.parent):
            # Reading discovery must not create directories or alter their ACLs.
            if not folder.is_dir():
                raise AuthenticationError("Engine discovery is unavailable")
            if sys.platform == "win32":
                from tracker.platform.windows_private import require_private

                require_private(folder)
            else:
                info = folder.lstat()
                if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                    raise PermissionError("HTTP discovery must be private to this account")
        if sys.platform == "win32":
            from tracker.platform.windows_fs import RecordTooLarge, read_private

            try:
                payload = read_private(path, 8192)
            except RecordTooLarge as error:
                raise AuthenticationError("Engine discovery is too large") from error
        else:
            _private(path)
            if path.stat().st_size > 8192:
                raise AuthenticationError("Engine discovery is too large")
            payload = path.read_bytes()
        value = json.loads(payload)
        if not isinstance(value, dict):
            raise AuthenticationError("Invalid engine discovery")
        endpoint, secret, form = value.get("origin", ""), value.get("secret", ""), value.get("format")
        if not isinstance(endpoint, str) or type(form) is not int or form not in (1, 2):
            raise AuthenticationError("Invalid engine discovery")
        self.context: ssl.SSLContext | None = None
        if form == 1:
            host, port = _endpoint(endpoint, value.get("instance"))
            instance_valid = True
        else:
            host, port = _tls_endpoint(endpoint)
            issuer, instance = value.get("issuer"), value.get("instance")
            if not isinstance(issuer, str) or len(issuer) > _ISSUER_LIMIT or not _CERTIFICATE.fullmatch(issuer):
                raise AuthenticationError("Invalid engine discovery")
            try:
                self.context = _pinned(issuer)
            except (ssl.SSLError, ValueError) as error:
                raise AuthenticationError("Invalid engine discovery") from error
            instance_valid = isinstance(instance, str) and bool(_NONCE.fullmatch(instance))
        if not isinstance(secret, str) or not _HEX.fullmatch(secret) or not instance_valid:
            raise AuthenticationError("Invalid engine discovery")
        self.endpoint, self.secret, self.port, self.host = endpoint, secret, port, host

    def request(self, method: str, target: str, body: bytes = b"", *, timeout: float = 3) -> tuple[int, bytes]:
        if not target.startswith("/") or target.startswith("//") or "\r" in target or "\n" in target:
            raise ValueError("Engine requests require an origin-relative target")
        signed = authorization(self.secret, "control", method, target, self.endpoint, body)
        connection = (http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout) if self.context is None
                      else _TlsConnection(self.port, self.host, self.context, timeout))
        try:
            connection.request(method, target, body=body,
                               headers={"Authorization": signed, "Content-Type": "application/json",
                                        "Host": urlsplit(self.endpoint).netloc})
            response = connection.getresponse()
            content = response.read(MAX_BODY + 1)
            if len(content) > MAX_BODY:
                raise AuthenticationError("Engine response is too large")
            proof = response.getheader(PROOF_HEADER, "")
            if not hmac.compare_digest(proof, response_proof(self.secret, signed, response.status, content)):
                raise AuthenticationError("The listener did not authenticate as this engine")
            return response.status, content
        finally:
            connection.close()

    def browser_url(self) -> str:
        status, content = self.request("POST", TICKET_PATH, b"{}")
        if status != 200:
            raise AuthenticationError("Browser handoff refused")
        value = json.loads(content)
        url = value.get("url", "")
        prefix = f"{self.endpoint}/#roleband="
        if not isinstance(url, str) or not url.startswith(prefix) or not _HEX.fullmatch(url[len(prefix):]):
            raise AuthenticationError("Invalid browser handoff response")
        return url
