"""Offline, exact-hostname TLS identities; certificate trust is a separate operation."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from ipaddress import ip_network

from cryptography import x509
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID, SignatureAlgorithmOID

#: Long enough that the issuer the account trusted once is never due for repair in an install's life.
ISSUER_LIFETIME = timedelta(days=20 * 365)
LEAF_LIFETIME = timedelta(days=90)
RENEW_BEFORE = timedelta(days=30)
CLOCK_ALLOWANCE = timedelta(minutes=5)
_HOST = re.compile(r"roleband(?:-trial-[0-9a-f]{32})?\.localhost")
_MATERIAL = {"issuer_certificate", "issuer_key", "leaf_certificate", "leaf_key"}


class IdentityUnavailable(ValueError):
    """Identity material needs explicit repair; it must not be silently replaced."""


def hostname(value: str) -> str:
    if not _HOST.fullmatch(value):
        raise ValueError("A local TLS identity requires the production or isolated trial hostname")
    return value


def instant(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Certificate time must include a timezone")
    return value.astimezone(UTC).replace(microsecond=0)


def _constraints(host: str) -> x509.NameConstraints:
    # DNS constraints do not constrain IP SANs. Excluding both IP families keeps
    # an exact-host issuer from authenticating unrelated numeric addresses.
    return x509.NameConstraints([x509.DNSName(host)], [x509.DNSName("." + host),
        x509.IPAddress(ip_network("0.0.0.0/0")), x509.IPAddress(ip_network("::/0"))])


def _usage(ca: bool) -> x509.KeyUsage:
    return x509.KeyUsage(not ca, False, not ca, False, False, ca, ca, False, False)


def _certificate(key: rsa.RSAPrivateKey, issuer_key: rsa.RSAPrivateKey, *, host: str,
                 now: datetime, issuer: x509.Certificate | None = None) -> x509.Certificate:
    ca = issuer is None
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "RoleBand local issuer" if ca else host)])
    builder = (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer.subject if issuer else subject)
               .public_key(key.public_key()).serial_number(x509.random_serial_number())
               .not_valid_before(now - CLOCK_ALLOWANCE)
               .not_valid_after(now + ISSUER_LIFETIME if issuer is None
                                else min(now + LEAF_LIFETIME, issuer.not_valid_after_utc))
               .add_extension(x509.BasicConstraints(ca, 0 if ca else None), critical=True)
               .add_extension(_usage(ca), critical=True)
               .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
               .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
               .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()), critical=False))
    if ca:
        builder = builder.add_extension(_constraints(host), critical=True)
    else:
        builder = builder.add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), critical=False)
    return builder.sign(issuer_key, hashes.SHA256())


def _key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _pem(key: rsa.RSAPrivateKey) -> bytes:
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def _check_certificate(cert: x509.Certificate, key: rsa.RSAPrivateKey, issuer: x509.Certificate,
                       issuer_key: rsa.RSAPrivateKey, host: str, *, ca: bool) -> None:
    cert.verify_directly_issued_by(issuer)
    if cert.signature_algorithm_oid != SignatureAlgorithmOID.RSA_WITH_SHA256:
        raise ValueError("Unexpected certificate signature algorithm")
    if cert.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo) != (
            key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)):
        raise ValueError("The certificate and its private key differ")
    expected: list[tuple[x509.ExtensionType, bool]] = [
        (x509.BasicConstraints(ca, 0 if ca else None), True), (_usage(ca), True),
        (x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False),
        (x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False),
        (x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()), False),
        (_constraints(host), True) if ca else (x509.SubjectAlternativeName([x509.DNSName(host)]), False),
    ]
    if len(cert.extensions) != len(expected):
        raise ValueError("Unexpected certificate extensions")
    for extension, critical in expected:
        actual = cert.extensions.get_extension_for_oid(extension.oid)
        if actual.critical != critical or actual.value != extension:
            raise ValueError("The certificate does not match the local TLS profile")
    lifetime = cert.not_valid_after_utc - cert.not_valid_before_utc
    if not timedelta(0) < lifetime <= (ISSUER_LIFETIME if ca else LEAF_LIFETIME) + CLOCK_ALLOWANCE:
        raise ValueError("Unexpected certificate lifetime")
    if not ca and (cert.not_valid_before_utc < issuer.not_valid_before_utc
                   or cert.not_valid_after_utc > issuer.not_valid_after_utc):
        raise ValueError("The server certificate outlives its issuer")


@dataclass(frozen=True, repr=False)
class Identity:
    host: str
    issuer: x509.Certificate = field(repr=False)
    leaf: x509.Certificate = field(repr=False)
    _issuer_key: rsa.RSAPrivateKey = field(repr=False)
    _leaf_key: rsa.RSAPrivateKey = field(repr=False)

    @property
    def issuer_fingerprint(self) -> str:
        return self.issuer.fingerprint(hashes.SHA256()).hex()

    @property
    def leaf_fingerprint(self) -> str:
        return self.leaf.fingerprint(hashes.SHA256()).hex()

    def __repr__(self) -> str:
        return f"Identity(host={self.host!r}, issuer={self.issuer_fingerprint!r}, leaf={self.leaf_fingerprint!r})"

    @classmethod
    def create(cls, host: str, now: datetime) -> Identity:
        host, now = hostname(host), instant(now)
        issuer_key, leaf_key = _key(), _key()
        issuer = _certificate(issuer_key, issuer_key, host=host, now=now)
        leaf = _certificate(leaf_key, issuer_key, host=host, now=now, issuer=issuer)
        return cls(host, issuer, leaf, issuer_key, leaf_key)

    def renew(self, now: datetime) -> Identity:
        now = instant(now)
        if now < self.issuer.not_valid_before_utc or now < self.leaf.not_valid_before_utc:
            raise IdentityUnavailable("clock_before_identity")
        if self.issuer.not_valid_after_utc <= now + RENEW_BEFORE:
            raise IdentityUnavailable("issuer_expiring")
        if self.leaf.not_valid_after_utc > now + RENEW_BEFORE:
            return self
        key = _key()
        return Identity(self.host, self.issuer,
                        _certificate(key, self._issuer_key, host=self.host, now=now, issuer=self.issuer),
                        self._issuer_key, key)

    def require_current(self, now: datetime) -> None:
        now = instant(now)
        if now < max(self.issuer.not_valid_before_utc, self.leaf.not_valid_before_utc):
            raise IdentityUnavailable("clock_before_identity")
        if now >= min(self.issuer.not_valid_after_utc, self.leaf.not_valid_after_utc):
            raise IdentityUnavailable("identity_expired")

    def material(self) -> dict[str, str]:
        """Private persistence bytes; these values must never enter diagnostics."""
        return {"issuer_certificate": self.issuer.public_bytes(serialization.Encoding.PEM).decode("ascii"),
                "issuer_key": _pem(self._issuer_key).decode("ascii"),
                "leaf_certificate": self.leaf.public_bytes(serialization.Encoding.PEM).decode("ascii"),
                "leaf_key": _pem(self._leaf_key).decode("ascii")}

    def server_pem(self) -> bytes:
        return _pem(self._leaf_key) + self.leaf.public_bytes(serialization.Encoding.PEM)

    @classmethod
    def from_material(cls, host: str, value: dict[str, str]) -> Identity:
        host = hostname(host)
        try:
            if set(value) != _MATERIAL or not all(isinstance(item, str) for item in value.values()):
                raise ValueError("Unexpected identity fields")
            certs = [x509.load_pem_x509_certificate(value[name].encode("ascii"))
                     for name in ("issuer_certificate", "leaf_certificate")]
            keys = [serialization.load_pem_private_key(value[name].encode("ascii"), password=None)
                    for name in ("issuer_key", "leaf_key")]
            if not all(isinstance(key, rsa.RSAPrivateKey) and key.key_size == 2048
                       and key.public_key().public_numbers().e == 65537 for key in keys):
                raise ValueError("Unexpected private key algorithm")
            issuer_key, leaf_key = keys
            assert isinstance(issuer_key, rsa.RSAPrivateKey) and isinstance(leaf_key, rsa.RSAPrivateKey)
            issuer, leaf = certs
            _check_certificate(issuer, issuer_key, issuer, issuer_key, host, ca=True)
            _check_certificate(leaf, leaf_key, issuer, issuer_key, host, ca=False)
            identity = cls(host, issuer, leaf, issuer_key, leaf_key)
            if identity.material() != value:
                raise ValueError("Identity encoding is not canonical")
            return identity
        except (ValueError, TypeError, InvalidSignature, UnsupportedAlgorithm,
                x509.ExtensionNotFound, x509.DuplicateExtension, x509.InvalidVersion,
                x509.UnsupportedGeneralNameType):
            raise IdentityUnavailable("invalid_identity") from None
