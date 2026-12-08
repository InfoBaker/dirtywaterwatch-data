"""The intermediate certificate store (pipeline/tls_intermediates.py, data/tls/intermediates.json).

maps.burlingtonvt.gov (City of Burlington's beach status layer, read by vt_advisories) sends only its leaf certificate;
the store supplies the public SSL2BUY EMEA intermediate so that verification completes to Sectigo's root in certifi.
Every test is offline: the saved leaf (tests/fixtures/tls) and the stored intermediate are public certificates, and the
handshake test runs a TLS server on 127.0.0.1 with certificates it makes itself."""
from __future__ import annotations

import hashlib
import json
import shutil
import socket
import ssl
import threading
import warnings
from datetime import UTC, datetime, timedelta
from ipaddress import IPv4Address
from pathlib import Path
from unittest.mock import Mock

import certifi
import pytest
import requests
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import AuthorityInformationAccessOID, NameOID
from cryptography.x509.verification import PolicyBuilder, Store, VerificationError

import common
import tls_intermediates as T
from test_http_fallback import http  # noqa: F401  (a fixture)
from test_http_fallback_boundary import WireSocket

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "tls"
LEAF_FILE = FIXTURES / "maps.burlingtonvt.gov-leaf.crt"
BTV_HOST = "maps.burlingtonvt.gov"
BTV_QUERY = f"https://{BTV_HOST}/arcgis/rest/services/BTV_Beach_Status/MapServer/0/query"
NAME = "ssl2buy-emea-rsa-dv-secure-server-ca.crt"
SSL2BUY = "CN=SSL2BUY EMEA RSA Domain Validation Secure Server CA,O=SSL2BUY EMEA LLC,C=AE"
R46 = "CN=Sectigo Public Server Authentication Root R46,O=Sectigo Limited,C=GB"
WHEN = datetime(2026, 12, 8, tzinfo=UTC)          # within the saved leaf's dates (2026-11-02 to 2027-05-19)


def load(path: Path) -> x509.Certificate:
    return x509.load_pem_x509_certificate(path.read_bytes())


def certifi_roots() -> list[x509.Certificate]:
    out = []
    for der in T._ders(Path(certifi.where()).read_bytes()):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")      # one root has a serial newer cryptography warns about
            try:
                out.append(x509.load_der_x509_certificate(der))
            except ValueError:
                continue
    return out


def entries() -> list[dict]:
    return json.loads(T.STORE.read_text())["intermediates"]


@pytest.fixture
def store_copy(tmp_path):
    pem = tmp_path / "intermediates"
    pem.mkdir()
    shutil.copy(T.PEM_DIR / NAME, pem / NAME)
    store = tmp_path / "intermediates.json"
    shutil.copy(T.STORE, store)
    return store, pem


def rewrite(store: Path, **changes) -> None:
    doc = json.loads(store.read_text())
    doc["intermediates"][0].update(changes)
    store.write_text(json.dumps(doc))


# ------------------------------------------------------------------ the committed store


def test_every_stored_intermediate_passes_its_checks_and_its_record_matches_the_certificate():
    rows = entries()
    assert rows and len({r["file"] for r in rows}) == len(rows)
    for row in rows:
        der = T.check(row)
        cert = x509.load_der_x509_certificate(der)
        assert hashlib.sha256(der).hexdigest() == row["sha256"] == cert.fingerprint(hashes.SHA256()).hex()
        assert format(cert.serial_number, "x") == row["serial"]
        assert cert.not_valid_before_utc.isoformat().replace("+00:00", "Z") == row["not_before"]
        assert cert.not_valid_after_utc.isoformat().replace("+00:00", "Z") == row["not_after"]
        assert row["aia_url"].startswith("http://") and row["hosts"] and row["reason"].strip()
        assert (T.PEM_DIR / row["file"]).read_bytes().count(b"BEGIN CERTIFICATE") == 1
        assert b"PRIVATE KEY" not in (T.PEM_DIR / row["file"]).read_bytes()


