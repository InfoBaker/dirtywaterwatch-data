"""Run an ingestion command with a shared, memory-only Webshare cache and body-byte budget.

The residential tier's day ledger (data/build/proxy-residential/ledger.json) is written by this supervisor's state
alone while it runs; its run total is this supervisor's life.

Usage (repository root): pipeline/.venv/bin/python pipeline/proxy_run.py sh scripts/refresh-data.sh --ingest-only
The child receives a private Unix-socket path, never the API key. The socket and server disappear on exit.
"""
from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading

from http_fallback import ProxyFetchError, ProxyState

METHODS = {'proxy', 'available', 'claim', 'refund', 'barrier', 'refused', 'try_host', 'release_host', 'announce',
           'unreachable', 'no_connection', 'residential', 'residential_status', 'residential_claim',
           'residential_refund'}
MAX_MESSAGE = 16384


class Client:
    def __init__(self, path):
        self.path = path

    def _call(self, method, *args):
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
                conn.settimeout(180)
                conn.connect(self.path)
                conn.sendall(json.dumps([method, args]).encode() + b'\n')
                with conn.makefile('rb') as stream:
                    reply = json.loads(stream.readline(MAX_MESSAGE))
            if 'result' in reply:
                return reply['result']
        except Exception:
            pass
        raise ProxyFetchError('proxy service unavailable') from None

    def proxy(self, tier, attempt=0):
        return self._call('proxy', tier, attempt)

    def available(self):
        return self._call('available')

    def claim(self, amount):
        return self._call('claim', amount)

    def refund(self, amount):
        return self._call('refund', amount)

    def barrier(self, host, mark=False):
        return self._call('barrier', host, mark)

    def refused(self, host, note=None):
        return self._call('refused', host, note)

    def try_host(self, host):
        return self._call('try_host', host)

    def release_host(self, host, token, note=None):
        return self._call('release_host', host, token, note)

    def announce(self, host):
        return self._call('announce', host)

    def unreachable(self, host):
        return self._call('unreachable', host)

    def no_connection(self, host, tier, attempt):
        return self._call('no_connection', host, tier, attempt)

    # the residential tier: one session's address, and its bytes under the run's and the day's caps (the day's ledger
    # is the supervisor's to write)
    def residential(self, session):
        return self._call('residential', session)

    def residential_status(self):
        return self._call('residential_status')

    def residential_claim(self, amount):
        return self._call('residential_claim', amount)

    def residential_refund(self, amount):
        return self._call('residential_refund', amount)


def connect(path):
    return Client(path)


@contextlib.contextmanager
def serve(state, path):
    """Private local JSON RPC: no pickles, HTTP listener, disk credential cache or request logging."""
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            try:
                method, args = json.loads(self.rfile.readline(MAX_MESSAGE))
                if method not in METHODS or not isinstance(args, list):
                    raise ValueError('invalid proxy operation')
                reply = {'result': getattr(state, method)(*args)}
            except Exception:
                reply = {'error': 'proxy service unavailable'}
            try:
                self.wfile.write(json.dumps(reply).encode() + b'\n')
            except OSError:
                pass

    class Server(socketserver.ThreadingUnixStreamServer):
        daemon_threads = True

        def handle_error(self, request, client_address):
            # socketserver's default handler prints exception strings.
            pass

    path = Path(path)
    with Server(str(path), Handler) as server:
        path.chmod(0o600)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield
        finally:
            server.shutdown()
            thread.join()
            path.unlink(missing_ok=True)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print('usage: proxy_run.py COMMAND [ARG ...]', file=sys.stderr)
        return 2
    env = dict(os.environ)
    key = env.pop('WEBSHARE_API', '')
    env.pop('WEBSHARE_SOCKET', None)
    if not key:
        return subprocess.call(args, env=env)
    state = ProxyState(key=key)
    # Short path also works on macOS (Unix socket names are limited to 104 bytes).
    with tempfile.TemporaryDirectory(prefix='dww-proxy-', dir='/tmp') as directory:
        path = Path(directory) / 'run.sock'
        with serve(state, path):
            env['WEBSHARE_SOCKET'] = str(path)
            return subprocess.call(args, env=env)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception:
        print('proxy ingestion supervisor failed', file=sys.stderr)
        sys.exit(1)
