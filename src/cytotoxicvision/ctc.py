"""On-demand import of the Cell Tracking Challenge Fluo-N2DL-HeLa training set.

Images of H2B-GFP HeLa nuclei are provided by the MitoCheck Consortium.
Dataset: https://celltrackingchallenge.net/2d-datasets/
Conditions of use: https://celltrackingchallenge.net/datasets/

The images have their own terms of use. Do not redistribute the images or
annotations. Consult the organisers' conditions for permissions and citation.
"""
from http.client import HTTPException
from io import BytesIO
from math import prod
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import BadZipFile, ZipFile

import numpy as np
import tifffile

from .common import atomic_json, now, read_json, sha256


_DATASET = "Fluo-N2DL-HeLa"
_URL = f"https://data.celltrackingchallenge.net/training-datasets/{_DATASET}.zip"
_CREDIT = "MitoCheck Consortium, Cell Tracking Challenge"
_TERMS = "https://celltrackingchallenge.net/datasets/"
_MAX_ARCHIVE = 384 * 1024**2
_MAX_FRAME = 40 * 1024**2
_MAX_MOVIE = 1024**3
_SEQUENCES = ("01", "02")


def _download(path, progress):
    progress(dict(stage="download", completed=0, total=0))
    try:
        with urlopen(_URL, timeout=30) as response, path.open("xb") as output:
            total = int(response.headers.get("Content-Length", 0))
            if response.status != 200 or not 0 <= total <= _MAX_ARCHIVE:
                raise ValueError("Unexpected response or archive size from the Cell Tracking Challenge.")
            count = 0
            while block := response.read(1024**2):
                count += len(block)
                if count > (total or _MAX_ARCHIVE):
                    raise ValueError("The Cell Tracking Challenge download exceeds the expected size.")
                output.write(block)
                progress(dict(stage="download", completed=count, total=total))
            if not count or (total and count != total):
                raise ValueError("Incomplete Cell Tracking Challenge download. Please retry.")
            if not total:
                progress(dict(stage="download", completed=count, total=count))
    except InterruptedError:
        raise
    except (HTTPException, OSError) as exc:
        raise OSError(f"Cell Tracking Challenge download failed. Please retry. {exc}") from exc


def _index(archive):
    frames = {name: {} for name in _SEQUENCES}
    for member in archive.infolist():
        match = re.fullmatch(r"Fluo-N2DL-HeLa/(01|02)/t([0-9]{3,4})\.tif", member.filename)
        if match:
            sequence, number = match.groups()
            group = frames[sequence]
            if int(number) in group or not 0 < member.file_size <= _MAX_FRAME:
                raise ValueError(f"Duplicate or invalid CTC frame {member.filename}")
            group[int(number)] = member
    for name, group in frames.items():
        if not 1 <= len(group) <= 512 or sorted(group) != list(range(len(group))):
            raise ValueError(f"Expected consecutive CTC frames starting at t000 in {_DATASET}/{name}.")
    return frames


def _frame(archive, member):
    with tifffile.TiffFile(BytesIO(archive.read(member)), _multifile=False) as tif:
        page = tif.pages[0]
        if (len(tif.pages) != 1 or page.axes != "YX" or page.dtype != np.uint16
                or not 0 < prod(page.shape) <= 4096**2):
            raise ValueError(f"Expected one 16-bit grayscale image in {member.filename}")
        return page.asarray()


