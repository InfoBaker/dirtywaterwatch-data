"""The intermediate certificate store (pipeline/tls_intermediates.py, data/tls/intermediates.json).

maps.burlingtonvt.gov (City of Burlington's beach status layer, read by vt_advisories) sends only its leaf certificate;
the store supplies the public SSL2BUY EMEA intermediate so that verification completes to Sectigo's root in certifi.
The bundle is chosen in requests' transport, hop by hop (tls_intermediates.install). Every test is offline: the saved
leaf (tests/fixtures/tls) and the stored intermediate are public certificates, and the handshake tests run TLS servers on
127.0.0.1 with certificates they make themselves."""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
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
from requests.adapters import HTTPAdapter
from urllib3.response import HTTPResponse

import common
import tls_intermediates as T
from test_http_fallback import http, response  # noqa: F401  (http: a fixture)
from test_http_fallback_boundary import PLAIN_403, WireSocket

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
    """requests takes REQUESTS_CA_BUNDLE or CURL_CA_BUNDLE over its default, and the hook then leaves it alone."""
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


# ------------------------------------------------------------------ the transport hook: each hop, only a listed host, only verify=True


def record_transport(monkeypatch, answer=lambda url: b"{}"):
    """requests' own transport down to the connection pool: HTTPAdapter.send (with the hook) runs as in a read, and
    the pool it asks for records the hop's address and the verify it was given, then answers with answer(url)."""
    seen = []

    class Pool:
        def __init__(self, url):
            self.url = url

        def urlopen(self, method, url, **kw):
            return HTTPResponse(body=io.BytesIO(answer(self.url)), headers={"Content-Type": "application/json"},
                                status=200, preload_content=False, decode_content=False)

    def connection(self, request, verify, proxies=None, cert=None):
        seen.append((request.url, verify))
        return Pool(request.url)

    monkeypatch.setattr(HTTPAdapter, "get_connection_with_tls_context", connection)
    return seen


def test_ca_file_swaps_only_verify_true_for_a_listed_https_host():
    bundle = T.bundle_for(BTV_QUERY)
    assert bundle and T.ca_file(BTV_QUERY, True) == bundle
    assert T.ca_file(BTV_QUERY.replace(BTV_HOST, "MAPS.BurlingtonVT.gov:443"), True) == bundle
    assert T.ca_file(BTV_QUERY, False) is False                       # the caller's choice, left alone
    assert T.ca_file(BTV_QUERY, "/a/ca-file.pem") == "/a/ca-file.pem"  # an explicit or environment CA file
    for url in ("https://services.arcgis.com/x/query", "http://maps.burlingtonvt.gov/x",
                "https://www.burlingtonvt.gov/1219/Beach-Closure-Tracker", "https://burlingtonvt.gov.example.com/"):
        assert T.ca_file(url, True) is True


def test_the_hook_is_installed_once_on_requests_transport_and_does_nothing_without_requests(monkeypatch):
    first = HTTPAdapter.send
    assert getattr(first, T._MARK, False)                             # installed when common was imported
    assert T.install() is True and T.install() is True
    assert HTTPAdapter.send is first and not getattr(first.__wrapped__, T._MARK, False)
    monkeypatch.setitem(sys.modules, "requests.adapters", None)       # an interpreter without requests
    assert T.install() is False


def test_common_still_loads_on_its_own_by_path_as_state_paths_loads_it(tmp_path):
    # scripts/state_paths.py runs under the runner's system Python (-I, no requests) and loads pipeline/common.py by
    # path, without its folder on the import path, for error_text: the hook's import must not break that.
    code = ("import importlib.util, sys; spec = importlib.util.spec_from_file_location('dww_common', sys.argv[1]); "
            "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); "
            "print(m.error_text(TimeoutError('synthetic')))")
    alone = tmp_path / "pipeline" / "common.py"
    alone.parent.mkdir()
    shutil.copy(common.__file__, alone)
    want = common.error_text(TimeoutError("synthetic"))
    for path in (common.__file__, alone):         # beside tls_intermediates.py (as in the checkout), and with nothing
        p = subprocess.run([sys.executable, "-I", "-c", code, str(path)], capture_output=True, text=True, cwd=tmp_path,
                           timeout=60)
        assert p.returncode == 0 and p.stdout.strip() == want, p.stderr[-500:]


