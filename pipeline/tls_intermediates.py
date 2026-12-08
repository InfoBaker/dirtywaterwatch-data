"""Public intermediate CA certificates for sources whose servers leave theirs out of the TLS handshake.

A server should send its own certificate and the intermediates up to a root. Some send only their own (City of
Burlington's maps.burlingtonvt.gov since 2026-11-02). Browsers and macOS fetch the missing intermediate from the
certificate's Authority Information Access address; Python and requests do not, so the read fails with "unable to get
local issuer certificate". The store data/tls/intermediates.json lists each such certificate (PEM text in a .crt file
under data/tls/intermediates/, since the repository ignores *.pem, its rule for private keys), its SHA-256 fingerprint,
the certifi root that signed it, the AIA address it came from and the hosts that need it.

Where it applies: in requests' transport, once per hop. install() (run when common is imported, so in every reader
process) wraps requests.adapters.HTTPAdapter.send, which requests calls once for every request it sends, each redirect
hop included, with that hop's own request.url and verify; requests 2.34 (installed and pinned) chooses the connection
pool (get_connection_with_tls_context, whose pool key holds the CA file) and the certificate check (cert_verify) from
the verify given to send. ca_file() swaps verify for the host's bundle (certifi's roots, then that host's
intermediates) only when verify is exactly True and the hop's https host is listed. Everything else is left to requests:
an explicit CA file or verify=False, a CA file requests took from REQUESTS_CA_BUNDLE or CURL_CA_BUNDLE (its
merge_environment_settings has already turned verify into that path), redirects with their limit, method rules,
credential stripping and cookies, and every unlisted host, so a redirect from a listed host to another host is verified
with certifi alone. A connection opened with the bundle sits in a pool keyed by host, port and CA file, so it is never
reused for a hop that should not have it. The wrapper is on the class, so sessions made before install(), requests.get,
mounted HTTPAdapter instances and http_fallback's proxied attempts (which call the adapter's send) all get it; a
transport that is not an HTTPAdapter is untouched. install() is idempotent (the wrapper is marked) and does nothing in an
interpreter without requests (the runner's system Python runs scripts/removal_list.py, which imports common), which is
also why requests and certifi are imported here only when needed.

Verification stays fully on: the chain must still end at a root in certifi, the hostname is checked and every
certificate's dates apply. An intermediate in a CA file is not a trust anchor of its own under OpenSSL's default flags
(the runner's Python 3.12: the chain must reach its root); on Python 3.13 and later, urllib3 sets OpenSSL's
partial-chain flag, under which every certificate in the CA file is one (checked 2026-12-08: with the flag,
maps.burlingtonvt.gov verifies against the intermediate alone; without it, only with the root as well). So the
intermediates are kept out of every other host's verification, and each certificate is checked before it is used,
again whenever the content of its file, of the store or of certifi changes (content hashes, not file times), and again
each day:
  - the file holds exactly one certificate, whose SHA-256 fingerprint equals the store's record (a swapped file is
    refused), with the subject and issuer the store records;
  - it is a CA certificate (basic constraints) and today lies within its dates;
  - the issuing root, found in the installed certifi by the fingerprint the store records, has the certificate's issuer
    as its subject and its key verifies the certificate's signature, so the intermediate is used only while certifi
    still holds its root.
Any failure refuses the host's bundle (TLSStoreError, in the pipeline's own fixed words, raised from the transport), so
that host's read fails with that reason in place of the TLS error; no other host is affected. A missing or unreadable
store lists no host: every request keeps certifi alone.

The proxy fallback (http_fallback.py) is unchanged: its proxied attempt goes through the same transport, so the tunnel's
TLS to a listed host is verified the same way, and a certificate error stays terminal there.
"""
from __future__ import annotations

import atexit
import base64
import functools
import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / 'data' / 'tls' / 'intermediates.json'
PEM_DIR = ROOT / 'data' / 'tls' / 'intermediates'

_PEM_BLOCK = re.compile(rb'-----BEGIN CERTIFICATE-----(.*?)-----END CERTIFICATE-----', re.S)
_HEX64 = re.compile(r'^[0-9a-f]{64}$')
_HOST = re.compile(r'^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?)+$')
_FILE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.crt$')
_MARK = '_dww_intermediates'
_lock = threading.Lock()
_install_lock = threading.Lock()
_cache: dict = {}
_tmp: dict = {}