def _transcode(archive, output, progress):
    sequences = _index(archive)
    total = sum(map(len, sequences.values()))
    completed = 0
    movies = {}
    for name, frames in sequences.items():
        progress(dict(stage="transcode", completed=completed, total=total))
        first = _frame(archive, frames[0])
        if first.nbytes * len(frames) > _MAX_MOVIE:
            raise ValueError(f"CTC sequence {name} exceeds the movie size limit.")

        def planes():
            yield first
            for i in range(1, len(frames)):
                progress(dict(stage="transcode", completed=completed + i, total=total))
                plane = _frame(archive, frames[i])
                if plane.shape != first.shape:
                    raise ValueError(f"CTC frame dimensions changed in {frames[i].filename}")
                yield plane

        movie = output / f"{name}.ome.tif"
        metadata = {
            "axes": "TYX", "Name": f"{_DATASET} {name}",
            "Description": f"{_CREDIT}. Conditions of use: {_TERMS}",
            "Channel": {"Name": ["H2B-GFP"]},
            "TimeIncrement": 1800, "TimeIncrementUnit": "s",
            "PhysicalSizeX": 0.645, "PhysicalSizeXUnit": "µm",
            "PhysicalSizeY": 0.645, "PhysicalSizeYUnit": "µm",
        }
        tifffile.imwrite(movie, planes(), shape=(len(frames), *first.shape), dtype=np.uint16,
                         photometric="minisblack", ome=True, metadata=metadata)
        movies[movie.name] = dict(frames=len(frames), sha256=sha256(movie))
        completed += len(frames)
    progress(dict(stage="transcode", completed=completed, total=total))
    atomic_json(output / "provenance.json", dict(
        source=_URL, credit=_CREDIT, conditions=_TERMS, created_utc=now(), movies=movies,
        conversion="Raw frames stacked in time order without rescaling. Reference annotations omitted."))


def _complete(folder):
    if folder.is_symlink() or not folder.is_dir():
        return False
    names = {f"{name}.ome.tif" for name in _SEQUENCES}
    files = [p for p in folder.iterdir() if p.name != ".DS_Store"]
    if ({p.name for p in files} != names | {"provenance.json"}
            or any(p.is_symlink() or not p.is_file() for p in files)):
        return False
    try:
        info = read_json(folder / "provenance.json")
        return info["source"] == _URL and all(
            info["movies"][name]["sha256"] == sha256(folder / name) for name in names)
    except (KeyError, TypeError, ValueError):
        return False


def create_ctc_demo(path, *, archive=None, progress=lambda event: None) -> Path:
    """Import the two Fluo-N2DL-HeLa training movies into a dedicated directory.

    Supply an empty or new directory and optionally the path to the original
    training ZIP. Without an archive, this function downloads the ZIP from the
    Cell Tracking Challenge. A complete, unchanged import is reused offline.

    The callback receives stage, completed and total for the download (bytes,
    total zero until known) and transcode (frames). Raise InterruptedError to
    cancel. Each movie retains the source uint16 values, 0.645 µm pixels and
    30-minute sampling interval. A successful import returns the absolute
    experiment root containing the Fluo-N2DL-HeLa directory.
    """
    root = Path(path).expanduser().absolute()
    root.mkdir(parents=True, exist_ok=True)
    destination = root / _DATASET
    entries = [p for p in root.iterdir() if p.name != ".DS_Store"]
    if entries:
        if entries == [destination] and _complete(destination):
            return root
        raise FileExistsError("Choose an empty CTC tutorial folder. Existing files were left unchanged.")
    with TemporaryDirectory(dir=root, prefix=".ctc-") as scratch:
        source = Path(scratch) / "download.zip" if archive is None else Path(archive).expanduser()
        if archive is None:
            _download(source, progress)
        if not source.is_file() or not 0 < source.stat().st_size <= _MAX_ARCHIVE:
            raise ValueError("Choose a valid Fluo-N2DL-HeLa training ZIP within the size limit.")
        output = Path(scratch) / _DATASET
        output.mkdir()
        try:
            with ZipFile(source) as data:
                _transcode(data, output, progress)
        except BadZipFile as exc:
            raise ValueError("Damaged Cell Tracking Challenge ZIP. Please retry with a fresh copy.") from exc
        if destination.exists() or destination.is_symlink():
            raise FileExistsError("The CTC destination changed during import. Existing files were left unchanged.")
        output.rename(destination)
    return root
