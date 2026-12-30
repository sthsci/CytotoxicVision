"""Scene publication must respect selected-boundary edits and late cancellation."""
import threading

import pytest

from cytotoxicvision.common import Conflict
from test_analysis_integration import prepared
from test_scene_export import rendered
from test_selected_masks import opened, save


def test_scene_refuses_selected_boundary_edit_during_render(tmp_path, monkeypatch):
    store, labels = prepared(tmp_path)
    with store:
        dataset, editor = opened(store)
        try:
            revision = store.state()['revision']

            def render(request):
                rendered(request)
                changed = labels[1, 0].copy()
                changed[4, 4] = 0
                save(editor, changed, frame=1, channel=0)

            monkeypatch.setattr('cytotoxicvision.scene_export._render', render)
            with pytest.raises(Conflict, match='Selected masks changed'):
                store.export_scene(tmp_path / 'stale-scene', frame=1, base_revision=revision)
            assert store.state()['tracks']['A']['stale']
            assert not (tmp_path / 'stale-scene').exists()
            assert not list(tmp_path.glob('.stale-scene-*'))
        finally:
            dataset.close()


def test_scene_honours_cancel_during_final_file_checks(tmp_path, monkeypatch):
    from cytotoxicvision import scene_export

    store, _ = prepared(tmp_path)
    cancelled = threading.Event()
    checksum = scene_export.sha256

    def progress(event):
        if cancelled.is_set():
            raise InterruptedError('Cancelled before publishing the scene')

    def cancel_during_checksum(path):
        value = checksum(path)
        cancelled.set()
        return value

    monkeypatch.setattr(scene_export, '_render', rendered)
    monkeypatch.setattr(scene_export, 'sha256', cancel_during_checksum)
    with store, pytest.raises(InterruptedError, match='Cancelled before publishing'):
        store.export_scene(tmp_path / 'cancelled-scene', progress=progress)
    assert not (tmp_path / 'cancelled-scene').exists()
    assert not list(tmp_path.glob('.cancelled-scene-*'))


def test_scene_download_serves_the_bytes_that_were_verified(tmp_path, monkeypatch):
    import urllib.error
    import urllib.request

    from cytotoxicvision import studio
    from cytotoxicvision.common import atomic_json, sha256
    from cytotoxicvision.experiment import open_experiment
    from cytotoxicvision.studio import StudioSession

    raw = tmp_path / 'raw'
    raw.mkdir()
    workspace = tmp_path / 'workspace'
    output = workspace / 'exports' / 'view'
    output.mkdir(parents=True)
    image = output / 'scene.png'
    original = b'original-scene'
    image.write_bytes(original)
    atomic_json(output / 'scene_manifest.json', dict(kind='pyvista_scene', files={'scene.png': sha256(image)}))

    def replace_after_verification(path):
        value = sha256(path)
        if path == image:
            image.write_bytes(b'changed-after-checksum')
        return value

    monkeypatch.setattr(studio, 'sha256', replace_after_verification)
    with StudioSession(open_experiment(raw, workspace=workspace), 0) as session:
        try:
            with urllib.request.urlopen(session.url + '/scene-export/view/scene.png') as response:
                assert response.read() == original
        except urllib.error.HTTPError as error:
            assert error.code == 404
