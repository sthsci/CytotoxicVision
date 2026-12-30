"""Run with CV_TEST_DESKTOP=1 in an environment with the desktop extra."""
import hashlib
import os
from pathlib import Path
import time
from unittest.mock import Mock

import pytest

if os.environ.get('CV_TEST_DESKTOP') != '1':
    pytest.skip('Desktop checks require an explicit GUI test session', allow_module_level=True)

pytest.importorskip('PyQt6.QtWebEngineWidgets')
from PyQt6.QtCore import QEvent, QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox
import tifffile

from cytotoxicvision import create_demo, launch
from cytotoxicvision.desktop import EditorWindow


def wait_for(app, predicate, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return
        time.sleep(.02)
    raise AssertionError('Timed out waiting for the desktop editor')


def javascript(app, window, script):
    result = []
    window.page.runJavaScript(script, result.append)
    wait_for(app, lambda: len(result) == 1)
    return result[0]


@pytest.fixture(scope='session')
def app():
    application = QApplication.instance() or QApplication(['cytotoxicvision-tests'])
    application.setQuitOnLastWindowClosed(False)
    return application


@pytest.fixture
def editor(tmp_path, app):
    project = create_demo(tmp_path / 'desktop project')
    with launch(project, open_browser=False) as session:
        window = EditorWindow(session)
        window.show()
        wait_for(app, lambda: javascript(app, window, 'document.querySelector("#message")?.textContent || ""').startswith('Ready.'))
        yield app, window, project
        window._close_accepted = True
        window.close()
        window.deleteLater()
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_desktop_save_reload_download_and_unsaved_close(editor, tmp_path, monkeypatch):
    app, window, project = editor
    baseline = {name: hashlib.sha256((project / name).read_bytes()).hexdigest()
                for name in ('images.npy', 'masks.npy', 'project.json')}
    confirmations = []
    def cancel_close(*args):
        confirmations.append(args)
        return QMessageBox.StandardButton.Cancel
    monkeypatch.setattr(QMessageBox, 'question', cancel_close)
    QTest.mouseClick(window.view.focusProxy(), Qt.MouseButton.LeftButton, pos=QPoint(10, 10))
    javascript(app, window, '''
        document.querySelector('#reviewer').value = 'Desktop test';
        selectCell(current().editor.data.find(value => value > 0), false);
        document.querySelector('#delete').click();
    ''')
    assert javascript(app, window, 'anyDirty()')
    assert javascript(app, window, 'current().editor.objects().length') == 1
    window.close()
    wait_for(app, lambda: bool(confirmations))
    assert window.isVisible() and not window.session.closed
    assert javascript(app, window, 'anyDirty()')

    javascript(app, window, 'document.querySelector("#save").click()')
    wait_for(app, lambda: javascript(app, window, 'document.querySelector("#message").textContent').startswith('Saved.'))
    window.view.reload()
    wait_for(app, lambda: javascript(app, window, 'document.querySelector("#message")?.textContent || ""').startswith('Ready.'))
    assert javascript(app, window, 'current().editor.objects().length') == 1
    javascript(app, window, 'document.querySelector("#export").click()')
    wait_for(app, lambda: javascript(app, window, 'document.querySelector("#message").textContent').startswith('Export complete.'))
    download = tmp_path / 'downloaded_masks.tif'
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *args: (str(download), ''))
    completed = []
    def observe(request):
        request.isFinishedChanged.connect(lambda: completed.append(request.isFinished()))
    window.profile.downloadRequested.connect(observe)
    javascript(app, window, 'document.querySelector("#export-result a").click()')
    wait_for(app, lambda: any(completed))
    masks = tifffile.imread(download)
    assert masks.shape == (3, 2, 128, 160)
    assert len(set(masks[0, 0].flat) - {0}) == 1
    assert len(set(masks[1, 0].flat) - {0}) == 2
    assert baseline == {name: hashlib.sha256((project / name).read_bytes()).hexdigest() for name in baseline}
    screenshot = os.environ.get('CV_DESKTOP_SCREENSHOT')
    if screenshot:
        assert window.grab().save(screenshot)
    wait_for(app, lambda: javascript(app, window, '!preferenceQueue.size && !preferenceTask'))
    window.close()
    wait_for(app, lambda: window.session.closed)
    assert not window.isVisible()


def test_cancelled_download_does_not_write(editor, monkeypatch):
    _, window, _ = editor
    request = Mock()
    request.suggestedFileName.return_value = 'masks.tif'
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *args: ('', ''))
    window.download(request)
    request.cancel.assert_called_once()
    request.accept.assert_not_called()


@pytest.mark.parametrize('close_via', ['parent', 'session'])
def test_new_window_keeps_workspace_and_profile_and_closes_with_session(editor, close_via):
    app, window, _ = editor
    original_url = window.page.url().toString()
    javascript(app, window, '''
        document.querySelector('#reviewer').value = 'Parent workspace';
        document.cookie = 'cv_test_scene_profile=shared; SameSite=Lax';
        const link = document.createElement('a');
        link.id = 'test-scene-link'; link.href = location.href + '#scene-viewer';
        link.target = '_blank'; link.rel = 'noopener'; link.textContent = 'Open interactive scene';
        link.style = 'position:fixed;left:20px;top:20px;z-index:99999;background:white;padding:15px';
        document.body.append(link);
    ''')
    def open_viewer():
        QTest.mouseClick(window.view.focusProxy(), Qt.MouseButton.LeftButton, pos=QPoint(60, 45))
        wait_for(app, lambda: len(window._viewers) == 1)
        viewer = next(iter(window._viewers))
        wait_for(app, lambda: viewer.page().url().fragment() == 'scene-viewer')
        results = []
        viewer.page().runJavaScript('document.cookie', results.append)
        wait_for(app, lambda: bool(results))
        assert 'cv_test_scene_profile=shared' in results[0]
        assert viewer.page().profile() is window.profile
        assert viewer.isVisible() and window.isVisible()
        assert window.page.url().toString() == original_url
        assert javascript(app, window, 'document.querySelector("#reviewer").value') == 'Parent workspace'
        return viewer

    first = open_viewer()
    close_requests = []
    first.page().windowCloseRequested.connect(lambda: close_requests.append(True))
    first.page().runJavaScript('window.close()')
    wait_for(app, lambda: bool(close_requests))
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    wait_for(app, lambda: not window._viewers)
    assert window.isVisible() and not window.session.closed

    second = open_viewer()
    destroyed = []
    second.destroyed.connect(lambda: destroyed.append(True))
    if close_via == 'parent':
        window._close_accepted = True
        window.close()
    else:
        window.session.close()
    wait_for(app, lambda: not window._viewers)
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert destroyed and window.session.closed
    assert not window._viewer_check.isActive()