def test_the_burlington_entry_is_the_issuer_the_saved_leaf_names_at_its_aia_address():
    leaf = load(LEAF_FILE)
    row = next(r for r in entries() if r["file"] == NAME)
    inter = x509.load_der_x509_certificate(T.check(row))
    assert row["hosts"] == [BTV_HOST]
    assert inter.subject == leaf.issuer and row["subject"] == SSL2BUY and row["issuer"] == R46
    aia = leaf.extensions.get_extension_for_class(x509.AuthorityInformationAccess).value
    assert row["aia_url"] in [d.access_location.value for d in aia if d.access_method == AuthorityInformationAccessOID.CA_ISSUERS]
    aki = leaf.extensions.get_extension_for_class(x509.AuthorityKeyIdentifier).value.key_identifier
    assert aki == inter.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value.digest
    leaf.verify_directly_issued_by(inter)        # the intermediate's key signed the leaf


def test_the_saved_leaf_verifies_to_a_certifi_root_with_the_bundle_and_not_without():
    bundle = Path(T.bundle_for(BTV_QUERY))
    text = bundle.read_text()
    assert text.startswith(Path(certifi.where()).read_text().rstrip("\n"))
    in_certifi = set(T._ders(Path(certifi.where()).read_bytes()))
    added = [x509.load_der_x509_certificate(d) for d in T._ders(bundle.read_bytes()) if d not in in_certifi]
    assert [c.subject.rfc4514_string() for c in added] == [SSL2BUY]
    leaf = load(LEAF_FILE)
    verifier = (PolicyBuilder().store(Store(certifi_roots())).time(WHEN)
                .build_server_verifier(x509.DNSName(BTV_HOST)))
    chain = verifier.verify(leaf, added)
    assert [c.subject.rfc4514_string() for c in chain] == ["CN=*.burlingtonvt.gov", SSL2BUY, R46]
    with pytest.raises(VerificationError):
        verifier.verify(leaf, [])                # certifi alone: the read's failure since 2026-12-07
    other = (PolicyBuilder().store(Store(certifi_roots())).time(WHEN)
             .build_server_verifier(x509.DNSName("maps.example.gov")))
    with pytest.raises(VerificationError):
        other.verify(leaf, added)                # the hostname is still checked


# ------------------------------------------------------------------ the store cannot be swapped silently


def test_the_copied_store_loads(store_copy):
    store, pem = store_copy
    assert Path(T.bundle_for(BTV_QUERY, store=store, pem_dir=pem)).is_file()


def test_a_certificate_file_whose_fingerprint_differs_from_the_record_is_refused(store_copy):
    store, pem = store_copy
    shutil.copy(LEAF_FILE, pem / NAME)          # another genuine public certificate in its place
    with pytest.raises(T.TLSStoreError, match="fingerprint on record; refused"):
        T.bundle_for(BTV_QUERY, store=store, pem_dir=pem)


def test_a_record_whose_fingerprint_was_changed_refuses_the_file(store_copy):
    store, pem = store_copy
    fp = entries()[0]["sha256"]
    rewrite(store, sha256=fp[:-1] + ("0" if fp[-1] != "0" else "1"))
    with pytest.raises(T.TLSStoreError, match="fingerprint on record; refused"):
        T.bundle_for(BTV_QUERY, store=store, pem_dir=pem)


def test_a_root_in_certifi_with_the_issuers_name_but_another_key_is_refused(store_copy, tmp_path):
    store, pem = store_copy
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name.from_rfc4514_string(R46)
    fake = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(WHEN - timedelta(days=1))
            .not_valid_after(WHEN + timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True).sign(key, hashes.SHA256()))
    der = fake.public_bytes(serialization.Encoding.DER)
    where = tmp_path / "cacert.pem"
    where.write_text(Path(certifi.where()).read_text() + "\n" + T._pem(der))
    rewrite(store, issuer_root_sha256=hashlib.sha256(der).hexdigest())
    with pytest.raises(T.TLSStoreError, match="does not verify with its root"):
        T.bundle_for(BTV_QUERY, store=store, pem_dir=pem, where=str(where))


