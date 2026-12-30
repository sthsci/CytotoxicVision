"""Repeat the existing workflow checks while retaining exact failure evidence."""
from pathlib import Path
import json
import os
import platform
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
artifacts = root / 'test-artifacts/windows-diagnostic'
artifacts.mkdir(parents=True, exist_ok=True)
repetitions = int(os.environ.get('CV_DIAGNOSTIC_REPETITIONS', '30'))
assert 1 <= repetitions <= 100
(artifacts / 'environment.json').write_text(json.dumps(dict(platform=platform.platform(), python=sys.version,
    executable=sys.executable, repetitions=repetitions,
    commit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()), indent=2), encoding='utf-8')
(artifacts / 'requirements.txt').write_text(subprocess.check_output([sys.executable, '-m', 'pip', 'freeze'], text=True), encoding='utf-8')
atomic = subprocess.run([sys.executable, '-m', 'pytest', '-vv', '--tb=long', '--showlocals',
                        '--basetemp', str(artifacts / 'atomic'), 'tests/test_common.py'],
                       cwd=root, capture_output=True, text=True, errors='replace', timeout=60)
(artifacts / 'atomic.log').write_text(atomic.stdout + atomic.stderr, encoding='utf-8')
print(atomic.stdout + atomic.stderr, flush=True)
if atomic.returncode:
    raise SystemExit(atomic.returncode)
for iteration in range(1, repetitions + 1):
    print(f'Workflow diagnostic repetition {iteration}/{repetitions}', flush=True)
    command = [sys.executable, '-m', 'pytest', '-vv', '--tb=long', '--showlocals',
               '--basetemp', str(artifacts / f'run-{iteration:02d}'),
               'tests/test_workflow_runs.py::test_stop_after_never_submits_later_stage']
    result = subprocess.run(command, cwd=root, capture_output=True, text=True, errors='replace', timeout=180)
    text = result.stdout + result.stderr
    (artifacts / f'run-{iteration:02d}.log').write_text(text, encoding='utf-8')
    print(text, flush=True)
    if result.returncode:
        print('Stopped at the first failure; retained task receipts, state files and worker logs.', flush=True)
        raise SystemExit(result.returncode)
print(f'All {repetitions} repetitions passed; no root cause established.', flush=True)