class TLSStoreError(Exception):
    """The intermediate store refused a certificate; the message names the file and the check, never a secret."""


def _certifi_where() -> str:
    import certifi
    return certifi.where()


def _ders(data: bytes) -> list[bytes]:
    """The DER bytes of each PEM certificate block in data (a block that is not base64 is skipped)."""
    out = []
    for body in _PEM_BLOCK.findall(data):
        try:
            out.append(base64.b64decode(b''.join(body.split()), validate=True))
        except ValueError:
            continue
    return out


def _pem(der: bytes) -> str:
    b64 = base64.b64encode(der).decode('ascii')
    return '-----BEGIN CERTIFICATE-----\n' + '\n'.join(b64[i:i + 64] for i in range(0, len(b64), 64)) + \
        '\n-----END CERTIFICATE-----\n'


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except OSError:
        return None


def _digest(data: bytes | None) -> str | None:
    return None if data is None else hashlib.sha256(data).hexdigest()


def _entries(store: Path) -> tuple[str | None, list[dict]]:
    """The store's content hash and entries ([] when it is missing or unreadable: no host is listed). Read on every
    call (the file is a few kilobytes), so a change is seen whatever happens to its size or time."""
    data = _read(store)
    key = ('entries', _digest(data))
    if key not in _cache:
        try:
            doc = json.loads(data) if data is not None else None
            rows = doc.get('intermediates') if isinstance(doc, dict) else None
            rows = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
        except ValueError:
            rows = []
        _cache[key] = rows
    return key[1], _cache[key]


def _entry_hosts(entry: dict) -> set[str]:
    hosts = entry.get('hosts')
    if not isinstance(hosts, list):
        return set()
    return {h.lower() for h in hosts if isinstance(h, str) and _HOST.match(h.lower())}


def hosts(store: Path | None = None) -> set[str]:
    """Every host the store lists."""
    return set().union(*(_entry_hosts(e) for e in _entries(store or STORE)[1]))


def _https_host(url) -> str | None:
    try:
        parts = urlsplit(str(url))
        host = (parts.hostname or '').lower()
    except ValueError:
        return None
    return host if parts.scheme == 'https' and host else None


def _roots(data: bytes) -> dict[str, bytes]:
    """certifi's certificates by SHA-256 fingerprint of their DER (no certificate is parsed here)."""
    key = ('roots', _digest(data))
    if key not in _cache:
        _cache[key] = {hashlib.sha256(der).hexdigest(): der for der in _ders(data)}
    return _cache[key]


def _file_bytes(entry: dict, pem_dir: Path) -> bytes | None:
    name = entry.get('file')
    return _read(pem_dir / name) if isinstance(name, str) and _FILE.match(name) else None


def check(entry: dict, pem_dir: Path | None = None, where: str | None = None, now: datetime | None = None) -> bytes:
    """The DER of one stored intermediate after every check in the module's docstring; TLSStoreError otherwise."""
    roots = _read(Path(where or _certifi_where())) or b''
    return _checked(entry, _file_bytes(entry, pem_dir or PEM_DIR), roots, now)


def _checked(entry: dict, data: bytes | None, roots: bytes, now: datetime | None = None) -> bytes:
    from cryptography import x509
    from cryptography.exceptions import InvalidSignature

    name = entry.get('file')
    if not isinstance(name, str) or not _FILE.match(name):
        raise TLSStoreError('tls store: an entry names no certificate file')
    label = f'tls store: {name}'
    want = entry.get('sha256')
    if not isinstance(want, str) or not _HEX64.match(want.replace(':', '').lower()):
        raise TLSStoreError(f'{label} has no SHA-256 fingerprint on record')
    if data is None:
        raise TLSStoreError(f'{label} is missing')
    ders = _ders(data)
    if len(ders) != 1:
        raise TLSStoreError(f'{label} does not hold exactly one certificate')
    der = ders[0]
    if hashlib.sha256(der).hexdigest() != want.replace(':', '').lower():
        raise TLSStoreError(f'{label} does not match the fingerprint on record; refused')
    try:
        cert = x509.load_der_x509_certificate(der)
        subject, issuer = cert.subject.rfc4514_string(), cert.issuer.rfc4514_string()
        ca = cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
    except (ValueError, x509.ExtensionNotFound):
        raise TLSStoreError(f'{label} is not a readable CA certificate') from None
    if subject != entry.get('subject') or issuer != entry.get('issuer'):
        raise TLSStoreError(f'{label} names a subject or issuer other than the one on record')
    if not ca:
        raise TLSStoreError(f'{label} is not a CA certificate')
    now = now or datetime.now(UTC)
    if not cert.not_valid_before_utc <= now <= cert.not_valid_after_utc:
        raise TLSStoreError(f'{label} is outside its validity dates; replace it from its AIA address')
    root_fp = entry.get('issuer_root_sha256')
    root_der = _roots(roots).get(root_fp.lower()) if isinstance(root_fp, str) else None
    if root_der is None:
        raise TLSStoreError(f'{label}: its root is not in the installed certifi; refused')
    try:
        root = x509.load_der_x509_certificate(root_der)
        if root.subject != cert.issuer:
            raise ValueError('issuer')
        cert.verify_directly_issued_by(root)
    except (ValueError, TypeError, InvalidSignature):
        raise TLSStoreError(f'{label}: its signature does not verify with its root in certifi; refused') from None
    return der


