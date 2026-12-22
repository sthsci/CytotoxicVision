from contextlib import closing

import numpy as np
import pytest
import tifffile

from cytotoxicvision.common import read_json
from cytotoxicvision.experiment import open_experiment
from cytotoxicvision.project import Dataset
from cytotoxicvision.workflow import preview, run_batch


@pytest.fixture
def experiment(tmp_path):
    root = tmp_path / "images"
    data = np.zeros((4, 2, 3, 24, 28), np.uint16)
    y, x = np.indices(data.shape[-2:])
    for t in range(4):
        for z in range(3):
            data[t, 0, z] = ((y - 12)**2 + (x - 12)**2 < 16) * (100 * (t + 1) + z)
            data[t, 1, z] = 2 * y + x + t + z
    for donor in ("D1", "D2"):
        folder = root / donor / "control"
        folder.mkdir(parents=True)
        tifffile.imwrite(folder / "fov.ome.tif", data, photometric="minisblack",
                         metadata={"axes": "TCZYX", "TimeIncrement": 30,
                                   "PhysicalSizeX": 0.2, "PhysicalSizeY": 0.2,
                                   "Channel": {"Name": ["Green", "Red"]}})
    return open_experiment(root, workspace=tmp_path / "analysis"), data


@pytest.mark.parametrize("z", [1, "max", "mean"])
def test_manual_multilayer_projects_preserve_inputs(experiment, z):
    exp, data = experiment
    row, = exp.select(donor="D1")
    layers = [
        {"name": "Cells", "channel": "Green", "scope": "series", "method": "manual",
         "steps": [{"name": "normalize", "params": {"low": 0, "high": 100}}]},
        {"name": "Red channel", "channel": 1, "method": "manual"},
        {"name": "Nuclei", "channel": 0, "method": "manual", "steps": [{"name": "minmax"}]},
    ]
    frames = [0, 3]
    if z == "max":
        expected = data[frames].max(axis=2)
    elif z == "mean":
        expected = data[frames].mean(axis=2)
    else:
        expected = data[frames, :, z]
    result, = run_batch(exp, [row], layers, frames=frames, z=z)
    with closing(Dataset(result)) as project:
        meta, arrays = project.metadata, project.arrays
        assert meta["mask_names"] == ["Cells", "Red channel", "Nuclei"]
        assert meta["timestamps_s"] == [0, 90]
        assert meta["pixel_size_um"] == 0.2
        provenance = meta["provenance"]
        assert provenance["groups"]["donor"] == "D1"
        assert provenance["source_frames"] == frames
        assert provenance["source_sha256"] == exp.checksum(row["id"])
        assert provenance["processed"] == [True, False, True]
        assert provenance["z"] == z
        assert provenance["fitted_steps"][0][0]["name"] == "fixed_range"
        assert layers[0]["steps"][0]["name"] == "normalize"
        assert arrays["masks"].shape == (2, 3, 24, 28)
        assert not arrays["masks"].any()
        first, reference, second = meta["image_channels"]
        np.testing.assert_array_equal(arrays["images"][:, first], expected[:, 0])
        np.testing.assert_array_equal(arrays["images"][:, second], expected[:, 0])
        np.testing.assert_array_equal(arrays["processed"][:, reference], expected[:, 1])
        np.testing.assert_allclose(arrays["processed"][:, first], expected[:, 0] / expected[:, 0].max())
        assert arrays["processed"][0, second].max() == 1
        for index, t in enumerate(frames):
            raw, processed, labels = preview(exp, row, layers[0], frame=t, frames=frames, z=z)
            np.testing.assert_array_equal(raw, arrays["images"][index, first])
            np.testing.assert_array_equal(processed, arrays["processed"][index, first])
            np.testing.assert_array_equal(labels, arrays["masks"][index, 0])
    stats = read_json(result / "quality.json")
    assert [(s["frame"], s["layer"], s["count"]) for s in stats] == [
        (t, layer["name"], 0) for t in frames for layer in layers
    ]


def test_watershed_preview_and_batch_agree(experiment):
    pytest.importorskip("skimage")
    exp, _ = experiment
    row = exp.records[0]
    layer = {"method": "watershed", "channel": 0,
             "params": {"min_size": 10, "min_distance": 3}}
    _, _, expected = preview(exp, row, layer, frame=2)
    assert expected.max() == 1
    run, = run_batch(exp, [row], [layer], frames=[2])
    with closing(Dataset(run)) as project:
        assert "processed" not in project.arrays
        np.testing.assert_array_equal(project.arrays["masks"][0, 0], expected)
    stat, = read_json(run / "quality.json")
    assert stat["count"] == 1
    assert stat["mean_area"] == np.count_nonzero(expected)


