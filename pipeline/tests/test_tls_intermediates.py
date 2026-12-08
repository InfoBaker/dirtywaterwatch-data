"""The intermediate certificate store (pipeline/tls_intermediates.py, data/tls/intermediates.json).

maps.burlingtonvt.gov (City of Burlington's beach status layer, read by vt_advisories) sends only its leaf certificate;
the store supplies the public SSL2BUY EMEA intermediate so that verification completes to Sectigo's root in certifi.
Every test is offline: the saved leaf (tests/fixtures/tls) and the stored intermediate are public certificates, and the
handshake test runs a TLS server on 127.0.0.1 with certificates it makes itself."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import ssl
import threading
import time
import warnings
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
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


@pytest.fixture(autouse=True)
def _no_ca_file_from_the_environment(monkeypatch):
    """requests would take REQUESTS_CA_BUNDLE or CURL_CA_BUNDLE over the bundle (tls_intermediates.with_bundle)."""
    monkeypatch.delenv("REQUESTS_CA_BUNDLE", raising=False)
    monkeypatch.delenv("CURL_CA_BUNDLE", raising=False)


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


# ------------------------------------------------------------------ the bundle in real handshakes (OpenSSL, 127.0.0.1)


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


def _der(cert) -> bytes:
    return cert.public_bytes(serialization.Encoding.DER)


class LeafOnlyServer:
    """A TLS server on 127.0.0.1 that sends only its leaf certificate, as maps.burlingtonvt.gov does, and answers each
    request by its path: routes(path) -> (status, headers, body). It records the paths it was asked for and the
    handshakes the client refused."""

    def __init__(self, tmp_path: Path, name: str, leaf, key, routes):
        chain, key_file = tmp_path / f"{name}.crt", tmp_path / f"{name}.key"
        chain.write_text(T._pem(_der(leaf)))
        key_file.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                               serialization.NoEncryption()))
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(chain, key_file)
        self.routes, self.paths, self._refused, self.accepted, self.handled = routes, [], 0, 0, 0
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def _loop(self):
        while not self.stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            self.accepted += 1
            conn.settimeout(10)
            asked = False
            try:
                with self.context.wrap_socket(conn, server_side=True) as tls:
                    data = b""
                    while b"\r\n\r\n" not in data:
                        chunk = tls.recv(4096)
                        if not chunk:
                            break
                        data += chunk
                    if not data:
                        continue
                    asked = True
                    path = data.split(b" ", 2)[1].decode()
                    self.paths.append(path)
                    status, headers, body = self.routes(path)
                    head = "".join(f"{k}: {v}\r\n" for k, v in headers.items())
                    tls.sendall(f"HTTP/1.1 {status} Answer\r\nContent-Length: {len(body)}\r\nConnection: close\r\n"
                                f"{head}\r\n".encode() + body)
            except OSError:              # ssl.SSLError included: the client refused the handshake
                pass
            finally:
                if not asked:            # a connection that never carried a request: the client did not trust us
                    self._refused += 1
                conn.close()
                self.handled += 1

    @property
    def refused(self) -> int:
        """Handshakes the client refused, once every accepted connection is handled (the client's error can come
        before this thread sees the end of the handshake)."""
        deadline = time.monotonic() + 10
        while self.handled < self.accepted and time.monotonic() < deadline:
            time.sleep(0.01)
        return self._refused

    def close(self):
        self.stop.set()
        self.thread.join(timeout=10)
        self.sock.close()


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A private PKI on 127.0.0.1: a root standing for certifi (requests' default CA file and the store's certifi), one
    intermediate in a store listing listed.example, and leaves it signed for listed.example, other.example and
    wrong-name's server; every *.example name resolves to 127.0.0.1. The proxy fallback and every CA or proxy variable
    of the environment are off."""
    for name in ("WEBSHARE_API", "WEBSHARE_SOCKET", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE", "HTTPS_PROXY", "https_proxy",
                 "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NO_PROXY", "*")
    keys = {n: ec.generate_private_key(ec.SECP256R1()) for n in ("root", "inter", "listed", "other")}
    root_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "DWW Test Root")])
    inter_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "DWW Test Intermediate")])
    root = _cert(root_name, root_name, keys["root"], keys["root"], ca=True)
    inter = _cert(inter_name, root_name, keys["inter"], keys["root"], ca=True, path_length=0, issuer_key=keys["root"])
    leaves = {n: _cert(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"{n}.example")]), inter_name, keys[n],
                       keys["inter"], ca=False, issuer_key=keys["inter"], san=[x509.DNSName(f"{n}.example")])
              for n in ("listed", "other")}
    roots = tmp_path / "roots.pem"                     # certifi in this world: the root only
    roots.write_text(T._pem(_der(root)))
    both = tmp_path / "root-and-intermediate.pem"
    both.write_text(T._pem(_der(root)) + T._pem(_der(inter)))
    pem = tmp_path / "intermediates"
    pem.mkdir()
    (pem / "test-intermediate.crt").write_text(T._pem(_der(inter)))
    store = tmp_path / "intermediates.json"
    entry = {"file": "test-intermediate.crt", "subject": inter.subject.rfc4514_string(),
             "issuer": inter.issuer.rfc4514_string(), "sha256": hashlib.sha256(_der(inter)).hexdigest(),
             "issuer_root_sha256": hashlib.sha256(_der(root)).hexdigest(), "hosts": ["listed.example"]}

    def list_hosts(*names):
        store.write_text(json.dumps({"intermediates": [{**entry, "hosts": list(names)}]}))

    list_hosts("listed.example")
    monkeypatch.setattr(T, "STORE", store)
    monkeypatch.setattr(T, "PEM_DIR", pem)
    monkeypatch.setattr(certifi, "where", lambda: str(roots))
    monkeypatch.setattr(requests.adapters, "DEFAULT_CA_BUNDLE_PATH", str(roots))
    real = socket.getaddrinfo

    def resolve(host, port, *a, **kw):
        return real("127.0.0.1" if isinstance(host, str) and host.endswith(".example") else host, port, *a, **kw)

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    servers = []

    def serve(name, routes):
        servers.append(LeafOnlyServer(tmp_path, name, leaves[name], keys[name], routes))
        return servers[-1]

    yield SimpleNamespace(roots=roots, both=both, serve=serve, list_hosts=list_hosts)
    for s in servers:
        s.close()


