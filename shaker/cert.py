"""The TLS identity the game's D-BOX client connects to.

Same identity `scripts/make_cert.sh` produces, made by the app itself on first
start so nobody needs OpenSSL.
"""
from __future__ import annotations

import datetime
import ipaddress
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

CN = "LiveMotionComm"
CERT_NAME = "livemotion.crt"
KEY_NAME = "livemotion.key"
_DAYS = 3650


def _make_pair() -> tuple[bytes, bytes]:
    """(certificate PEM, private key PEM), self-signed."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "CA"),
        x509.NameAttribute(NameOID.STATE_OR_PROVINCE_NAME, "Quebec"),
        x509.NameAttribute(NameOID.LOCALITY_NAME, "Longueuil"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "D-BOX Technologies"),
        x509.NameAttribute(NameOID.COMMON_NAME, CN),
    ])
    # Start a day back so a slightly wrong clock does not make it "not yet valid".
    now = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=1)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=_DAYS + 1))
        .add_extension(x509.SubjectAlternativeName([
            x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
            x509.DNSName("localhost"),
            x509.DNSName(CN),
        ]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(x509.KeyUsage(
            digital_signature=True, key_encipherment=True, key_cert_sign=True,
            content_commitment=False, data_encipherment=False, key_agreement=False,
            crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),
                       critical=False)
        .sign(key, hashes.SHA256())
    )
    return (
        cert.public_bytes(serialization.Encoding.PEM),
        key.private_bytes(serialization.Encoding.PEM,
                          serialization.PrivateFormat.PKCS8,
                          serialization.NoEncryption()),
    )


def ensure_cert(certs: Path) -> bool:
    """Make sure `certs` holds a certificate and key; True if it created them.

    Never overwrites a complete pair. If only one of the two exists it is kept
    as `<name>.bak` and a fresh pair is made.
    """
    certs.mkdir(parents=True, exist_ok=True)
    cert_path, key_path = certs / CERT_NAME, certs / KEY_NAME
    have = [p for p in (cert_path, key_path) if p.exists()]
    if len(have) == 2:
        return False
    for stray in have:
        stray.replace(stray.with_name(stray.name + ".bak"))
    cert_pem, key_pem = _make_pair()
    key_path.write_bytes(key_pem)
    cert_path.write_bytes(cert_pem)
    return True
