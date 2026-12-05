from __future__ import annotations

import ipaddress

from cryptography import x509
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from scapi import server as scserver
from shaker.cert import CN, ensure_cert


def _load(certs):
    return x509.load_pem_x509_certificate((certs / "livemotion.crt").read_bytes())


def test_creates_identity(tmp_path):
    certs = tmp_path / "certs"
    assert ensure_cert(certs) is True
    cert = _load(certs)
    assert cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value == CN == "LiveMotionComm"
    for oid, want in ((NameOID.COUNTRY_NAME, "CA"), (NameOID.STATE_OR_PROVINCE_NAME, "Quebec"),
                      (NameOID.LOCALITY_NAME, "Longueuil"),
                      (NameOID.ORGANIZATION_NAME, "D-BOX Technologies")):
        assert cert.subject.get_attributes_for_oid(oid)[0].value == want
    san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert ipaddress.ip_address("127.0.0.1") in san.get_values_for_type(x509.IPAddress)
    assert {"localhost", "LiveMotionComm"} <= set(san.get_values_for_type(x509.DNSName))
    bc = cert.extensions.get_extension_for_class(x509.BasicConstraints)
    assert bc.critical and bc.value.ca is True
    eku = cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    assert ExtendedKeyUsageOID.SERVER_AUTH in eku
    ku = cert.extensions.get_extension_for_class(x509.KeyUsage).value
    assert ku.digital_signature and ku.key_encipherment and ku.key_cert_sign
    pub = cert.public_key()
    assert isinstance(pub, rsa.RSAPublicKey) and pub.key_size == 2048
    assert (cert.not_valid_after_utc - cert.not_valid_before_utc).days >= 3649


def test_does_not_overwrite(tmp_path):
    certs = tmp_path / "certs"
    ensure_cert(certs)
    names = ("livemotion.crt", "livemotion.key")
    before = [(certs / n).read_bytes() for n in names]
    assert ensure_cert(certs) is False
    assert before == [(certs / n).read_bytes() for n in names]


def test_one_file_is_set_aside_and_pair_recreated(tmp_path):
    certs = tmp_path / "certs"
    certs.mkdir()
    (certs / "livemotion.key").write_bytes(b"stray key")
    assert ensure_cert(certs) is True
    assert (certs / "livemotion.key.bak").read_bytes() == b"stray key"
    assert (certs / "livemotion.crt").exists()
    assert (certs / "livemotion.key").read_bytes() != b"stray key"
    scserver.build_credentials(certs / "livemotion.crt", certs / "livemotion.key")


def test_grpc_accepts_it(tmp_path):
    certs = tmp_path / "certs"
    ensure_cert(certs)
    scserver.build_credentials(certs / "livemotion.crt", certs / "livemotion.key")
