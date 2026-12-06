"""Offline identity renewal preserves trust and refuses broadened certificate profiles."""

import socket
import ssl
import threading
from datetime import UTC, datetime, timedelta
from ipaddress import ip_address

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from tracker.platform.local_tls import (
    CLOCK_ALLOWANCE,
    ISSUER_LIFETIME,
    Identity,
    IdentityUnavailable,
)

HOST = "roleband-trial-" + "a" * 32 + ".localhost"
NOW = datetime.now(UTC).replace(microsecond=0)


@pytest.fixture(scope="module")
def identity():
    return Identity.create(HOST, NOW)


def verify(identity, now):
    reloaded = Identity.from_material(identity.host, identity.material())
    reloaded.require_current(now)
    assert reloaded.leaf.not_valid_after_utc > now
    assert reloaded.issuer_fingerprint == identity.issuer_fingerprint


def handshake(identity, certificate, name, directory, strict):
    pem = directory / "peer.pem"
    pem.write_bytes(identity.material()["leaf_key"].encode() + certificate.public_bytes(serialization.Encoding.PEM))
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(pem)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    listener.settimeout(5)
    errors = []

    def answer():
        try:
            tcp, _ = listener.accept()
            tcp.settimeout(5)
            with server.wrap_socket(tcp, server_side=True) as stream:
                stream.sendall(b"!")
        except (ssl.SSLError, ConnectionError):
            pass
        except BaseException as error:
            errors.append(error)

    thread = threading.Thread(target=answer)
    thread.start()
    try:
        client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        client.load_verify_locations(cadata=identity.material()["issuer_certificate"])
        if strict:
            client.verify_flags |= ssl.VERIFY_X509_STRICT
        with socket.create_connection(listener.getsockname(), timeout=5) as tcp:
            with client.wrap_socket(tcp, server_hostname=name) as stream:
                assert stream.recv(1) == b"!"
    finally:
        thread.join(timeout=6)
        listener.close()
        assert not thread.is_alive() and not errors


