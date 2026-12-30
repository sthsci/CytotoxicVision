"""Scene geometry and offline exports use synthetic data, not cell-shape estimates."""
from copy import deepcopy
import json
import os
import subprocess
import sys
from threading import Thread

import numpy as np
import pytest

from cytotoxicvision.common import sha256
from cytotoxicvision.scene import _mask_mesh, _prepare, main, render_scene
from cytotoxicvision.tracking import detections


def scene_fixture():
    masks = np.zeros((5, 2, 64, 88), np.uint32)
    for frame in range(5):
        shift = frame * 2
        masks[frame, 0, 12:30, 10 + shift:30 + shift] = 7
        masks[frame, 0, 17:25, 15 + shift:25 + shift] = 0
        masks[frame, 0, 34:43, 37 + shift:47 + shift] = 9
        masks[frame, 1, 16:32, 34 + shift:46 + shift] = 12
        masks[frame, 1, 42:52, 54:66] = 3
    masks[2, 0][masks[2, 0] == 7] = 0
    tracks = {}
    for channel, population in enumerate(("A", "B")):
        nodes = [dict(n, track=n["label"] + 100, population=population) for n in detections(masks[:, channel])]
        tracks[population] = dict(status="approved", stale=False, nodes=nodes)
    contacts = dict(stale=False, measurements=[
        dict(frame=4, cell_a="A:107", cell_b="B:112", contact_candidate=True, distance=3., distance_units="um"),
        dict(frame=4, cell_a="A:109", cell_b="B:112", contact_candidate=True),
        dict(frame=4, cell_a="A:109", cell_b="B:103", contact_candidate=False),
    ], episodes=[
        dict(id="confirmed", cell_a="A:107", cell_b="B:112", start_frame=0, end_frame=4, contact="confirmed", observed_frames=[0, 1, 3, 4], origin="automatic"),
        dict(id="proposal", cell_a="A:109", cell_b="B:112", start_frame=3, end_frame=4, contact="unreviewed", observed_frames=[3, 4]),
        dict(id="uncertain", cell_a="A:109", cell_b="B:103", start_frame=0, end_frame=4, contact="uncertain", observed_frames=[0]),
        dict(id="rejected", cell_a="A:107", cell_b="B:103", start_frame=0, end_frame=4, contact="rejected", observed_frames=[0, 1, 3, 4]),
    ])
    state = dict(schema_version=1, revision=12, populations=[dict(id="A", name="Helpers"), dict(id="B", name="Responders")],
                 tracks=tracks, contacts=contacts, source_frames=[2, 3, 6, 7, 8], z={"mode": "plane", "index": 0},
                 metadata=dict(name="Synthetic contact scene", timestamps_s=[0., 3., 11., 14., 20.], pixel_size_yx_um=[.75, 1.25]))
    return state, masks


def test_observed_trails_contacts_and_anisotropic_coordinates():
    state, masks = scene_fixture()
    before = deepcopy(state), masks.copy()
    data = _prepare(state, masks, 4, "oblique", 1000, 800, False)
    assert data["spacing"] == [.75, 1.25] and data["units"] == "um"
    assert data["current"]["A:107"]["label"] == 7
    assert [link["id"] for link in data["links"]] == ["confirmed", "proposal"]
    trails = [[n["frame"] for n in trail["nodes"]] for trail in data["trails"] if trail["cell_id"] == "A:107"]
    assert trails == [[0, 1], [3, 4]]
    for trail in data["trails"]:
        frames = [state["source_frames"][n["frame"]] for n in trail["nodes"]]
        assert all(b == a + 1 for a, b in zip(frames, frames[1:]))
    assert state == before[0] and np.array_equal(masks, before[1])


def test_confirmed_episode_does_not_invent_contact_during_gap():
    state, masks = scene_fixture()
    state["contacts"]["episodes"][0]["observed_frames"] = [0, 1]
    state["contacts"]["measurements"][0]["contact_candidate"] = False
    assert "confirmed" not in [x["id"] for x in _prepare(state, masks, 4, "top", 800, 600, False)["links"]]
    state["contacts"]["episodes"][0]["boundary_basis"] = "manual"
    assert "confirmed" in [x["id"] for x in _prepare(state, masks, 4, "top", 800, 600, False)["links"]]
    state["contacts"]["episodes"][0]["needs_review"] = True
    assert "confirmed" not in [x["id"] for x in _prepare(state, masks, 4, "top", 800, 600, False)["links"]]


def test_unknown_calibration_and_time_remain_unknown():
    state, masks = scene_fixture()
    state["metadata"].update(pixel_size_yx_um=None, timestamps_s=None)
    data = _prepare(state, masks, 0, "top", 256, 256, True)
    assert data["units"] == "pixels" and data["spacing"] == [1., 1.]
    assert data["times"] == [None] * 5 and not data["trails"]


@pytest.mark.parametrize("change", ["stale_tracks", "stale_contacts", "missing_node", "wrong_centroid", "negative_mask", "bad_frames"])
def test_stale_or_misaligned_inputs_fail_before_rendering(change, tmp_path):
    state, masks = scene_fixture()
    if change == "stale_tracks":
        state["tracks"]["A"]["stale"] = True
    elif change == "stale_contacts":
        state["contacts"]["stale"] = True
    elif change == "missing_node":
        state["tracks"]["A"]["nodes"].pop()
    elif change == "wrong_centroid":
        state["tracks"]["A"]["nodes"][-1]["x"] += 1
    elif change == "negative_mask":
        masks = masks.astype(np.int32)
        masks[4, 0, 0, 0] = -1
    else:
        state["source_frames"] = [0, 1]
    with pytest.raises(ValueError):
        render_scene(state, masks, tmp_path / "untouched", frame=4)
    assert not (tmp_path / "untouched").exists()