def test_an_intermediate_whose_root_is_gone_from_certifi_is_refused(store_copy, tmp_path):
    store, pem = store_copy
    root_fp = entries()[0]["issuer_root_sha256"]
    kept = [T._pem(d) for d in T._ders(Path(certifi.where()).read_bytes()) if hashlib.sha256(d).hexdigest() != root_fp]
    where = tmp_path / "cacert.pem"
    where.write_text("".join(kept))
    with pytest.raises(T.TLSStoreError, match="root is not in the installed certifi"):
        T.bundle_for(BTV_QUERY, store=store, pem_dir=pem, where=str(where))


def test_a_file_with_two_certificates_or_a_record_with_another_subject_is_refused(store_copy):
    store, pem = store_copy
    one = (pem / NAME).read_bytes()
    (pem / NAME).write_bytes(one + LEAF_FILE.read_bytes())
    with pytest.raises(T.TLSStoreError, match="exactly one certificate"):
        T.bundle_for(BTV_QUERY, store=store, pem_dir=pem)
    (pem / NAME).write_bytes(one)
    rewrite(store, subject="CN=Another CA")
    with pytest.raises(T.TLSStoreError, match="subject or issuer"):
        T.bundle_for(BTV_QUERY, store=store, pem_dir=pem)


def test_an_expired_intermediate_and_a_leaf_recorded_as_one_are_refused():
    row = entries()[0]
    with pytest.raises(T.TLSStoreError, match="outside its validity dates"):
        T.check(row, now=datetime(2034, 7, 31, tzinfo=UTC))
    leaf = load(LEAF_FILE)
    with pytest.raises(T.TLSStoreError, match="not a CA certificate"):
        T.check({**row, "file": LEAF_FILE.name, "subject": leaf.subject.rfc4514_string(),
                 "issuer": leaf.issuer.rfc4514_string(), "sha256": leaf.fingerprint(hashes.SHA256()).hex()},
                pem_dir=FIXTURES, now=WHEN)


def test_a_missing_or_unreadable_store_lists_no_host(tmp_path):
    assert T.bundle_for(BTV_QUERY, store=tmp_path / "none.json") is None
    (tmp_path / "bad.json").write_text("{not json")
    assert T.bundle_for(BTV_QUERY, store=tmp_path / "bad.json") is None


# ------------------------------------------------------------------ only the listed hosts, only when the caller chose nothing


def test_only_a_listed_https_host_gets_the_bundle_and_a_callers_own_verify_is_kept():
    bundle = T.bundle_for(BTV_QUERY)
    assert T.with_bundle(BTV_QUERY, None, {"timeout": 5}) == {"timeout": 5, "verify": bundle}
    assert T.with_bundle(BTV_QUERY.replace(BTV_HOST, "MAPS.BurlingtonVT.gov:443"), requests.get, {})["verify"] == bundle
    with requests.Session() as s:
        assert T.with_bundle(BTV_QUERY, s.get, {})["verify"] == bundle
        s.verify = "/some/ca.pem"
        assert T.with_bundle(BTV_QUERY, s.get, {}) == {}                       # the session's own choice
    for url in ("https://services.arcgis.com/x/query", "http://maps.burlingtonvt.gov/x",
                "https://www.burlingtonvt.gov/1219/Beach-Closure-Tracker", "https://burlingtonvt.gov.example.com/"):
        assert T.with_bundle(url, requests.get, {}) == {}
    assert T.with_bundle(BTV_QUERY, requests.get, {"verify": True}) == {"verify": True}
    assert T.with_bundle(BTV_QUERY, Mock(), {}) == {}                          # an injected getter keeps its interface


def test_a_reader_that_replaces_the_requests_session_factory_still_gets_the_bundle(monkeypatch):
    real = requests.Session
    with real() as s:
        monkeypatch.setattr(requests, "Session", lambda: real())     # as notification_pages' tests do
        assert T.with_bundle(BTV_QUERY, s.get, {})["verify"] == T.bundle_for(BTV_QUERY)
        assert T.with_bundle("https://services.arcgis.com/x", s.get, {}) == {}