def peer_certificate(identity, name, *, client=False):
    material = identity.material()
    issuer_key = serialization.load_pem_private_key(material["issuer_key"].encode(), password=None)
    san = x509.IPAddress(ip_address(name)) if name[0].isdigit() or name == "::1" else x509.DNSName(name)
    return (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Peer")]))
            .issuer_name(identity.issuer.subject).public_key(identity.leaf.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(NOW - timedelta(minutes=5))
            .not_valid_after(NOW + timedelta(days=1))
            .add_extension(x509.BasicConstraints(False, None), critical=True)
            .add_extension(x509.KeyUsage(True, False, True, False, False, False, False, False, False), critical=True)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()), critical=False)
            .add_extension(x509.SubjectAlternativeName([san]), critical=False)
            .add_extension(x509.ExtendedKeyUsage([
                ExtendedKeyUsageOID.CLIENT_AUTH if client else ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .sign(issuer_key, hashes.SHA256()))


def test_frozen_policy_renews_offline_for_a_year_without_replacing_the_issuer(identity):
    previous = identity
    keys, certificates = set(), set()
    for day in (0, 60, 120, 180, 240, 300, 365):
        now = NOW + timedelta(days=day)
        current = previous.renew(now)
        assert current.issuer_fingerprint == identity.issuer_fingerprint
        assert current.material()["issuer_key"] == identity.material()["issuer_key"]
        verify(current, now)
        keys.add(current.material()["leaf_key"])
        certificates.add(current.leaf_fingerprint)
        previous = Identity.from_material(HOST, current.material())
    assert len(keys) == len(certificates) == 7


def test_return_after_six_months_renews_an_expired_leaf_offline(identity):
    now = NOW + timedelta(days=180)
    with pytest.raises(IdentityUnavailable, match="identity_expired"):
        identity.require_current(now)
    renewed = identity.renew(now)
    verify(renewed, now)
    assert renewed.issuer_fingerprint == identity.issuer_fingerprint


def test_a_current_leaf_is_not_rotated_on_each_poll(identity):
    assert identity.renew(NOW + timedelta(days=59)) is identity
    assert identity.renew(NOW + timedelta(days=60)).leaf_fingerprint != identity.leaf_fingerprint


@pytest.mark.parametrize("day", [ISSUER_LIFETIME.days - 30, ISSUER_LIFETIME.days, ISSUER_LIFETIME.days + 1])
def test_issuer_expiry_requires_explicit_repair_without_a_new_issuer(identity, day):
    before = identity.material()
    with pytest.raises(IdentityUnavailable, match="issuer_expiring"):
        identity.renew(NOW + timedelta(days=day))
    assert identity.material() == before


def test_a_leaf_near_the_end_is_capped_at_issuer_expiry(identity):
    renewed = identity.renew(NOW + ISSUER_LIFETIME - timedelta(days=31))
    assert renewed.leaf.not_valid_after_utc == identity.issuer.not_valid_after_utc
    verify(renewed, NOW + ISSUER_LIFETIME - timedelta(days=31))


@pytest.mark.parametrize("operation", ["renew", "require_current"])
def test_clock_rollback_requires_clock_repair(identity, operation):
    with pytest.raises(IdentityUnavailable, match="clock_before_identity"):
        getattr(identity, operation)(NOW - CLOCK_ALLOWANCE - timedelta(seconds=1))


@pytest.mark.parametrize("name", ["example.com", "roleband.localhost", "child." + HOST,
                                  "127.0.0.1", "::1", "8.8.8.8"])
@pytest.mark.parametrize("strict", [False, True])
def test_the_issuer_cannot_authenticate_other_names_or_ip_addresses(identity, name, tmp_path, strict):
    handshake(identity, identity.leaf, HOST, tmp_path, strict)
    certificate = peer_certificate(identity, name)
    with pytest.raises(ssl.SSLCertVerificationError):
        handshake(identity, certificate, name, tmp_path, strict)


@pytest.mark.parametrize("strict", [False, True])
def test_server_only_issuer_does_not_make_a_client_only_leaf_a_server(identity, tmp_path, strict):
    handshake(identity, identity.leaf, HOST, tmp_path, strict)
    with pytest.raises(ssl.SSLCertVerificationError):
        handshake(identity, peer_certificate(identity, HOST, client=True), HOST, tmp_path, strict)


@pytest.mark.parametrize("host", ["example.com", "*.localhost", "child.roleband.localhost",
                                  "roleband-trial-1.localhost", "ROLEBAND.localhost", "roleband.localhost."])
def test_only_the_production_and_distinct_trial_names_can_be_created(host):
    with pytest.raises(ValueError):
        Identity.create(host, NOW)


def test_production_and_trial_certificates_do_not_cross_authenticate(identity, tmp_path):
    production = Identity.create("roleband.localhost", NOW)
    handshake(identity, identity.leaf, HOST, tmp_path, True)
    with pytest.raises(ssl.SSLCertVerificationError):
        handshake(identity, identity.leaf, production.host, tmp_path, True)
    with pytest.raises(IdentityUnavailable):
        Identity.from_material("roleband.localhost", identity.material())


@pytest.mark.parametrize("field", ["issuer_key", "leaf_key", "issuer_certificate", "leaf_certificate"])
def test_damaged_or_missing_material_is_not_silently_reissued(identity, field):
    value = identity.material()
    value[field] = "damaged private data"
    with pytest.raises(IdentityUnavailable, match="^invalid_identity$"):
        Identity.from_material(HOST, value)
    del value[field]
    with pytest.raises(IdentityUnavailable):
        Identity.from_material(HOST, value)


def test_replaced_keys_and_mixed_generations_are_refused(identity):
    renewed = identity.renew(NOW + timedelta(days=60))
    value = identity.material()
    value["leaf_key"] = renewed.material()["leaf_key"]
    with pytest.raises(IdentityUnavailable):
        Identity.from_material(HOST, value)


def test_private_material_never_appears_in_identity_diagnostics(identity):
    assert "PRIVATE KEY" not in repr(identity)
    assert identity.material()["issuer_key"] not in repr(identity)
    assert identity.issuer_fingerprint in repr(identity)


def test_naive_times_are_refused(identity):
    with pytest.raises(ValueError, match="timezone"):
        identity.renew(NOW.replace(tzinfo=None))