def ok(body=b"ok"):
    return lambda path: (200, {}, body)


def test_a_server_that_sends_only_its_leaf_is_verified_with_the_stores_bundle_and_refused_without(world):
    a = world.serve("listed", ok(b"listed"))
    url = f"https://listed.example:{a.port}/data"
    bundle = T.bundle_for(url)
    assert bundle and Path(bundle).read_text().count("BEGIN CERTIFICATE") == 2
    with requests.Session() as s:
        assert common.http_get(url, get=s.get, timeout=10).text == "listed"
        assert s.get(url, verify=bundle, timeout=10).text == "listed"
        with pytest.raises(requests.exceptions.SSLError) as refused:
            s.get(url, timeout=10)                         # certifi alone: no intermediate
    assert common.error_category(refused.value) == "tls"


def test_through_requests_the_bundle_still_refuses_a_certificate_for_another_name(world):
    world.list_hosts("listed.example", "wrong-name.example")
    a = world.serve("listed", ok())
    url = f"https://wrong-name.example:{a.port}/"          # the server's certificate names listed.example only
    bundle = T.bundle_for(url)
    assert bundle
    with requests.Session() as s:
        for read in (lambda: s.get(url, verify=bundle, timeout=10), lambda: common.http_get(url, get=s.get, timeout=10)):
            with pytest.raises(requests.exceptions.SSLError) as refused:
                read()
            causes = [e for e in _chain(refused.value) if isinstance(e, ssl.SSLCertVerificationError)]
            assert causes and causes[0].verify_code == 62    # X509_V_ERR_HOSTNAME_MISMATCH, not a chain error
    assert a.paths == [] and a.refused == 2


def _chain(error):
    seen, todo = [], [error]
    while todo:
        e = todo.pop()
        if isinstance(e, BaseException) and e not in seen:
            seen.append(e)
            todo.extend([e.__cause__, e.__context__, *e.args, getattr(e, "reason", None)])
    return seen


