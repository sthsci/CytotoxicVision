"""Scene export keeps review snapshots consistent and publishes complete bundles."""
import json
from pathlib import Path
import urllib.error
import urllib.request

import numpy as np
import pytest

from cytotoxicvision.common import Conflict, atomic_json, sha256
from cytotoxicvision.experiment import open_experiment
from cytotoxicvision.studio import StudioSession
from test_analysis_integration import prepared
from test_analysis import approve_plane


def rendered(request):
    request = json.loads(Path(request).read_text())
    destination = Path(request["destination"])
    destination.mkdir()
    (destination / "scene.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"fixture")
    (destination / "scene.html").write_text("<!doctype html><p>Local fixture</p>")
    atomic_json(destination / "render_metadata.json", {"units": "um", "fixture": True})
    return request


def test_scene_snapshot_and_manifest_preserve_sources(tmp_path, monkeypatch):
    store, labels = prepared(tmp_path)
    before = {name: sha256(store.project / name) for name in ("images.npy", "masks.npy", "project.json")}
    def inspect(request):
        value = rendered(request)
        assert np.array_equal(np.load(value["masks"], allow_pickle=False), labels)
        assert value["state"]["metadata"]["pixel_size_yx_um"] == [.7, .4]
        assert value["frame"] == 2
    monkeypatch.setattr("cytotoxicvision.scene_export._render", inspect)
    with store:
        result = store.export_scene(tmp_path / "view", frame=2, base_revision=4)
        assert result["revision"] == store.state()["revision"] == 4
        manifest = json.loads((tmp_path / "view/scene_manifest.json").read_text())
        assert manifest["source_frame"] == 12
        assert manifest["timestamps_s"][2] == 4
        assert manifest["pixel_size_yx_um"] == [.7, .4]
        assert manifest["z"] == "max"
        assert all(sha256(tmp_path / "view" / name) == value for name, value in manifest["files"].items())
        assert before == {name: sha256(store.project / name) for name in before}
        with pytest.raises(FileExistsError):
            store.export_scene(tmp_path / "view")


@pytest.mark.parametrize("options,match", [({"base_revision": 3}, "Reload"), ({"frame": -1}, "frame"),
    ({"width": 4097}, "256"), ({"height": True}, "256"), ({"view": "3d"}, "view"),
    ({"transparent": "yes"}, "boolean")])
def test_scene_request_validation(tmp_path, monkeypatch, options, match):
    store, _ = prepared(tmp_path)
    monkeypatch.setattr("cytotoxicvision.scene_export._render", lambda _: pytest.fail("Must validate before rendering"))
    with store, pytest.raises(ValueError, match=match):
        store.export_scene(tmp_path / "bad", **options)
    assert not (tmp_path / "bad").exists()


@pytest.mark.parametrize("change", ["analysis", "mask", "renderer", "cancel"])
def test_scene_failure_or_concurrent_change_never_publishes(tmp_path, monkeypatch, change):
    store, labels = prepared(tmp_path)
    def render(request):
        rendered(request)
        if change == "analysis":
            store.save_preset("new", {}, kind="assay_presets", base_revision=4, reviewer="Second reviewer")
        elif change == "mask":
            altered = labels[1, 0].copy()
            altered[4, 4] = 0
            approve_plane(store, 1, 0, altered)
        elif change == "renderer":
            raise RuntimeError("Renderer stopped")
    def progress(event):
        if change == "cancel" and event["completed"]:
            raise InterruptedError("Cancelled at the render boundary")
    monkeypatch.setattr("cytotoxicvision.scene_export._render", render)
    with store, pytest.raises((Conflict, RuntimeError, InterruptedError)):
        store.export_scene(tmp_path / "incomplete", progress=progress)
    assert not (tmp_path / "incomplete").exists()
    assert not list(tmp_path.glob(".incomplete-*"))


def test_scene_requires_current_approved_tracks(tmp_path, monkeypatch):
    store, _ = prepared(tmp_path)
    monkeypatch.setattr("cytotoxicvision.scene_export._render", lambda _: pytest.fail("Must require approval"))
    with store:
        store.edit_track(population="A", action="split", track=1, frame=2, base_revision=4, reviewer="R")
        with pytest.raises(ValueError, match="Approve current tracks"):
            store.export_scene(tmp_path / "unreviewed")


def test_scene_http_files_are_scoped_verified_and_sandboxed(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    workspace = tmp_path / "workspace"
    output = workspace / "exports/view"
    output.mkdir(parents=True)
    (output / "scene.html").write_text("<!doctype html><script>window.example=1</script>")
    (output / "scene.png").write_bytes(b"fixture")
    atomic_json(output / "scene_manifest.json", {"kind": "pyvista_scene", "files": {
        name: sha256(output / name) for name in ("scene.html", "scene.png")}})
    with StudioSession(open_experiment(raw, workspace=workspace), 0) as session:
        with urllib.request.urlopen(session.url + "/scene-export/view/scene.html") as response:
            csp = response.headers["Content-Security-Policy"]
            assert "sandbox allow-scripts allow-downloads;" in csp
            assert "allow-same-origin" not in csp
            assert "connect-src 'none'" in csp
            assert response.headers["Content-Type"].startswith("text/html")
        for suffix in ("../project.json", "%2e%2e/scene.html", "view%2f../scene.html", "view/images.npy"):
            with pytest.raises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(session.url + "/scene-export/" + suffix)
            assert error.value.code == 404
        (output / "scene.png").write_bytes(b"changed")
        with pytest.raises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(session.url + "/scene-export/view/scene.png")
        assert error.value.code == 404