def test_every_way_a_reader_sends_gets_the_bundle_for_a_listed_host_and_nothing_else_changes(monkeypatch):
    seen = record_transport(monkeypatch)
    bundle, other = T.bundle_for(BTV_QUERY), "https://services.arcgis.com/x/query"
    early = requests.Session()                                       # a session made before anything else here
    requests.get(BTV_QUERY, timeout=5)
    early.get(BTV_QUERY, timeout=5)
    common.http_get(BTV_QUERY, timeout=5)
    common.http_get(BTV_QUERY, get=early.get, timeout=5)
    real = requests.Session
    monkeypatch.setattr(requests, "Session", lambda: real())          # a replaced factory, as notification_pages' tests do
    with requests.Session() as s:
        s.mount("https://", HTTPAdapter(max_retries=2))              # a reader's own adapter
        s.get(BTV_QUERY, timeout=5)
    assert [v for _, v in seen] == [bundle] * 5
    seen.clear()
    with real() as s:
        s.get(other, timeout=5)                                       # another host: requests' default
        s.get(BTV_QUERY.replace("https:", "http:"), timeout=5)        # plain http: nothing to verify
        s.get(BTV_QUERY, verify=False, timeout=5)                     # the caller's choices stay
        s.get(BTV_QUERY, verify=certifi.where(), timeout=5)
        s.verify = certifi.where()
        s.get(BTV_QUERY, timeout=5)
    assert [v for _, v in seen] == [True, True, False, certifi.where(), certifi.where()]
    early.close()


