"""Public intermediate CA certificates for sources whose servers leave theirs out of the TLS handshake.

A server should send its own certificate and the intermediates up to a root. Some send only their own (City of
Burlington's maps.burlingtonvt.gov since 2026-11-02). Browsers and macOS fetch the missing intermediate from the
certificate's Authority Information Access address; Python and requests do not, so the read fails with "unable to get
local issuer certificate". The store data/tls/intermediates.json lists each such certificate (PEM text in a .crt file
under data/tls/intermediates/, since the repository ignores *.pem, its rule for private keys), its SHA-256 fingerprint,
the certifi root that signed it, the AIA address it came from and the hosts that need it.

common.http_get reads a listed host (https only) through read(): the request carries a CA file of certifi's roots
followed by that host's intermediates, unless the caller chose its own verify (in the call or on its Session) or
requests would take a CA file from the environment (REQUESTS_CA_BUNDLE or CURL_CA_BUNDLE, when the session trusts the
environment): then the request is left to requests as it was. Verification stays fully on: the chain must still end at
a root in certifi, the hostname is checked and every certificate's dates apply. No other host's request changes. An
intermediate in a CA file is not a trust anchor of its own under OpenSSL's default flags (the runner's Python 3.12: the
chain must reach its root); on Python 3.13 and later, urllib3 sets OpenSSL's partial-chain flag, under which every
certificate in the CA file is one (checked 2026-12-08: with the flag, maps.burlingtonvt.gov verifies against the
intermediate alone; without it, only with the root as well). So the intermediates are kept out of every other host's
verification, redirects included: a bundled request is sent with allow_redirects=False and read() follows the
redirects itself (requests' limit, a GET stays a GET, the Location resolved as requests resolves it, query parameters
not repeated, credentials and a set Cookie header dropped as requests drops them when the host changes); each hop is
verified with the bundle of its own host when the store lists it, else with requests' default (certifi). And each
certificate is checked before it is used, again whenever the content of its file, of the store or of certifi changes
(content hashes, not file times), and again each day:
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
import contextlib
import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urljoin, urlparse, urlsplit

import certifi
import requests
from requests.exceptions import ChunkedEncodingError, ContentDecodingError, TooManyRedirects
from requests.models import DEFAULT_REDIRECT_LIMIT
from requests.sessions import Session, SessionRedirectMixin   # the class itself: a reader may replace requests.Session
from requests.utils import requote_uri

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / 'data' / 'tls' / 'intermediates.json'
PEM_DIR = ROOT / 'data' / 'tls' / 'intermediates'

_PEM_BLOCK = re.compile(rb'-----BEGIN CERTIFICATE-----(.*?)-----END CERTIFICATE-----', re.S)
_HEX64 = re.compile(r'^[0-9a-f]{64}$')
_HOST = re.compile(r'^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?)+$')
_FILE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.crt$')
_REDIRECTS = SessionRedirectMixin()        # requests' own Location reading and credential rule, without a session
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
    roots = _read(Path(where or certifi.where())) or b''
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
    store, pem_dir, where = store or STORE, pem_dir or PEM_DIR, where or certifi.where()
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


def with_bundle(url, getter, kwargs: dict) -> dict:
    """kwargs for a GET of url: with verify set to the host's bundle when the store lists the host and nothing else
    decides the CA file (the call's verify, a Session.verify other than True, or REQUESTS_CA_BUNDLE / CURL_CA_BUNDLE
    when the session trusts the environment, requests' own rule); otherwise the same kwargs object, unchanged."""
    if 'verify' in kwargs or not _listed(url):
        return kwargs           # every other host's request is left exactly as the caller made it
    session = getattr(getter, '__self__', None)
    if isinstance(session, Session):
        if session.verify is not True:
            return kwargs       # the session's own choice
        trust_env = session.trust_env
    elif getter is not None and getter is not requests.api.get and getter is not requests.get:
        return kwargs           # an injected non-Requests getter keeps its own interface
    else:
        trust_env = True        # requests.get makes a Session that trusts the environment
    if trust_env and (os.environ.get('REQUESTS_CA_BUNDLE') or os.environ.get('CURL_CA_BUNDLE')):
        return kwargs           # requests takes the environment's CA file; left to it
    path = bundle_for(url)
    return kwargs if path is None else {**kwargs, 'verify': path}


def _listed(url) -> bool:
    host = _https_host(url)
    return host is not None and host in hosts()


def _next_kwargs(kwargs: dict, old: str, new: str) -> dict:
    """The caller's kwargs for a redirect hop, as requests rebuilds a redirected GET: no query parameters again (the
    Location is the whole address), no set Cookie header (requests rebuilds it from the cookie jars), and no
    credentials when requests would strip them (another host, or another scheme or port)."""
    out = {k: v for k, v in kwargs.items() if k != 'params'}
    strip = _REDIRECTS.should_strip_auth(old, new)
    if strip:
        out.pop('auth', None)
        out.pop('cookies', None)
    if out.get('headers'):
        drop = {'cookie', 'authorization'} if strip else {'cookie'}
        out['headers'] = {k: v for k, v in out['headers'].items() if str(k).lower() not in drop}
    return out


def read(fetch, url, getter=None, source_id=None, kwargs: dict | None = None):
    """fetch(url, get=getter, source_id=source_id, **kwargs) (http_fallback.get), with a listed host's bundle.

    An unlisted host, or a request whose CA file something else decides (with_bundle), is passed through untouched,
    requests' own redirects included. A bundled request is sent with allow_redirects=False; when the caller allows
    redirects, read() follows them: each Location as requests resolves it, a GET stays a GET (requests changes only
    other methods), requests' limit (the session's max_redirects, else 30) with its TooManyRedirects, and each hop
    verified with its own host's bundle when the store lists that host, else with requests' default, so a stored
    intermediate never verifies a host the store does not list for it. The final answer's history holds the hops."""
    kwargs = dict(kwargs or {})
    opts = with_bundle(url, getter, kwargs)
    if opts is kwargs:
        return fetch(url, get=getter, source_id=source_id, **kwargs)
    follow = kwargs.get('allow_redirects', True)
    session = getattr(getter, '__self__', None)
    limit = session.max_redirects if isinstance(session, Session) else DEFAULT_REDIRECT_LIMIT
    history, current, base = [], url, kwargs
    while True:
        r = fetch(current, get=getter, source_id=source_id, **{**opts, 'allow_redirects': False})
        target = _REDIRECTS.get_redirect_target(r) if follow else None
        if not target:
            if history:
                r.history = history
            return r
        r.history = list(history)
        history.append(r)
        try:
            r.content            # read the hop's body so its connection can be released, as requests does
        except (ChunkedEncodingError, ContentDecodingError, RuntimeError):
            pass
        if len(r.history) >= limit:
            raise TooManyRedirects(f'Exceeded {limit} redirects.', response=r)
        with contextlib.suppress(AttributeError, OSError):
            r.close()
        here = r.url or current
        if target.startswith('//'):
            target = f'{urlparse(here).scheme}:{target}'
        nxt = requote_uri(target) if urlparse(target).netloc else urljoin(here, requote_uri(target))
        base = _next_kwargs(base, current, nxt)
        opts = with_bundle(nxt, getter, base)
        current = nxt
