"""Two CC BY 4.0 NK cell movies from Somanchi et al., PLOS ONE (2015)."""
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen

import numpy as np
import tifffile

from .common import atomic_json, now, read_json, sha256


_DATASET = "NK cell"
_CREDIT = "© 2015 Somanchi SS, McCulley KJ, Somanchi A, Chan LL, Lee DA. PLOS ONE 10, e0141074."
_LICENCE = "https://creativecommons.org/licenses/by/4.0/"
_CONVERSION = ("Rendered MP4 converted to 8-bit OME-TIFF in video order. "
               "Green excess = max(G - max(R, B), 0). Red = R. No spatial or temporal calibration.")


@dataclass(frozen=True)
class _Movie:
    target: str
    supplement: str
    frames: int
    height: int
    width: int
    size: int
    checksum: str

    @property
    def doi(self):
        return f"10.1371/journal.pone.0141074.{self.supplement}"

    @property
    def url(self):
        return f"https://journals.plos.org/plosone/article/file?type=supplementary&id={self.doi}"

    @property
    def filename(self):
        return f"pone.0141074.{self.supplement}.mp4"

    @property
    def attribution(self):
        return f"{_CREDIT} https://doi.org/{self.doi} CC BY 4.0 {_LICENCE} {_CONVERSION}"


_MOVIES = (
    _Movie("CHP134", "s001", 30, 422, 578, 806511,
           "adc15a5813b18f7877f3a3f208eeae2c3375f66950c3ebaf275d63946e7e0cae"),
    _Movie("K562", "s002", 31, 362, 484, 716416,
           "1aef2e3ac49b81003f3d75d356bc49a80cd1aa1569b5e6d2dd6d2e7717c53122"),
)


def _download(movie, path, progress, completed, total):
    request = Request(movie.url, headers={"User-Agent": "CytotoxicVision (+https://github.com/sthsci/CytotoxicVision)"})
    try:
        with urlopen(request, timeout=30) as response, path.open("xb") as output:
            if response.status != 200 or int(response.headers.get("Content-Length", movie.size)) != movie.size:
                raise ValueError(f"Unexpected response for {movie.filename}.")
            while block := response.read(128 * 1024):
                if output.tell() + len(block) > movie.size:
                    raise ValueError(f"Unexpected size for {movie.filename}.")
                output.write(block)
                progress(dict(stage="download", completed=completed + output.tell(), total=total))
    except InterruptedError:
        raise
    except (HTTPException, OSError) as exc:
        raise OSError(f"PLOS download failed for {movie.filename}. Please retry or import offline.") from exc


def _ffmpeg():
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
    except ImportError:
        executable = shutil.which("ffmpeg")
        if not executable:
            raise RuntimeError("Install cytotoxicvision[processing] to decode the tutorial movies.") from None
        return executable
    return get_ffmpeg_exe()


