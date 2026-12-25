"""Ingest/publication separation and supervisor lifetime, without live sources."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_webshare_secret_only_reaches_ingestion_step():
    workflow = yaml.safe_load((ROOT / '.github/workflows/refresh.yml').read_text())
    found = []
    for name, job in workflow['jobs'].items():
        assert 'WEBSHARE_API' not in job.get('env', {})
        for step in job['steps']:
            if 'WEBSHARE_API' in step.get('env', {}):
                found.append((name, step.get('id')))
                assert 'proxy_run.py' in step['run']
                assert 'set -o pipefail' in step['run'] and 'scripts/log_redact.py' in step['run']
                if name == 'probe':   # the dispatch-only probe job (tests/test_tn_tdec_page_probe.py pins it)
                    assert 'ingest.tn_tdec_page_probe' in step['run']
                    assert step['env']['WEBSHARE_RESIDENTIAL_RUN_BYTES'] == '0'
                else:
                    assert '--ingest-only' in step['run']
    assert found == [('refresh', 'ingest'), ('probe', 'probe')]
    refresh = next(s for j in workflow['jobs'].values() for s in j['steps'] if s.get('id') == 'refresh')
    assert '--after-ingest' in refresh['run']
    assert refresh['env']['INGEST_SKIPPED'] == "${{ steps.ingest.outputs.skipped }}"
    assert 'skipped=1' in refresh['run']


def test_ingest_phase_never_uploads_and_finish_does_not_ingest(tmp_path):
    scripts = tmp_path / 'scripts'
    scripts.mkdir()
    shutil.copy(ROOT / 'scripts/refresh-data.sh', scripts)
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    for name in ('make', 'python3', 'sh'):
        path = bin_dir / name
        path.write_text('#!/bin/sh\nprintf "%s %s\\n" "' + name + '" "$*" >> "$TEST_CALLS"\n')
        path.chmod(0o755)
    env = {**os.environ, 'PATH': f'{bin_dir}:' + os.environ['PATH'], 'TEST_CALLS': str(tmp_path / 'calls')}
    run = lambda mode: subprocess.run(['/bin/sh', str(scripts / 'refresh-data.sh'), mode],
                                     env=env, capture_output=True, text=True)
    assert run('--ingest-only').returncode == 0
    calls = (tmp_path / 'calls').read_text()
    assert 'REFRESH_STAGES=obl-sync ingest' in calls
    assert 'upload' not in calls and 'tally' not in calls
    (tmp_path / 'calls').write_text('')
    assert run('--after-ingest').returncode == 0
    calls = (tmp_path / 'calls').read_text()
    assert 'REFRESH_STAGES=provisional-outfalls reaches build charts export' in calls
    assert 'upload-current.sh' in calls
    assert 'WEBSHARE' not in calls


def test_supervisor_removes_api_key_and_cleans_socket(tmp_path):
    out = tmp_path / 'child.json'
    child = ('import json,os,pathlib; '
             'pathlib.Path(os.environ["TEST_OUT"]).write_text(json.dumps('
             '{"key_present": "WEBSHARE_API" in os.environ, "socket": os.environ.get("WEBSHARE_SOCKET")}))')
    env = {**os.environ, 'WEBSHARE_API': 'synthetic-api-value', 'TEST_OUT': str(out)}
    env.pop('GITHUB_ACTIONS', None)
    p = subprocess.run([sys.executable, str(ROOT / 'pipeline/proxy_run.py'), sys.executable, '-c', child],
                       env=env, capture_output=True, text=True, timeout=15)
    assert p.returncode == 0
    result = json.loads(out.read_text())
    assert not result['key_present'] and result['socket']
    assert not Path(result['socket']).exists()
    assert 'synthetic-api-value' not in p.stdout + p.stderr