@pytest.mark.parametrize("algorithm", ["manual", "otsu", "local_gaussian", "sauvola"])
def test_threshold_preview_matches_saved_labels_and_recipe(experiment, algorithm):
    pytest.importorskip("skimage")
    exp, data = experiment
    row = exp.records[0]
    layer = dict(method="threshold", steps=[{"name": "minmax"}],
                 params=dict(algorithm=algorithm, value=0.5, block_size=9, min_size=5))
    run, = run_batch(exp, [row], [layer], frames=[0, 3])
    with closing(Dataset(run)) as project:
        assert project.metadata["provenance"]["layers"] == [layer]
        for i, t in enumerate([0, 3]):
            raw, processed, labels = preview(exp, row, layer, frame=t)
            np.testing.assert_equal(raw, data[t, 0, 0])
            np.testing.assert_equal(project.arrays["processed"][i, 0], processed)
            np.testing.assert_equal(project.arrays["masks"][i, 0], labels)
            assert labels.max() == 1


def test_skip_prediction_without_model(experiment):
    exp, data = experiment
    layer = {"method": "cellpose", "params": {"model": "missing-checkpoint"},
             "steps": [{"name": "minmax"}]}
    a, b, labels = preview(exp, exp.records[0], layer, predict=False)
    np.testing.assert_equal(a, data[0, 0, 0])
    assert b.max() == 1 and not labels.any()


def test_cancel_preserves_finished_fields_and_new_runs_are_distinct(experiment):
    exp, _ = experiment
    versions = [exp.checksum(r["id"]) for r in exp.records]

    def cancel(event):
        if event["stage"].startswith("Field 2/") and event["completed"] == 1:
            raise InterruptedError

    layers = [{"method": "manual"}]
    with pytest.raises(InterruptedError):
        run_batch(exp, exp.records, layers, progress=cancel)
    completed, = (exp.workspace / "segmentations").iterdir()
    assert (completed / "quality.json").is_file()
    first = read_json(completed / "project.json")
    assert first["provenance"]["source_id"] == exp.records[0]["id"]
    second, = run_batch(exp, exp.records[:1], layers)
    assert completed != second
    assert read_json(completed / "project.json") == first
    assert [exp.checksum(r["id"]) for r in exp.records] == versions


@pytest.mark.parametrize("kwargs", [
    {"frames": []}, {"frames": [1, 0]}, {"frames": [0, 0]}, {"frames": [4]},
    {"frames": [-1]}, {"z": -1}, {"z": 3}, {"z": "median"},
])
def test_refuse_invalid_dimensions(experiment, kwargs):
    exp, _ = experiment
    with pytest.raises(ValueError):
        run_batch(exp, exp.records, [{"method": "manual"}], **kwargs)
    assert not list(exp.workspace.rglob("project.json"))


def test_refuse_invalid_layers_or_records(experiment):
    exp, _ = experiment
    row = exp.records[0]
    manual = {"name": "cells", "method": "manual"}
    for layers in ([], [manual, manual], [dict(manual, channel=2)],
                   [dict(manual, channel="not found")], [dict(manual, channel_name="Red")],
                   [dict(manual, scope="field")], [dict(manual, scope="series")]):
        with pytest.raises(ValueError):
            run_batch(exp, [row], layers)
    for records in ([], [row, row], [dict(row, error="unreadable image")]):
        with pytest.raises(ValueError):
            run_batch(exp, records, [manual])
    assert not list(exp.workspace.rglob("project.json"))



def test_import_tiff_labels_with_unmodified_ids(experiment):
    exp, data = experiment
    labels = np.zeros((4, 24, 28), np.uint32)
    labels[:, 3:8, 2:7] = 77003
    tifffile.imwrite(exp.root / "labels.ome.tif", labels, photometric="minisblack", metadata={"axes":"TYX"})
    exp.rescan()
    source, = exp.select(path="labels.ome.tif")
    row, = exp.select(donor="D1")
    spec = dict(method="import", params={"source": source["id"]})
    raw, _, mask = preview(exp, row, spec, z="max")
    np.testing.assert_array_equal(raw, data[0, 0].max(axis=0))
    np.testing.assert_array_equal(mask, labels[0])
    path, = run_batch(exp, [row], [spec], z="max", frames=[1, 3])
    with closing(Dataset(path)) as project:
        np.testing.assert_array_equal(project.arrays["masks"][:, 0], labels[[1, 3]])
        assert project.metadata["provenance"]["imported_masks"][0]["sha256"] == exp.checksum(source["id"])
    with pytest.raises(ValueError, match="one acquisition"):
        run_batch(exp, exp.records, [spec])
    with pytest.raises(ValueError, match="separate"):
        preview(exp, source, spec)
    with pytest.raises(ValueError, match="mask channel"):
        preview(exp, row, dict(spec, params={"source":source["id"], "channel":1}))
    with pytest.raises(ValueError, match="mask TIFF"):
        preview(exp, row, {"method":"import"})
    tifffile.imwrite(exp.root / "labels.ome.tif", labels[:2], photometric="minisblack", metadata={"axes":"TYX"})
    exp.rescan()
    with pytest.raises(ValueError, match="must match"):
        preview(exp, row, spec)