def test_rendering_requires_main_thread_and_empty_destination(tmp_path):
    state, masks = scene_fixture()
    errors = []
    def run():
        try:
            render_scene(state, masks, tmp_path / "thread")
        except RuntimeError as exc:
            errors.append(str(exc))
    worker = Thread(target=run)
    worker.start()
    worker.join()
    assert errors and "main thread" in errors[0]
    (tmp_path / "saved.txt").write_text("preserved")
    with pytest.raises(FileExistsError):
        render_scene(state, masks, tmp_path)
    assert (tmp_path / "saved.txt").read_text() == "preserved"


def test_request_rejects_pickle_and_unrecognised_options(tmp_path):
    data = tmp_path / "masks.npy"
    np.save(data, np.array([{"not": "a mask"}], dtype=object))
    request = tmp_path / "request.json"
    request.write_text(json.dumps(dict(state={}, masks=str(data), destination=str(tmp_path / "scene"))))
    with pytest.raises(ValueError):
        main([str(request)])
    request.write_text(json.dumps(dict(state={}, masks=str(data), destination=str(tmp_path / "scene"), command="unused")))
    with pytest.raises(ValueError, match="supported"):
        main([str(request)])
    assert not (tmp_path / "scene").exists()


def test_real_pixel_mesh_preserves_hole_area_and_anisotropy():
    pv = pytest.importorskip("pyvista")
    state, masks = scene_fixture()
    plane = masks[4, 0]
    mesh = _mask_mesh(pv, plane, 7, [.75, 1.25], .5)
    assert mesh.volume == pytest.approx(np.count_nonzero(plane == 7) * .75 * 1.25 * .5)
    points, _ = mesh.ray_trace([28 * 1.25, -20 * .75, -1], [28 * 1.25, -20 * .75, 2])
    assert len(points) == 0, "The pixel-mask hole must stay open"
    points, _ = mesh.ray_trace([19 * 1.25, -13 * .75, -1], [19 * 1.25, -13 * .75, 2])
    assert len(points) == 2
    assert list(mesh.bounds) == pytest.approx([17.5 * 1.25, 37.5 * 1.25, -29.5 * .75, -11.5 * .75, 0, .5])


@pytest.mark.parametrize("view,transparent,empty", [("top", True, False), ("oblique", False, False), ("top", False, True)])
def test_actual_child_process_exports_scene_bundle(tmp_path, view, transparent, empty):
    pytest.importorskip("pyvista")
    pytest.importorskip("trame_pyvista")
    from PIL import Image
    state, masks = scene_fixture()
    if empty:
        masks[4] = 0
        for tracked in state["tracks"].values():
            tracked["nodes"] = [n for n in tracked["nodes"] if n["frame"] != 4]
    input_file = tmp_path / "masks.npy"
    np.save(input_file, masks)
    before = sha256(input_file)
    destination = tmp_path / "scene"
    request = tmp_path / "request.json"
    request.write_text(json.dumps(dict(state=state, masks=str(input_file), destination=str(destination), frame=4,
                                      view=view, width=1000, height=800, transparent=transparent)))
    result = subprocess.run([sys.executable, "-m", "cytotoxicvision.scene", str(request)],
                            capture_output=True, text=True, timeout=90, env=dict(os.environ, MPLCONFIGDIR=str(tmp_path / "matplotlib")))
    assert result.returncode == 0, result.stdout + result.stderr
    metadata = json.loads((destination / "render_metadata.json").read_text())
    assert metadata["source_frame"] == 8 and metadata["time_s"] == 20
    assert metadata["coordinate_units"] == "um" and metadata["depth_is_measured"] is False
    assert len(metadata["cells"]) == (0 if empty else 4)
    assert len(metadata["contacts"]) == (0 if empty else 2)
    assert metadata["interactive"]["self_contained"]
    for record in metadata["files"]:
        assert sha256(destination / record["path"]) == record["sha256"]
    image = Image.open(destination / "scene.png")
    assert image.size == (1000, 800)
    values = np.asarray(image)
    assert values[:, :, :3].std() > 10
    if transparent:
        assert image.mode == "RGBA" and values[:, :, 3].min() == 0 and values[:, :, 3].max() == 255
    page = (destination / "scene.html").read_text()
    assert "OfflineLocalView.load" in page and "cv-scene-caption" in page and "display-only thickness" in page
    assert 'id="cv-scene-view"' in page
    assert page.index('http-equiv="Content-Security-Policy"') < page.index("<script")
    assert ("No detections in this frame" in page) if empty else ("A:107" in page and "B:112" in page)
    assert (destination / "scene.vtm").exists()
    import pyvista as pv
    geometry = pv.read(destination / "scene.vtm")
    if not empty:
        assert "A_107" in geometry.keys() and geometry["A_107"].volume > 0
    else:
        assert all(name.startswith("trail_") for name in geometry.keys())
    assert sha256(input_file) == before