def _tmpdir() -> Path:
    if 'dir' not in _tmp or not Path(_tmp['dir']).is_dir():
        _tmp['dir'] = tempfile.mkdtemp(prefix='dww-tls-')
        atexit.register(shutil.rmtree, _tmp['dir'], True)
    return Path(_tmp['dir'])


def bundle_for(url, store: Path | None = None, pem_dir: Path | None = None, where: str | None = None) -> str | None:
    """The CA file (certifi's roots, then the host's checked intermediates) for an https address whose host the store
    lists, or None for any other address. TLSStoreError when a certificate the host needs fails a check. The checks
    run again whenever the content of the store, a certificate file or certifi changes, and each day."""
    host = _https_host(url)
    if host is None:
        return None
    store, pem_dir, where = store or STORE, pem_dir or PEM_DIR, where or _certifi_where()
    digest, rows = _entries(store)
    entries = [e for e in rows if host in _entry_hosts(e)]
    if not entries:
        return None
    files = [_file_bytes(e, pem_dir) for e in entries]
    roots = _read(Path(where)) or b''
    day = datetime.now(UTC).date().isoformat()
    key = ('bundle', host, digest, tuple(_digest(f) for f in files), _digest(roots), day)
    with _lock:
        cached = _cache.get(key)
        if cached and Path(cached).is_file():
            return cached
        ders = [_checked(e, f, roots) for e, f in zip(entries, files)]
        data = roots.rstrip(b'\n') + b'\n' + b''.join(
            f"\n# {e['subject']} ({e['file']})\n{_pem(der)}".encode('utf-8') for e, der in zip(entries, ders))
        path = _tmpdir() / f'{hashlib.sha256(data).hexdigest()[:24]}.pem'
        if not path.is_file():
            fd, tmp = tempfile.mkstemp(dir=path.parent, suffix='.tmp')
            with os.fdopen(fd, 'wb') as f:
                f.write(data)
            os.replace(tmp, path)
        _cache[key] = str(path)
        return _cache[key]


def ca_file(url, verify):
    """The verify for one hop: the host's bundle when verify is exactly True (requests' default, after
    merge_environment_settings has applied any REQUESTS_CA_BUNDLE or CURL_CA_BUNDLE the session honours) and the store
    lists the hop's https host; otherwise verify itself. TLSStoreError when the host's bundle is refused."""
    if verify is not True:
        return verify
    host = _https_host(url)
    if host is None or host not in hosts():
        return verify
    return bundle_for(url) or verify


def install() -> bool:
    """Wrap requests.adapters.HTTPAdapter.send once per process so that each hop's verify passes through ca_file. True
    when the wrapper is in place, False in an interpreter without requests. Calling it again changes nothing."""
    try:
        from requests.adapters import HTTPAdapter
    except ImportError:
        return False
    with _install_lock:
        send = HTTPAdapter.send
        if getattr(send, _MARK, False):
            return True

        @functools.wraps(send)
        def send_with_intermediates(self, request, stream=False, timeout=None, verify=True, cert=None, proxies=None):
            return send(self, request, stream=stream, timeout=timeout, verify=ca_file(request.url, verify),
                        cert=cert, proxies=proxies)

        setattr(send_with_intermediates, _MARK, True)
        HTTPAdapter.send = send_with_intermediates
        return True
