"""Public intermediate CA certificates for sources whose servers leave theirs out of the TLS handshake.

A server should send its own certificate and the intermediates up to a root. Some send only their own (City of
Burlington's maps.burlingtonvt.gov since 2026-11-02). Browsers and macOS fetch the missing intermediate from the
certificate's Authority Information Access address; Python and requests do not, so the read fails with "unable to get
local issuer certificate". The store data/tls/intermediates.json lists each such certificate (PEM text in a .crt file
under data/tls/intermediates/, since the repository ignores *.pem, its rule for private keys), its SHA-256 fingerprint,
the certifi root that signed it, the AIA address it came from and the hosts that need it.

common.http_get gives a request to a listed host (https only) a CA file of certifi's roots followed by that host's
intermediates, unless the caller chose its own verify. Verification stays fully on: the chain must still end at a root
in certifi, the hostname is checked and every certificate's dates apply. No other host's request changes. An
intermediate in a CA file is not a trust anchor of its own under OpenSSL's default flags (the runner's Python 3.12: the
chain must reach its root); on Python 3.13 and later, urllib3 sets OpenSSL's partial-chain flag, under which every
certificate in the CA file is one (checked 2026-12-08: with the flag, maps.burlingtonvt.gov verifies against the
intermediate alone; without it, only with the root as well). So the intermediates are kept out of every other host's
verification, and each certificate is checked before it is used, every time its file, the store or certifi changes,
and again each day:
  - the file holds exactly one certificate, whose SHA-256 fingerprint equals the store's record (a swapped file is
    refused), with the subject and issuer the store records;
  - it is a CA certificate (basic constraints) and today lies within its dates;
  - the issuing root, found in the installed certifi by the fingerprint the store records, has the certificate's issuer
    as its subject and its key verifies the certificate's signature, so the intermediate is used only while certifi
    still holds its root.
Any failure refuses the host's bundle (TLSStoreError, in the pipeline's own fixed words), so the read fails with that
reason in place of the TLS error. A missing or unreadable store lists no host: every request keeps certifi alone.

The proxy fallback (http_fallback.py) is unchanged: it passes a caller's verify to the proxied attempt as before (the
tunnel's TLS is with the source, so it is verified the same way), and a certificate error stays terminal there.
"""
from __future__ import annotations

import atexit
import base64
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

import certifi

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / 'data' / 'tls' / 'intermediates.json'
PEM_DIR = ROOT / 'data' / 'tls' / 'intermediates'

_PEM_BLOCK = re.compile(rb'-----BEGIN CERTIFICATE-----(.*?)-----END CERTIFICATE-----', re.S)
_HEX64 = re.compile(r'^[0-9a-f]{64}$')
_HOST = re.compile(r'^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?)+$')
_FILE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.crt$')
_lock = threading.Lock()
_cache: dict = {}
_tmp: dict = {}


class TLSStoreError(Exception):
    """The intermediate store refused a certificate; the message names the file and the check, never a secret."""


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


def _stat(path: Path):
    try:
        st = path.stat()
        return (str(path), st.st_mtime_ns, st.st_size)
    except OSError:
        return (str(path), None, None)


def _entries(store: Path) -> list[dict]:
    """The store's entries, or [] when it is missing or unreadable (no host is listed)."""
    key = ('entries', _stat(store))
    if key not in _cache:
        try:
            doc = json.loads(store.read_text())
            rows = doc.get('intermediates') if isinstance(doc, dict) else None
            rows = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
        except (OSError, ValueError):
            rows = []
        _cache[key] = rows
    return _cache[key]


def _entry_hosts(entry: dict) -> set[str]:
    hosts = entry.get('hosts')
    if not isinstance(hosts, list):
        return set()
    return {h.lower() for h in hosts if isinstance(h, str) and _HOST.match(h.lower())}


def hosts(store: Path | None = None) -> set[str]:
    """Every host the store lists."""
    return set().union(*(_entry_hosts(e) for e in _entries(store or STORE)))


