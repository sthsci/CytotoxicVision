from io import BytesIO
import json
from urllib.error import URLError
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
import pytest
import tifffile

from cytotoxicvision import ctc
from cytotoxicvision.experiment import open_experiment


def _plane(seq, t):
    data = np.arange(120, dtype=np.uint16).reshape((10, 12)) + 5000 * seq + t
    data[0, :2] = [0, 65535]
    return data


def _training_zip(tmp_path, *, change=None):
    frames = {f"{seq:02}/t{t:03}.tif": _plane(seq, t)
              for seq in (1, 2) for t in reversed(range(seq + 1))}
    if change:
        change(frames)
    path = tmp_path / "training.zip"
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for name, plane in frames.items():
            data = BytesIO()
            tifffile.imwrite(data, plane, photometric="minisblack")
            archive.writestr("Fluo-N2DL-HeLa/" + name, data.getvalue())
        archive.writestr("Fluo-N2DL-HeLa/01_GT/SEG/man_seg000.tif", b"annotation")
        archive.writestr("../unexpected.txt", b"do not extract")
    return path


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(ctc, "urlopen", lambda *a, **kw: pytest.fail("Unexpected network access"))


def test_local_ctc_roundtrip(tmp_path):
    source = _training_zip(tmp_path)
    original = source.read_bytes()
    root = tmp_path / "images"
    root.mkdir()
    (root / ".DS_Store").touch()
    events = []
    assert ctc.create_ctc_demo(root, archive=source, progress=events.append) == root
    assert source.read_bytes() == original
    assert events == [dict(stage="transcode", completed=i, total=5) for i in range(6)]
    folder = root / "Fluo-N2DL-HeLa"
    assert {p.name for p in folder.iterdir()} == {"01.ome.tif", "02.ome.tif", "provenance.json"}
    assert not list(tmp_path.rglob("unexpected.txt"))
    info = json.loads((folder / "provenance.json").read_text())
    assert info["source"].endswith("/training-datasets/Fluo-N2DL-HeLa.zip")
    assert "MitoCheck" in info["credit"] and "celltrackingchallenge.net" in info["conditions"]
    experiment = open_experiment(root, workspace=tmp_path / "analysis", folder_levels=["dataset"])
    assert len(experiment.records) == 2
    for seq, record in enumerate(experiment.records, 1):
        assert record["path"] == f"Fluo-N2DL-HeLa/{seq:02}.ome.tif"
        assert record["shape"] == [seq + 1, 1, 1, 10, 12]
        assert record["dtype"] == "uint16" and record["channels"] == ["H2B-GFP"]
        assert record["pixel_size_um"] == 0.645
        assert record["timestamps_s"] == [t * 1800 for t in range(seq + 1)]
        for t in range(seq + 1):
            np.testing.assert_array_equal(experiment.read(record["id"], frame=t)[0], _plane(seq, t))
    (folder / ".DS_Store").touch()
    assert ctc.create_ctc_demo(root) == root
    movie = folder / "01.ome.tif"
    movie.write_bytes(b"modified")
    with pytest.raises(FileExistsError):
        ctc.create_ctc_demo(root, archive=source)
    assert movie.read_bytes() == b"modified"


def _response(data, size=None):
    result = BytesIO(data)
    result.headers = {} if size is None else {"Content-Length": str(size)}
    result.status = 200
    return result


def test_studio_import_and_preview(tmp_path, monkeypatch):
    from cytotoxicvision.studio import _Studio

    root = tmp_path / "demo"
    root.mkdir()
    experiment = open_experiment(root, workspace=tmp_path / "analysis", folder_levels=["dataset"])
    with pytest.raises(ValueError, match="demo"):
        _Studio(experiment)._task("ctc", {})
    data = _training_zip(tmp_path).read_bytes()
    monkeypatch.setattr(ctc, "urlopen", lambda *a, **kw: _response(data, len(data)))
    studio = _Studio(experiment, ctc_demo=True)
    studio._task("ctc", {})
    movies = studio.catalogue()["records"]
    assert len(movies) == 2 and movies[0]["groups"] == {"dataset": "Fluo-N2DL-HeLa"}
    pytest.importorskip("skimage")
    layer = dict(method="threshold", steps=[{"name": "normalize"}],
                 params={"algorithm": "manual", "min_size": 1, "value": 0.8})
    params = dict(id=movies[0]["id"], frame=0, z=0, predict=True, layer=layer)
    preview = studio._task("preview", params)
    assert preview["processed"]["high"] == 1
    assert max(obj["intensity_max"] for obj in preview["objects"]) == 65535
    json.dumps(preview, allow_nan=False)
    report = studio._task("thresholds", params)
    assert len(report["results"]) == 6 and report["results"][0]["algorithm"] == "otsu"
    json.dumps(report, allow_nan=False)