def _convert(movie, source, output, progress, completed, total):
    command = [_ffmpeg(), "-nostdin", "-v", "error", "-i", str(source), "-an",
               "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
    try:
        raw = subprocess.run(command, check=True, capture_output=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f"FFmpeg could not decode {movie.filename}.") from exc
    rgb = np.frombuffer(raw, dtype=np.uint8).reshape(movie.frames, movie.height, movie.width, 3)

    def planes():
        for i, frame in enumerate(rgb):
            red, green, blue = np.moveaxis(frame, -1, 0)
            background = np.maximum(red, blue)
            yield np.maximum(green, background) - background
            yield red
            progress(dict(stage="convert", completed=completed + i + 1, total=total))

    metadata = {"axes": "TCYX", "Name": f"NK cells and {movie.target} targets",
                "Description": "CytotoxicVision tutorial. " + movie.attribution,
                "Channel": {"Name": ["Green excess", "Red"]}}
    tifffile.imwrite(output, planes(), shape=(movie.frames, 2, movie.height, movie.width),
                     dtype=np.uint8, photometric="minisblack", ome=True, metadata=metadata)


def _complete(folder):
    if folder.is_symlink() or not folder.is_dir():
        return False
    names = {f"{movie.target}.ome.tif" for movie in _MOVIES}
    files = [p for p in folder.iterdir() if p.name != ".DS_Store"]
    if ({p.name for p in files} != names | {"provenance.json"}
            or any(p.is_symlink() or not p.is_file() for p in files)):
        return False
    try:
        info = read_json(folder / "provenance.json")
        if info["licence"] != _LICENCE or info["credit"] != _CREDIT or info["conversion"] != _CONVERSION:
            return False
        for movie in _MOVIES:
            name = f"{movie.target}.ome.tif"
            item = info["movies"][name]
            if (item["source"] != movie.url or item["source_sha256"] != movie.checksum
                    or item["sha256"] != sha256(folder / name)):
                return False
        return True
    except (KeyError, TypeError, ValueError):
        return False


def check_demo_folder(root):
    entries = [p for p in root.iterdir() if p.name != ".DS_Store"]
    if not entries:
        return False
    # Preserve paths in existing reviews from the 2.1.1 release.
    if len(entries) == 1 and entries[0].name.replace("-", " ") == _DATASET and _complete(entries[0]):
        return True
    raise FileExistsError("Choose an empty NK cell tutorial folder. Existing files were left unchanged.")


def create_nk_demo(path, *, source_dir=None, progress=lambda event: None) -> Path:
    """Prepare the two NK cell movies in a new or empty folder.

    Download the original PLOS supplements or pass a directory containing
    both original MP4s, pone.0141074.s001.mp4 and pone.0141074.s002.mp4.
    Only the published files with matching SHA-256 checksums are accepted.
    The processing extra provides FFmpeg. A verified import is reused offline.

    Each OME-TIFF has Green excess and Red channels derived from the rendered
    video. Keep the CC BY 4.0 credit in provenance.json with any copies.
    The callback receives stage, completed and total for download (bytes)
    and convert (frames). Raise InterruptedError to cancel the import.
    Returns the absolute experiment root containing the NK cell directory.
    """
    root = Path(path).expanduser().absolute()
    root.mkdir(parents=True, exist_ok=True)
    if check_demo_folder(root):
        return root
    with TemporaryDirectory(dir=root, prefix=".nk-") as scratch:
        scratch = Path(scratch)
        destination = root / _DATASET
        output = scratch / _DATASET
        output.mkdir()
        size = sum(m.size for m in _MOVIES)
        count = 0
        for movie in _MOVIES:
            source = scratch / movie.filename
            if source_dir is None:
                _download(movie, source, progress, count, size)
            else:
                original = Path(source_dir).expanduser() / movie.filename
                if not original.is_file() or original.stat().st_size != movie.size:
                    raise ValueError(f"Provide the original PLOS file {movie.filename}.")
                shutil.copyfile(original, source)
            if source.stat().st_size != movie.size or sha256(source) != movie.checksum:
                raise ValueError(f"Checksum mismatch for {movie.filename}. Use the original PLOS download.")
            count += movie.size

        total = sum(m.frames for m in _MOVIES)
        completed = 0
        movies = {}
        progress(dict(stage="convert", completed=0, total=total))
        for movie in _MOVIES:
            path = output / f"{movie.target}.ome.tif"
            _convert(movie, scratch / movie.filename, path, progress, completed, total)
            movies[path.name] = dict(frames=movie.frames, source=movie.url, doi=movie.doi,
                                     source_sha256=movie.checksum, sha256=sha256(path))
            completed += movie.frames
        atomic_json(output / "provenance.json", dict(
            credit=_CREDIT, licence=_LICENCE, conversion=_CONVERSION, created_utc=now(), movies=movies))
        if destination.exists() or destination.is_symlink():
            raise FileExistsError("The tutorial destination changed during import. Existing files were left unchanged.")
        output.rename(destination)
    return root