def _roots(where: str) -> dict[str, bytes]:
    """certifi's certificates by SHA-256 fingerprint of their DER (no certificate is parsed here)."""
    key = ('roots', _stat(Path(where)))
    if key not in _cache:
        _cache[key] = {hashlib.sha256(der).hexdigest(): der for der in _ders(Path(where).read_bytes())}
    return _cache[key]


def check(entry: dict, pem_dir: Path | None = None, where: str | None = None, now: datetime | None = None) -> bytes:
    """The DER of one stored intermediate after every check in the module's docstring; TLSStoreError otherwise."""
    from cryptography import x509
    from cryptography.exceptions import InvalidSignature

    name = entry.get('file')
    if not isinstance(name, str) or not _FILE.match(name):
        raise TLSStoreError('tls store: an entry names no certificate file')
    label = f'tls store: {name}'
    want = entry.get('sha256')
    if not isinstance(want, str) or not _HEX64.match(want.replace(':', '').lower()):
        raise TLSStoreError(f'{label} has no SHA-256 fingerprint on record')
    try:
        ders = _ders(((pem_dir or PEM_DIR) / name).read_bytes())
    except OSError:
        raise TLSStoreError(f'{label} is missing') from None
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
    root_der = _roots(where or certifi.where()).get(root_fp.lower()) if isinstance(root_fp, str) else None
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
    lists, or None for any other address. TLSStoreError when a certificate the host needs fails a check."""
    try:
        parts = urlsplit(str(url))
        host = (parts.hostname or '').lower()
    except ValueError:
        return None
    if parts.scheme != 'https' or not host:
        return None
    store, pem_dir, where = store or STORE, pem_dir or PEM_DIR, where or certifi.where()
    entries = [e for e in _entries(store) if host in _entry_hosts(e)]
    if not entries:
        return None
    files = tuple(_stat(pem_dir / e['file']) if isinstance(e.get('file'), str) and _FILE.match(e['file'])
                  else None for e in entries)
    day = datetime.now(UTC).date().isoformat()        # the dates are checked again on a new day
    key = ('bundle', host, _stat(store), files, _stat(Path(where)), day)
    with _lock:
        if key in _cache and Path(_cache[key]).is_file():
            return _cache[key]
        ders = [check(e, pem_dir, where) for e in entries]
        text = Path(where).read_text(encoding='utf-8').rstrip('\n') + '\n'
        for e, der in zip(entries, ders):
            text += f"\n# {e['subject']} (data/tls/intermediates/{e['file']})\n" + _pem(der)
        data = text.encode('utf-8')
        path = _tmpdir() / f'{hashlib.sha256(data).hexdigest()[:24]}.pem'
        if not path.is_file():
            fd, tmp = tempfile.mkstemp(dir=path.parent, suffix='.tmp')
            with os.fdopen(fd, 'wb') as f:
                f.write(data)
            os.replace(tmp, path)
        _cache[key] = str(path)
        return _cache[key]


def with_bundle(url, getter, kwargs: dict) -> dict:
    """kwargs for a GET of url: with verify set to the host's bundle when the store lists the host and the caller set no
    verify of its own (neither in kwargs nor on its requests.Session); otherwise unchanged."""
    if 'verify' in kwargs or not _listed(url):
        return kwargs           # every other host's request is left exactly as the caller made it
    import requests
    from requests.sessions import Session   # the class itself: a reader or a test may replace requests.Session
    session = getattr(getter, '__self__', None)
    if isinstance(session, Session):
        if session.verify is not True:
            return kwargs       # the session's own choice
    elif getter is not None and getter is not requests.api.get and getter is not requests.get:
        return kwargs           # an injected non-Requests getter keeps its own interface
    path = bundle_for(url)
    return kwargs if path is None else {**kwargs, 'verify': path}


def _listed(url) -> bool:
    try:
        parts = urlsplit(str(url))
        return parts.scheme == 'https' and (parts.hostname or '').lower() in hosts()
    except ValueError:
        return False