def test_a_redirect_from_a_listed_host_to_another_host_is_verified_without_the_stored_intermediate(world):
    b = world.serve("other", ok(b"other"))
    other = f"https://other.example:{b.port}/final"

    def routes(path):
        if path.startswith("/same"):
            return 302, {"Location": "/final"}, b""
        if path.startswith("/other"):
            return 302, {"Location": other}, b""
        if path.startswith("/loop"):
            return 302, {"Location": "/loop"}, b""
        return 200, {}, b"listed"

    a = world.serve("listed", routes)
    base = f"https://listed.example:{a.port}"
    with requests.Session() as s:
        # the hazard: requests keeps one verify through its own redirects, so the bundle would verify other.example
        assert s.get(f"{base}/other", verify=T.bundle_for(base), timeout=10).text == "other"
        assert b.refused == 0
        # through the pipeline the hop to other.example gets certifi alone, which lacks the intermediate it omits
        with pytest.raises(requests.exceptions.SSLError):
            common.http_get(f"{base}/other", get=s.get, timeout=10)
        assert b.refused == 1 and b.paths == ["/final"]
        # a same-host redirect keeps the bundle; the query is not sent again (the Location is the whole address)
        a.paths.clear()
        got = common.http_get(f"{base}/same", get=s.get, params={"q": "1"}, timeout=10)
        assert got.text == "listed" and got.url == f"{base}/final"
        assert [h.status_code for h in got.history] == [302] and a.paths == ["/same?q=1", "/final"]
        # allow_redirects=False gives the redirect itself
        assert common.http_get(f"{base}/same", get=s.get, allow_redirects=False, timeout=10).status_code == 302
        # requests' limit, counted as requests counts it
        s.max_redirects = 3
        a.paths.clear()
        with pytest.raises(requests.TooManyRedirects):
            s.get(f"{base}/loop", verify=T.bundle_for(base), timeout=10)
        theirs, a.paths[:] = len(a.paths), []
        with pytest.raises(requests.TooManyRedirects):
            common.http_get(f"{base}/loop", get=s.get, timeout=10)
        assert len(a.paths) == theirs == 4
        # a host the store lists for the intermediate is verified with it on a hop as well
        world.list_hosts("listed.example", "other.example")
        assert common.http_get(f"{base}/other", get=s.get, timeout=10).text == "other"


def test_a_ca_file_from_the_environment_is_left_to_requests(world, monkeypatch):
    a = world.serve("listed", ok(b"listed"))
    url = f"https://listed.example:{a.port}/"
    with requests.Session() as s:
        for name in ("REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"):
            monkeypatch.setenv(name, str(world.roots))      # a CA file without the intermediate: requests uses it
            assert T.with_bundle(url, s.get, {}) == {} and T.with_bundle(url, None, {}) == {}
            with pytest.raises(requests.exceptions.SSLError):
                common.http_get(url, get=s.get, timeout=10)
            monkeypatch.setenv(name, str(world.both))       # one that holds it: requests reads with it
            assert common.http_get(url, get=s.get, timeout=10).text == "listed"
            monkeypatch.setenv(name, str(world.roots))
            s.trust_env = False                             # a session that ignores the environment gets the bundle
            assert common.http_get(url, get=s.get, timeout=10).text == "listed"
            s.trust_env = True
            monkeypatch.delenv(name)
        monkeypatch.setenv("REQUESTS_CA_BUNDLE", "")        # empty: requests ignores it, so the bundle applies
        assert common.http_get(url, get=s.get, timeout=10).text == "listed"


def test_a_same_size_replacement_that_keeps_the_file_times_is_checked_again(store_copy):
    store, pem = store_copy
    crt = pem / NAME
    assert T.bundle_for(BTV_QUERY, store=store, pem_dir=pem)

    def replace(path: Path, data: bytes):
        st = path.stat()
        assert len(data) == st.st_size
        path.write_bytes(data)
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))

    original = crt.read_bytes()
    lines = original.split(b"\n")
    lines[5] = lines[5][:10] + (b"B" if lines[5][10:11] != b"B" else b"C") + lines[5][11:]
    replace(crt, b"\n".join(lines))                          # one base64 letter: same size, same time, another DER
    with pytest.raises(T.TLSStoreError, match="fingerprint on record; refused"):
        T.bundle_for(BTV_QUERY, store=store, pem_dir=pem)
    replace(crt, original)
    assert T.bundle_for(BTV_QUERY, store=store, pem_dir=pem)
    text = store.read_bytes()
    fp = entries()[0]["sha256"].encode()
    replace(store, text.replace(fp, fp[:-1] + (b"0" if fp[-1:] != b"0" else b"1")))
    with pytest.raises(T.TLSStoreError, match="fingerprint on record; refused"):
        T.bundle_for(BTV_QUERY, store=store, pem_dir=pem)
    replace(store, text.replace(b'"maps.burlingtonvt.gov"', b'"mapz.burlingtonvt.gov"'))
    assert T.bundle_for(BTV_QUERY, store=store, pem_dir=pem) is None
    assert T.hosts(store) == {"mapz.burlingtonvt.gov"}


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