@pytest.mark.parametrize("stage", ["download", "transcode"])
def test_cancel_and_retry(tmp_path, monkeypatch, stage):
    data = _training_zip(tmp_path).read_bytes()
    root = tmp_path / "images"

    def request(url, timeout):
        assert url == "https://data.celltrackingchallenge.net/training-datasets/Fluo-N2DL-HeLa.zip"
        assert timeout > 0
        return _response(data)

    def cancel(event):
        if event["stage"] == stage and event["completed"]:
            raise InterruptedError("Cancelled")

    monkeypatch.setattr(ctc, "urlopen", request)
    with pytest.raises(InterruptedError, match="Cancelled"):
        ctc.create_ctc_demo(root, progress=cancel)
    assert not list(root.iterdir())
    events = []
    assert ctc.create_ctc_demo(root, progress=events.append) == root
    assert dict(stage="download", completed=len(data), total=len(data)) in events
    assert events[-1] == dict(stage="transcode", completed=5, total=5)
    assert [p.name for p in root.iterdir()] == ["Fluo-N2DL-HeLa"]


@pytest.mark.parametrize("size", [1, 4, 1000, None])
def test_download_length_and_damage(tmp_path, monkeypatch, size):
    monkeypatch.setattr(ctc, "_MAX_ARCHIVE", 100)
    monkeypatch.setattr(ctc, "urlopen", lambda *a, **kw: _response(b"bad", size))
    with pytest.raises(ValueError):
        ctc.create_ctc_demo(tmp_path)
    assert not list(tmp_path.iterdir())


def test_download_failure(tmp_path, monkeypatch):
    def unavailable(*args, **kwargs):
        raise URLError("No connection")

    monkeypatch.setattr(ctc, "urlopen", unavailable)
    with pytest.raises(OSError, match="retry"):
        ctc.create_ctc_demo(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("change", [
    lambda f: f.pop("01/t000.tif"),
    lambda f: f.pop("02/t001.tif"),
    lambda f: f.update({"01/t0000.tif": _plane(1, 0)}),
    lambda f: f.update({"02/t001.tif": np.ones((3, 4), np.uint16)}),
    lambda f: f.update({"02/t000.tif": _plane(1, 0).astype(np.uint8)}),
    lambda f: f.update({"02/t000.tif": np.stack([_plane(1, 0)] * 2)}),
])
def test_invalid_sequence(tmp_path, change):
    source = _training_zip(tmp_path, change=change)
    root = tmp_path / "images"
    with pytest.raises(ValueError):
        ctc.create_ctc_demo(root, archive=source)
    assert not list(root.iterdir())


@pytest.mark.parametrize("limit", ["_MAX_ARCHIVE", "_MAX_FRAME", "_MAX_MOVIE"])
def test_import_size_limits(tmp_path, monkeypatch, limit):
    source = _training_zip(tmp_path)
    monkeypatch.setattr(ctc, limit, 1)
    root = tmp_path / "images"
    with pytest.raises(ValueError):
        ctc.create_ctc_demo(root, archive=source)
    assert not list(root.iterdir())


def test_refuse_existing_files(tmp_path):
    (tmp_path / "research.tif").write_bytes(b"raw")
    with pytest.raises(FileExistsError):
        ctc.create_ctc_demo(tmp_path)
    assert (tmp_path / "research.tif").read_bytes() == b"raw"