def test_common_http_get_hands_the_bundle_to_a_listed_hosts_read_and_certifi_to_others(monkeypatch):
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)
    seen = []

    class Recording(requests.Session):
        def get(self, url, **kw):
            seen.append((url, kw.get("verify")))
            r = requests.Response()
            r.status_code, r._content, r.url = 200, b"{}", url
            return r

    with Recording() as s:
        common.http_get(BTV_QUERY, get=s.get, timeout=5)
        common.http_get("https://services.arcgis.com/x/query", get=s.get, timeout=5)
    assert seen == [(BTV_QUERY, T.bundle_for(BTV_QUERY)), ("https://services.arcgis.com/x/query", None)]


# ------------------------------------------------------------------ the bundle in a real handshake (OpenSSL)


def _cert(subject, issuer, key, signer, *, ca, path_length=None, san=None, issuer_key=None):
    b = (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer).public_key(key.public_key())
         .serial_number(x509.random_serial_number())
         .not_valid_before(datetime.now(UTC) - timedelta(days=1)).not_valid_after(datetime.now(UTC) + timedelta(days=30))
         .add_extension(x509.BasicConstraints(ca=ca, path_length=path_length), critical=True)
         .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
         .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key((issuer_key or key).public_key()),
                        critical=False))
    if ca:
        b = b.add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                                          data_encipherment=False, key_agreement=False, key_cert_sign=True,
                                          crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
    else:
        b = (b.add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                                           data_encipherment=False, key_agreement=False, key_cert_sign=False,
                                           crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
             .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
             .add_extension(x509.SubjectAlternativeName(san), critical=False))
    return b.sign(signer, hashes.SHA256())


def _serve(context, sock, rounds):
    for _ in range(rounds):
        try:
            conn, _ = sock.accept()
        except OSError:
            return
        conn.settimeout(10)
        try:
            with context.wrap_socket(conn, server_side=True) as tls:
                data = b""
                while b"\r\n\r\n" not in data:
                    chunk = tls.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                tls.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
        except (ssl.SSLError, OSError):
            conn.close()


def test_a_server_that_sends_only_its_leaf_is_verified_with_the_stores_bundle_and_refused_without(tmp_path):
    keys = [ec.generate_private_key(ec.SECP256R1()) for _ in range(3)]
    root_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "DWW Test Root")])
    inter_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "DWW Test Intermediate")])
    root = _cert(root_name, root_name, keys[0], keys[0], ca=True)
    inter = _cert(inter_name, root_name, keys[1], keys[0], ca=True, path_length=0, issuer_key=keys[0])
    leaf = _cert(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "dww-test.example")]), inter_name, keys[2],
                 keys[1], ca=False, issuer_key=keys[1],
                 san=[x509.DNSName("dww-test.example"), x509.IPAddress(IPv4Address("127.0.0.1"))])
    der = {c: c.public_bytes(serialization.Encoding.DER) for c in (root, inter, leaf)}
    roots = tmp_path / "roots.pem"                    # stands for certifi: the root only
    roots.write_text(T._pem(der[root]))
    pem = tmp_path / "intermediates"
    pem.mkdir()
    (pem / "test-intermediate.crt").write_text(T._pem(der[inter]))
    store = tmp_path / "intermediates.json"
    store.write_text(json.dumps({"intermediates": [{
        "file": "test-intermediate.crt", "subject": inter.subject.rfc4514_string(),
        "issuer": inter.issuer.rfc4514_string(), "sha256": hashlib.sha256(der[inter]).hexdigest(),
        "issuer_root_sha256": hashlib.sha256(der[root]).hexdigest(), "hosts": ["dww-test.example"]}]}))
    bundle = T.bundle_for("https://dww-test.example/x", store=store, pem_dir=pem, where=str(roots))
    assert bundle and Path(bundle).read_text().count("BEGIN CERTIFICATE") == 2

    chain_file, key_file = tmp_path / "server.crt", tmp_path / "server.key"
    chain_file.write_text(T._pem(der[leaf]))         # the server sends its leaf only, as maps.burlingtonvt.gov does
    key_file.write_bytes(keys[2].private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                               serialization.NoEncryption()))
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(chain_file, key_file)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(2)
    sock.settimeout(20)
    worker = threading.Thread(target=_serve, args=(server, sock, 2), daemon=True)
    worker.start()
    url = f"https://127.0.0.1:{sock.getsockname()[1]}/"
    try:
        with requests.Session() as s:
            s.trust_env = False
            assert s.get(url, verify=bundle, timeout=10).text == "ok"
            with pytest.raises(requests.exceptions.SSLError) as refused:
                s.get(url, verify=str(roots), timeout=10)
        assert common.error_category(refused.value) == "tls"
    finally:
        sock.close()
        worker.join(timeout=10)


