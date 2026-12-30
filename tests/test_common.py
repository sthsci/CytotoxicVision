"""Atomic status publication preserves snapshots during concurrent Windows reads."""
import errno
import json
from pathlib import Path
import sys
from threading import Event, Thread

import pytest

from cytotoxicvision import common


class Clock:
    def __init__(self):
        self.elapsed = 0.
        self.pauses = []

    def monotonic(self):
        return self.elapsed

    def sleep(self, seconds):
        assert seconds > 0
        self.pauses.append(seconds)
        self.elapsed += seconds


def windows_error(code):
    error = PermissionError(errno.EACCES, 'File is temporarily held by a reader')
    error.winerror = code
    return error


@pytest.mark.parametrize('code', [5, 32, 33])
def test_atomic_json_retries_transient_windows_replacement(tmp_path, monkeypatch, code):
    path = tmp_path / 'state.json'
    common.atomic_json(path, {'state': 'running'})
    clock, attempts = Clock(), []
    replace = Path.replace

    def held_twice(source, target):
        assert common.read_json(path) == {'state': 'running'}
        assert json.loads(source.read_text()) == {'state': 'completed'}
        attempts.append(source)
        if len(attempts) <= 2:
            raise windows_error(code)
        return replace(source, target)

    monkeypatch.setattr(common, 'time', clock)
    monkeypatch.setattr(Path, 'replace', held_twice)
    common.atomic_json(path, {'state': 'completed'})
    assert common.read_json(path) == {'state': 'completed'}
    assert len(attempts) == 3 and len(set(attempts)) == 1
    assert len(clock.pauses) == 2 and clock.elapsed < 2
    assert not list(tmp_path.glob('*.partial'))


@pytest.mark.parametrize('code', [5, 32, 33])
def test_atomic_json_exhausted_windows_denial_preserves_original(tmp_path, monkeypatch, code):
    path = tmp_path / 'state.json'
    common.atomic_json(path, {'state': 'running'})
    original = path.read_bytes()
    clock, attempts = Clock(), []
    error = windows_error(code)

    def denied(source, target):
        assert path.read_bytes() == original
        assert json.loads(source.read_text()) == {'state': 'completed'}
        attempts.append(source)
        raise error

    monkeypatch.setattr(common, 'time', clock)
    monkeypatch.setattr(Path, 'replace', denied)
    with pytest.raises(PermissionError) as failure:
        common.atomic_json(path, {'state': 'completed'})
    assert failure.value is error
    assert 1 < len(attempts) < 100 and len(set(attempts)) == 1
    assert 0 < clock.elapsed <= 2 and max(clock.pauses) <= .1
    assert path.read_bytes() == original and not list(tmp_path.glob('*.partial'))


@pytest.mark.parametrize('error', [PermissionError(errno.EACCES, 'Permanent permissions'),
                                  OSError(errno.ENOSPC, 'No space'), windows_error(87)])
def test_atomic_json_does_not_retry_unrelated_errors(tmp_path, monkeypatch, error):
    path = tmp_path / 'state.json'
    common.atomic_json(path, {'state': 'running'})
    original = path.read_bytes()
    clock, attempts = Clock(), []

    def denied(source, target):
        attempts.append(source)
        raise error

    monkeypatch.setattr(common, 'time', clock)
    monkeypatch.setattr(Path, 'replace', denied)
    with pytest.raises(OSError) as failure:
        common.atomic_json(path, {'state': 'completed'})
    assert failure.value is error and len(attempts) == 1 and not clock.pauses
    assert path.read_bytes() == original and not list(tmp_path.glob('*.partial'))


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows denies replacement while a normal reader is open')
def test_atomic_json_waits_for_actual_windows_reader(tmp_path, monkeypatch):
    path = tmp_path / 'state.json'
    common.atomic_json(path, {'state': 'running'})
    blocked = Event()
    sharing_errors, failures = [], []
    replace = Path.replace

    def observe_replacement(source, target):
        try:
            return replace(source, target)
        except OSError as exc:
            sharing_errors.append(getattr(exc, 'winerror', None))
            blocked.set()
            raise

    def writer():
        try:
            common.atomic_json(path, {'state': 'completed'})
        except BaseException as exc:
            failures.append(exc)

    monkeypatch.setattr(Path, 'replace', observe_replacement)
    with path.open('rb') as reader:
        thread = Thread(target=writer)
        thread.start()
        observed = blocked.wait(5)
        original = json.loads(reader.read())
    thread.join(5)
    assert observed and sharing_errors and set(sharing_errors) <= {5, 32, 33}
    assert original == {'state': 'running'}
    assert not thread.is_alive() and not failures
    assert common.read_json(path) == {'state': 'completed'}
    assert not list(tmp_path.glob('*.partial'))
