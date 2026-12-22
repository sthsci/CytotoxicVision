import base64
from dataclasses import replace
from io import BytesIO
import json
import subprocess
from urllib.error import URLError

import numpy as np
import pytest
import tifffile

import cytotoxicvision as cv
from cytotoxicvision import nk
from cytotoxicvision.common import sha256
from cytotoxicvision.studio import _Studio


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(nk, "urlopen", lambda *a, **kw: pytest.fail("Unexpected network access"))


@pytest.fixture
def originals(tmp_path, monkeypatch):
    folder = tmp_path / "originals"
    folder.mkdir()
    movies = []
    for index, movie in enumerate(nk._MOVIES):
        frames = np.full((8 + index, 32, 48, 3), [25, 20, 30], np.uint8)
        for i, frame in enumerate(frames):
            frame[4:20, 2+i:17+i] = [40, 240, 60]
            frame[18:28, 28:40] = [40, 110, 35]
        path = folder / movie.filename
        subprocess.run([nk._ffmpeg(), "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                        "-s", "48x32", "-i", "pipe:0", "-c:v", "png", "-f", "mov", str(path)],
                       input=frames.tobytes(), check=True)
        movies.append(replace(movie, frames=len(frames), height=32, width=48,
                              size=path.stat().st_size, checksum=sha256(path)))
    monkeypatch.setattr(nk, "_MOVIES", movies)
    return folder


def response(data, length=None):
    stream = BytesIO(data)
    stream.status = 200
    stream.headers = {} if length is None else {"Content-Length": str(length)}
    return stream


def test_originals_and_credits(tmp_path, originals):
    root = tmp_path / "images"
    events = []
    assert cv.create_nk_demo(root, source_dir=originals, progress=events.append) == root
    assert events == [dict(stage="convert", completed=i, total=17) for i in range(18)]
    folder = root / "NK cell"
    info = json.loads((folder / "provenance.json").read_text())
    assert info["licence"] == "https://creativecommons.org/licenses/by/4.0/"
    assert "Somanchi" in info["credit"]
    exp = cv.open_experiment(root, workspace=tmp_path / "analysis", folder_levels=["dataset"])
    for record, movie in zip(exp.records, nk._MOVIES, strict=True):
        assert record["path"] == f"NK cell/{movie.target}.ome.tif"
        assert record["shape"] == [movie.frames, 2, 1, 32, 48]
        assert record["dtype"] == "uint8" and record["channels"] == ["Green excess", "Red"]
        assert record["pixel_size_um"] is None and record["timestamps_s"] is None
        assert movie.attribution in record["metadata"]["attribution"]
        assert sha256(originals / movie.filename) == movie.checksum
        for t in range(movie.frames):
            green, red = exp.read(record["id"], frame=t)
            assert green[0, 0] == 0 and red[0, 0] == 25
            assert green[5, 2+t] == 180 and green[5, 1+t] == 0 and green[20, 30] == 70
    (folder / ".DS_Store").touch()
    assert cv.create_nk_demo(root) == root
    folder = folder.rename(root / folder.name.replace(" ", "-"))
    assert cv.create_nk_demo(root) == root
    movie = folder / "CHP134.ome.tif"
    movie.write_bytes(b"modified")
    with pytest.raises(FileExistsError):
        cv.create_nk_demo(root, source_dir=originals)
    assert movie.read_bytes() == b"modified"


def test_studio_from_download_to_export(tmp_path, monkeypatch, originals):
    root = tmp_path / "images"
    root.mkdir()
    exp = cv.open_experiment(root, workspace=tmp_path / "analysis", folder_levels=["dataset"])
    with pytest.raises(ValueError, match="demo"):
        _Studio(exp)._task("nk", {})

    def request(req, timeout):
        movie, = [m for m in nk._MOVIES if m.url == req.full_url]
        assert timeout > 0 and req.full_url.startswith("https://journals.plos.org/")
        return response((originals / movie.filename).read_bytes(), movie.size)

    monkeypatch.setattr(nk, "urlopen", request)
    studio = _Studio(exp, nk_demo=True)
    studio._task("nk", {})
    first, second = studio.catalogue()["records"]
    assert first["groups"] == second["groups"] == {"dataset": "NK cell"}
    thumb = studio.request("thumbnail", dict(id=first["id"], frame=0))
    assert thumb["rgba"] and len(base64.b64decode(thumb["data"])) == 32 * 48 * 4
    layer = dict(name="Targets", method="threshold", channel="Green excess",
                 steps=cv.Pipeline().normalize().steps, params={"algorithm": "otsu"})
    params = dict(id=first["id"], frame=0, z=0, predict=True, layer=layer)
    assert studio._task("preview", params)["objects"]
    assert len(studio._task("thresholds", params)["results"]) == 6
    project, = cv.run_batch(exp, [first], [layer], frames=range(8))
    export = cv.export_masks(project)
    assert tifffile.imread(export["mask"]).shape == (8, 1, 32, 48)
    pairs = cv.export_training(project, tmp_path / "pairs", frames=[0])
    for path in (project / "project.json", pairs / "manifest.json"):
        assert nk._MOVIES[0].doi in path.read_text(encoding="utf-8")
    with open(export["manifest"], encoding="utf-8") as handle:
        assert nk._LICENCE in handle.read()


@pytest.mark.parametrize("stage", ["download", "convert"])
def test_cancel_and_retry(tmp_path, monkeypatch, originals, stage):
    files = {movie.url: (originals / movie.filename).read_bytes() for movie in nk._MOVIES}
    monkeypatch.setattr(nk, "urlopen", lambda req, timeout: response(files[req.full_url]))
    root = tmp_path / "images"

    def cancel(event):
        if event["stage"] == stage and event["completed"]:
            raise InterruptedError("Cancelled")

    with pytest.raises(InterruptedError, match="Cancelled"):
        cv.create_nk_demo(root, progress=cancel)
    assert not list(root.iterdir())
    events = []
    assert cv.create_nk_demo(root, progress=events.append) == root
    total = sum(map(len, files.values()))
    assert dict(stage="download", completed=total, total=total) in events
    assert events[-1] == dict(stage="convert", completed=17, total=17)


@pytest.mark.parametrize("data,length", [(b"", None), (b"bad", 1), (b"bad", None),
                                          (b"bad", 10000000), (b"x" * 806512, None),
                                          (b"x" * 806511, 806511)])
def test_reject_wrong_bytes(tmp_path, monkeypatch, data, length):
    monkeypatch.setattr(nk, "urlopen", lambda *a, **kw: response(data, length))
    monkeypatch.setattr(nk, "_convert", lambda *a: pytest.fail("Decoded an unverified source"))
    with pytest.raises(ValueError):
        cv.create_nk_demo(tmp_path)
    assert not list(tmp_path.iterdir())


def test_failures_preserve_input(tmp_path, monkeypatch, originals):
    def unavailable(*args, **kwargs):
        raise URLError("No connection")

    root = tmp_path / "images"
    monkeypatch.setattr(nk, "urlopen", unavailable)
    with pytest.raises(OSError, match="retry"):
        cv.create_nk_demo(root)
    movie = originals / nk._MOVIES[1].filename
    movie.write_bytes(b"0" * movie.stat().st_size)
    with pytest.raises(ValueError, match="Checksum"):
        cv.create_nk_demo(root, source_dir=originals)
    assert not list(root.iterdir())
    (root / "research.tif").write_bytes(b"raw")
    with pytest.raises(FileExistsError):
        cv.create_nk_demo(root)
    assert (root / "research.tif").read_bytes() == b"raw"