# ------------------------------------------------------------------ real handshakes (OpenSSL) on 127.0.0.1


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
    """A TLS server on 127.0.0.1 that sends only its leaf certificate, as maps.burlingtonvt.gov does, one thread per
    connection. routes(path) -> (status, headers, body). It records every request (method, path, lower-cased headers,
    body), the connections it accepted and the handshakes the client refused. keep_alive: answer several requests on
    one connection (else each answer says Connection: close)."""

    def __init__(self, tmp_path: Path, name: str, leaf, key, routes, keep_alive=False):
        chain, key_file = tmp_path / f"{name}.crt", tmp_path / f"{name}.key"
        chain.write_text(T._pem(_der(leaf)))
        key_file.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                               serialization.NoEncryption()))
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(chain, key_file)
        self.routes, self.keep_alive, self.requests = routes, keep_alive, []
        self.accepted = self.handled = self._refused = 0
        self._count = threading.Lock()
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    @property
    def paths(self) -> list[str]:
        return [r["path"] for r in self.requests]

    def _loop(self):
        while not self.stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            with self._count:
                self.accepted += 1
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _handle(self, conn):
        conn.settimeout(10)
        asked = False
        try:
            with self.context.wrap_socket(conn, server_side=True) as tls:
                buf = b""
                while True:
                    while b"\r\n\r\n" not in buf:
                        chunk = tls.recv(65536)
                        if not chunk:
                            return
                        buf += chunk
                    head, buf = buf.split(b"\r\n\r\n", 1)
                    lines = head.decode("latin-1").split("\r\n")
                    method, path = lines[0].split(" ")[:2]
                    headers = {k.strip().lower(): v.strip() for k, v in (x.split(":", 1) for x in lines[1:] if ":" in x)}
                    size = int(headers.get("content-length") or 0)
                    while len(buf) < size:
                        chunk = tls.recv(65536)
                        if not chunk:
                            break
                        buf += chunk
                    body, buf = buf[:size], buf[size:]
                    asked = True
                    self.requests.append({"method": method, "path": path, "headers": headers, "body": body})
                    status, extra, payload = self.routes(path)
                    lines = [f"HTTP/1.1 {status} Answer", f"Content-Length: {len(payload)}",
                             *([] if self.keep_alive else ["Connection: close"]), *(f"{k}: {v}" for k, v in extra.items())]
                    tls.sendall(("\r\n".join(lines) + "\r\n\r\n").encode() + payload)
                    if not self.keep_alive:
                        return
        except OSError:              # ssl.SSLError included: the client refused the handshake
            pass
        finally:
            with self._count:
                if not asked:        # a connection that never carried a request: the client did not trust us
                    self._refused += 1
                self.handled += 1
            conn.close()

    @property
    def refused(self) -> int:
        """Handshakes the client refused, once every accepted connection is handled (the client's error can come
        before this server's thread sees the end of the handshake)."""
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
    intermediate in a store listing listed.example, and leaves it signs for listed.example, other.example and both
    names; every *.example name resolves to 127.0.0.1. The proxy fallback and every CA or proxy variable of the
    environment are off."""
    for name in ("WEBSHARE_API", "WEBSHARE_SOCKET", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE", "HTTPS_PROXY", "https_proxy",
                 "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NO_PROXY", "*")
    monkeypatch.setenv("NETRC", str(tmp_path / "no-netrc"))
    keys = {n: ec.generate_private_key(ec.SECP256R1()) for n in ("root", "inter", "listed", "other", "both")}
    root_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "DWW Test Root")])
    inter_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "DWW Test Intermediate")])
    root = _cert(root_name, root_name, keys["root"], keys["root"], ca=True)
    inter = _cert(inter_name, root_name, keys["inter"], keys["root"], ca=True, path_length=0, issuer_key=keys["root"])
    names = {"listed": ["listed.example"], "other": ["other.example"], "both": ["listed.example", "other.example"]}
    leaves = {n: _cert(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, sans[0])]), inter_name, keys[n],
                       keys["inter"], ca=False, issuer_key=keys["inter"], san=[x509.DNSName(s) for s in sans])
              for n, sans in names.items()}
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

    def list_hosts(*hosts):
        store.write_text(json.dumps({"intermediates": [{**entry, "hosts": list(hosts)}]}))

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

    def serve(name, routes, keep_alive=False):
        servers.append(LeafOnlyServer(tmp_path, name, leaves[name], keys[name], routes, keep_alive))
        return servers[-1]

    yield SimpleNamespace(roots=roots, both=both, serve=serve, list_hosts=list_hosts)
    for s in servers:
        s.close()


def ok(body=b"ok"):
    return lambda path: (200, {}, body)


def _chain(error):
    seen, todo = [], [error]
    while todo:
        e = todo.pop()
        if isinstance(e, BaseException) and e not in seen:
            seen.append(e)
            todo.extend([e.__cause__, e.__context__, *e.args, getattr(e, "reason", None)])
    return seen


def test_a_server_that_sends_only_its_leaf_is_verified_with_the_stores_bundle_and_refused_without(world):
    a = world.serve("listed", ok(b"listed"))
    url = f"https://listed.example:{a.port}/data"
    bundle = T.bundle_for(url)
    assert bundle and Path(bundle).read_text().count("BEGIN CERTIFICATE") == 2
    with requests.Session() as s:
        assert common.http_get(url, get=s.get, timeout=10).text == "listed"
        assert requests.get(url, timeout=10).text == "listed"
        with pytest.raises(requests.exceptions.SSLError) as refused:
            s.get(url, verify=str(world.roots), timeout=10)   # certifi's roots alone: no intermediate
    assert common.error_category(refused.value) == "tls"


def test_through_requests_the_bundle_still_refuses_a_certificate_for_another_name(world):
    world.list_hosts("listed.example", "wrong-name.example")
    a = world.serve("listed", ok())
    url = f"https://wrong-name.example:{a.port}/"          # the server's certificate names listed.example only
    with requests.Session() as s:
        for read in (lambda: s.get(url, timeout=10), lambda: common.http_get(url, get=s.get, timeout=10)):
            with pytest.raises(requests.exceptions.SSLError) as refused:
                read()
            causes = [e for e in _chain(refused.value) if isinstance(e, ssl.SSLCertVerificationError)]
            assert causes and causes[0].verify_code == 62    # X509_V_ERR_HOSTNAME_MISMATCH, not a chain error
    assert a.paths == [] and a.refused == 2


def _redirects(other_url):
    def routes(path):
        if path.startswith("/same") or path.startswith("/post"):
            return 302, {"Location": "/final"}, b""
        if path.startswith("/other"):
            return 302, {"Location": other_url}, b""
        if path.startswith("/cookie"):
            return 302, {"Location": "/final", "Set-Cookie": "hop=synthetic-value; Path=/"}, b""
        return 200, {}, b"listed"
    return routes


def test_a_redirect_from_a_listed_host_to_another_host_is_verified_without_the_stored_intermediate(world):
    b = world.serve("other", ok(b"other"))
    a = world.serve("listed", _redirects(f"https://other.example:{b.port}/final"))
    base = f"https://listed.example:{a.port}"
    with requests.Session() as s:
        # the bundle would verify other.example (requests keeps a caller's own verify through its redirects)
        assert s.get(f"{base}/other", verify=T.bundle_for(base), timeout=10).text == "other"
        assert b.refused == 0
        # the hook gives each hop its own host's CA file: other.example is unlisted, so certifi alone, which fails
        for read in (lambda: common.http_get(f"{base}/other", get=s.get, timeout=10),
                     lambda: common.http_get(f"{base}/other", timeout=10)):
            with pytest.raises(requests.exceptions.SSLError):
                read()
        assert b.refused == 2 and b.paths == ["/final"]
        # a same-host redirect keeps the bundle; the query is not sent again (requests' own redirects)
        a.requests.clear()
        got = common.http_get(f"{base}/same", get=s.get, params={"q": "1"}, timeout=10)
        assert got.text == "listed" and got.url == f"{base}/final"
        assert [h.status_code for h in got.history] == [302] and a.paths == ["/same?q=1", "/final"]
        assert common.http_get(f"{base}/same", get=s.get, allow_redirects=False, timeout=10).status_code == 302
        # a host the store lists for the intermediate is verified with it on a hop as well
        world.list_hosts("listed.example", "other.example")
        assert common.http_get(f"{base}/other", get=s.get, timeout=10).text == "other"


def test_a_session_authorization_header_is_stripped_by_requests_before_the_other_host(world):
    world.list_hosts("listed.example", "other.example")       # so that the other host's hop is read and recorded
    b = world.serve("other", ok(b"other"))
    a = world.serve("listed", _redirects(f"https://other.example:{b.port}/final"))
    with requests.Session() as s:
        s.headers["Authorization"] = "Bearer synthetic-session-value"
        got = common.http_get(f"https://listed.example:{a.port}/other", get=s.get, timeout=10)
    assert got.text == "other"
    assert a.requests[0]["headers"]["authorization"] == "Bearer synthetic-session-value"
    assert b.requests and all("authorization" not in r["headers"] for r in b.requests)


def test_a_post_redirected_with_302_reaches_the_next_hop_as_a_get_without_its_body(world):
    a = world.serve("listed", _redirects(""))
    with requests.Session() as s:
        got = common.http_get(f"https://listed.example:{a.port}/post", get=s.post, data=b"field=synthetic", timeout=10)
    assert got.text == "listed"
    first, second = a.requests
    assert (first["method"], first["body"]) == ("POST", b"field=synthetic")
    assert (second["method"], second["path"], second["body"]) == ("GET", "/final", b"")
    assert "content-length" not in second["headers"] and "content-type" not in second["headers"]


def test_a_cookie_set_on_a_same_host_redirect_reaches_the_next_hop_with_requests_get(world):
    a = world.serve("listed", _redirects(""))
    got = common.http_get(f"https://listed.example:{a.port}/cookie", timeout=10)   # the getter is requests.get
    assert got.text == "listed" and a.paths == ["/cookie", "/final"]
    assert a.requests[1]["headers"].get("cookie") == "hop=synthetic-value"


def test_a_connection_opened_with_the_bundle_is_never_reused_for_a_host_that_should_not_have_it(world):
    # One server, one port, a certificate for both names; only listed.example is listed. A kept-alive connection
    # verified with the bundle for listed.example must not carry other.example's request: that one opens its own
    # connection, verified with certifi alone, which fails (the server omits the intermediate).
    srv = world.serve("both", ok(b"both"), keep_alive=True)
    listed, other = f"https://listed.example:{srv.port}/", f"https://other.example:{srv.port}/"
    with requests.Session() as s:
        assert common.http_get(listed, get=s.get, timeout=10).text == "both"
        assert common.http_get(listed, get=s.get, timeout=10).text == "both"
        assert srv.accepted == 1                                       # the second read reused the first connection
        with pytest.raises(requests.exceptions.SSLError):
            common.http_get(other, get=s.get, timeout=10)
        assert srv.accepted == 2 and srv.paths == ["/", "/"]
        keys = {(k.key_host, k.key_ca_certs) for k in s.get_adapter(listed).poolmanager.pools.keys()}
        assert keys == {("listed.example", T.bundle_for(listed)), ("other.example", None)}


def test_a_ca_file_from_the_environment_is_left_to_requests(world, monkeypatch):
    a = world.serve("listed", ok(b"listed"))
    url = f"https://listed.example:{a.port}/"
    with requests.Session() as s:
        for name in ("REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"):
            monkeypatch.setenv(name, str(world.roots))      # a CA file without the intermediate: requests uses it
            with pytest.raises(requests.exceptions.SSLError):
                common.http_get(url, get=s.get, timeout=10)
            with pytest.raises(requests.exceptions.SSLError):
                common.http_get(url, timeout=10)
            monkeypatch.setenv(name, str(world.both))       # one that holds it: requests reads with it
            assert common.http_get(url, get=s.get, timeout=10).text == "listed"
            monkeypatch.setenv(name, str(world.roots))
            s.trust_env = False                             # a session that ignores the environment gets the bundle
            assert common.http_get(url, get=s.get, timeout=10).text == "listed"
            s.trust_env = True
            monkeypatch.delenv(name)
        monkeypatch.setenv("REQUESTS_CA_BUNDLE", "")        # empty: requests ignores it, so the bundle applies
        assert common.http_get(url, get=s.get, timeout=10).text == "listed"


def test_a_refused_store_fails_only_its_hosts_read(world, tmp_path):
    a = world.serve("listed", ok(b"listed"))
    (T.PEM_DIR / "test-intermediate.crt").write_text(LEAF_FILE.read_text())   # swapped
    with requests.Session() as s:
        with pytest.raises(T.TLSStoreError, match="fingerprint on record; refused"):
            common.http_get(f"https://listed.example:{a.port}/", get=s.get, timeout=10)
    assert a.accepted == 0                                   # refused before any connection


# ------------------------------------------------------------------ the proxy fallback is unchanged


def test_through_the_fallback_a_listed_host_gets_the_bundle_and_a_certificate_error_stays_terminal(http, monkeypatch):
    # The proxy-aware transport (http_fallback) is unchanged: the bundle reaches urllib3's handshake through the
    # transport hook, and a certificate error is final, with no proxy tried (test_http_fallback_boundary's rule).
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


def test_the_fallback_judges_the_redirect_chains_final_answer_for_the_original_address(world, http, monkeypatch):
    # As on main: requests follows the redirect, and http_fallback sees the final answer (a plain 403) and retries the
    # address the reader asked for, not the hop.
    h, state = http
    a = world.serve("listed", lambda path: (302, {"Location": "/blocked"}, b"") if path == "/start"
                    else (403, {"Content-Type": "text/html"}, PLAIN_403))
    start = f"https://listed.example:{a.port}/start"
    fallback = Mock(return_value=response(url=start))
    monkeypatch.setattr(h, "_proxy_get", fallback)
    with requests.Session() as s:
        got = common.http_get(start, get=s.get, timeout=10)
    assert got.status_code == 200 and a.paths == ["/start", "/blocked"]
    fallback.assert_called_once()
    assert fallback.call_args.args[1] == start


# ------------------------------------------------------------------ the same-size replacement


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


# ------------------------------------------------------------------ vt_advisories' Burlington read


def test_vt_advisories_reads_burlington_with_the_bundle_and_the_health_department_with_certifi(monkeypatch, tmp_path):
    from ingest import vt_advisories as V
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)
    monkeypatch.setattr(common, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(common, "EVENTS_DIR", tmp_path / "events")
    monkeypatch.setattr(V, "EVENTS_DIR", tmp_path / "events")
    btv = {"features": [{"attributes": {"LocationId": 7, "ResultId": 99, "CyanobacteriaDescription": "Closed",
                                        "StatusReason": "Combined sewer outflow", "ResultDateTime": "12/07/2026 10:30 AM"},
                         "geometry": {"x": -73.2275, "y": 44.4889}}]}
    calls = record_transport(monkeypatch, lambda url: json.dumps(btv if BTV_HOST in url else {"features": []}).encode())
    assert V.main([]) == 0
    bundle = T.bundle_for(V.BTV)
    btv_calls = [v for u, v in calls if u.startswith(V.BTV)]
    other = [v for u, v in calls if not u.startswith(V.BTV)]
    assert btv_calls and all(v == bundle for v in btv_calls)
    assert other and all(v is True for v in other)
    doc = json.loads((tmp_path / "events" / "vt-advisories.json").read_text())
    assert doc["meta"]["errors"] is None and doc["meta"]["btv_count"] == 1
    assert [r["source_record_id"] for r in doc["records"]] == ["btv:7:99"]