# ------------------------------------------------------------------ the proxy fallback is unchanged


def test_through_the_fallback_a_listed_host_gets_the_bundle_and_a_certificate_error_stays_terminal(http, monkeypatch):
    # The proxy-aware transport (http_fallback) is unchanged: the bundle reaches urllib3's handshake as the caller's
    # verify, and a certificate error is final, with no proxy tried (test_http_fallback_boundary's rule).
    import urllib3.connection
    import urllib3.util.connection
    h, state = http
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, "proxy", discover)
    monkeypatch.setattr(urllib3.util.connection, "create_connection", lambda *a, **kw: WireSocket(None))
    handshake = Mock(side_effect=ssl.SSLCertVerificationError("unable to get local issuer certificate"))
    monkeypatch.setattr(urllib3.connection, "ssl_wrap_socket", handshake)
    fallback = Mock()
    monkeypatch.setattr(h, "_proxy_get", fallback)
    with requests.Session() as s:
        s.trust_env = False
        with pytest.raises(requests.exceptions.SSLError):
            common.http_get(BTV_QUERY, get=s.get)
    handshake.assert_called_once()
    assert handshake.call_args.kwargs["ca_certs"] == T.bundle_for(BTV_QUERY)
    fallback.assert_not_called()
    discover.assert_not_called()


# ------------------------------------------------------------------ vt_advisories' Burlington read


def test_vt_advisories_reads_burlington_with_the_bundle_and_the_health_department_with_certifi(monkeypatch, tmp_path):
    from requests.adapters import HTTPAdapter
    from ingest import vt_advisories as V
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)
    monkeypatch.setattr(common, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(common, "EVENTS_DIR", tmp_path / "events")
    monkeypatch.setattr(V, "EVENTS_DIR", tmp_path / "events")
    btv = {"features": [{"attributes": {"LocationId": 7, "ResultId": 99, "CyanobacteriaDescription": "Closed",
                                        "StatusReason": "Combined sewer outflow", "ResultDateTime": "12/07/2026 10:30 AM"},
                         "geometry": {"x": -73.2275, "y": 44.4889}}]}
    calls = []

    def send(self, request, stream=False, timeout=None, verify=True, cert=None, proxies=None):
        calls.append((request.url, verify))
        body = btv if BTV_HOST in request.url else {"features": []}
        r = requests.Response()
        r.status_code, r._content, r.url, r.request = 200, json.dumps(body).encode(), request.url, request
        r.headers["Content-Type"] = "application/json"
        r.encoding = "utf-8"
        return r

    monkeypatch.setattr(HTTPAdapter, "send", send)
    assert V.main([]) == 0
    bundle = T.bundle_for(V.BTV)
    btv_calls = [v for u, v in calls if u.startswith(V.BTV)]
    other = [v for u, v in calls if not u.startswith(V.BTV)]
    assert btv_calls and all(v == bundle for v in btv_calls)
    assert other and all(v != bundle and v is not False for v in other)
    doc = json.loads((tmp_path / "events" / "vt-advisories.json").read_text())
    assert doc["meta"]["errors"] is None and doc["meta"]["btv_count"] == 1
    assert [r["source_record_id"] for r in doc["records"]] == ["btv:7:99"]
