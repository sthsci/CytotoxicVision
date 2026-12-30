"""Import explicit 2D/time-series data without changing the source files."""
from __future__ import annotations

from pathlib import Path
import shutil
import tempfile
import uuid
import numpy as np
import tifffile

from .common import Conflict, atomic_json, digest, now, read_json, sha256

PALETTE = ["#2d69ff", "#19ee53", "#ff374c", "#e4b72f", "#cd64ff", "#00c9ce"]


def _layout(array, axes, label):
    if axes is None:
        if array.ndim != 2:
            raise ValueError(f"Specify {label} axes, for example 'TYX' or 'TCYX'; dimensions are not guessed")
        axes = "YX"
    axes = axes.upper()
    if len(axes) != array.ndim or len(set(axes)) != len(axes) or set(axes) - set("TCYX") or not {'Y', 'X'} <= set(axes):
        raise ValueError(f"{label} axes must contain Y and X, with optional T and C; Z stacks and positions must be selected first")
    if any(n <= 0 for n in array.shape):
        raise ValueError(f"{label} contains an empty dimension")
    for axis in "TCYX":
        if axis not in axes:
            array = np.expand_dims(array, -1)
            axes += axis
    return array.transpose(tuple(axes.index(axis) for axis in "TCYX"))


def _read(value, axes, label, stage):
    source = {"kind": "array"}
    if isinstance(value, (str, Path)):
        path = Path(value).expanduser().resolve()
        if path.suffix.lower() not in (".tif", ".tiff"):
            raise ValueError("File import accepts TIFF/OME-TIFF. Read other formats into a NumPy array and provide axes.")
        source = {"kind": "file", "name": path.name, "sha256": sha256(path)}
        with tifffile.TiffFile(path) as image:
            if len(image.series) != 1:
                raise ValueError("Select one TIFF series before import")
            series = image.series[0]
            inferred = series.axes
            if axes is None and set(inferred) <= set("TCYX"):
                axes = inferred
            # Decompress into a temporary memory map rather than a second full RAM copy.
            array = series.asarray(out=str(stage / (label + ".import")))
    else:
        array = np.asarray(value)
    array = _layout(array, axes, label)
    if array.dtype.kind not in "buif" or array.dtype.itemsize > 8:
        raise ValueError(f"{label} must contain real numeric pixels")
    return array, source


def _names(value, count, prefix):
    names = list(value) if value is not None else [f"{prefix} {c + 1}" for c in range(count)]
    if len(names) != count or any(not isinstance(n, str) or not n.strip() or len(n) > 120 for n in names) or len(set(names)) != count:
        raise ValueError(f"Provide {count} distinct, non-empty {prefix.lower()} names")
    return names


def _domain(array):
    if array.dtype.kind in "uib":
        if array.dtype.kind == 'b':
            return [0, 1]
        info = np.iinfo(array.dtype)
        # Larger integers must still be exactly representable by the display transport.
        if array.dtype.itemsize <= 4:
            return [int(info.min), int(info.max)]
    lo, hi = float('inf'), float('-inf')
    for frame in array:
        finite = frame[np.isfinite(frame)]
        if finite.size:
            lo, hi = min(lo, float(finite.min())), max(hi, float(finite.max()))
    if not np.isfinite([lo, hi]).all():
        raise ValueError("Images must contain finite intensity values")
    if lo == hi:
        lo, hi = lo - max(1, abs(lo) * .01), hi + max(1, abs(hi) * .01)
    return [lo, hi]


def create_project(path, images, masks=None, *, axes=None, mask_axes=None,
                   channel_names=None, mask_names=None, image_channels=None,
                   processed=None, processed_axes=None, timestamps_s=None,
                   pixel_size_um=None, pixel_size_yx_um=None, provenance=None):
    """Copy images and optional instance masks into a new, self-contained project.

    Axes use T (time), C (channel/layer), Y and X. Higher-dimensional arrays
    need explicit axes. Masks use integer labels: zero is background. Omitting
    masks creates empty masks; ``mask_names`` determines their layer count.
    ``image_channels`` maps each mask layer to its underlying image channel.
    Existing destinations are refused. No input file is modified.
    """
    path = Path(path).expanduser().absolute()
    if path.exists():
        raise FileExistsError(f"Project already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{path.name}-", dir=path.parent))
    arrays = []
    try:
        raw, source = _read(images, axes, 'images', stage)
        arrays.append(raw)
        t, c, y, x = raw.shape
        if y * x > 4096 * 4096:
            raise ValueError("The browser editor supports planes up to 16,777,216 pixels; select a smaller region before import")
        names = _names(channel_names, c, 'Channel')
        if masks is None:
            m = len(mask_names) if mask_names is not None else 1
            labels = None
            mask_source = {"kind": "empty", "label": "Created from scratch"}
        else:
            labels, mask_source = _read(masks, mask_axes, 'masks', stage)
            arrays.append(labels)
            if labels.dtype.kind not in 'bui':
                raise ValueError("Masks must use integer instance labels, with zero for background")
            if labels.shape[0] != t or labels.shape[2:] != (y, x):
                raise ValueError("Image and mask time/spatial dimensions must match exactly")
            if labels.min() < 0 or labels.max() > np.iinfo(np.uint32).max:
                raise ValueError("Mask labels must fit unsigned 32-bit integers")
            m = labels.shape[1]
        if not m:
            raise ValueError("At least one mask layer is required")
        mask_names = _names(mask_names, m, 'Masks')
        if image_channels is None:
            if m != c and m != 1:
                raise ValueError("Provide image_channels to map each mask layer to an image channel")
            mapping = list(range(m)) if m == c else [0]
        else:
            mapping = list(image_channels)
        if len(mapping) != m or any(type(i) is not int or not 0 <= i < c for i in mapping):
            raise ValueError("image_channels must contain one valid image-channel index per mask layer")
        times = [None] * t if timestamps_s is None else list(timestamps_s)
        known_times = [v for v in times if v is not None]
        if (len(times) != t or any(type(v) not in (int, float) or not np.isfinite(v) for v in known_times)
                or any(b < a for a, b in zip(known_times, known_times[1:]))):
            raise ValueError("Provide one finite, non-decreasing timestamp in seconds or None per frame")
        if pixel_size_um is not None and (type(pixel_size_um) not in (int, float) or not np.isfinite(pixel_size_um) or pixel_size_um <= 0):
            raise ValueError("pixel_size_um must be a positive number, or None when unknown")
        if pixel_size_yx_um is not None:
            if (not isinstance(pixel_size_yx_um, (list, tuple)) or len(pixel_size_yx_um) != 2 or
                    any(type(v) not in (int, float) or not np.isfinite(v) or v <= 0 for v in pixel_size_yx_um)):
                raise ValueError("pixel_size_yx_um must contain positive Y and X spacing")
            if pixel_size_um is not None and any(v != pixel_size_um for v in pixel_size_yx_um):
                raise ValueError("Scalar pixel size conflicts with Y/X calibration")
        if provenance is not None and not isinstance(provenance, dict):
            raise ValueError("provenance must be a JSON object")
        metadata = {"schema_version": 1, "project_id": str(uuid.uuid4()), "name": path.name,
                    "created_utc": now(), "axes": "TCYX", "shape": list(raw.shape),
                    "mask_shape": [t, m, y, x], "channel_names": names, "mask_names": mask_names,
                    "image_channels": mapping, "timestamps_s": times, "pixel_size_um": pixel_size_um,
                    "sources": {"images": source, "masks": mask_source}, "provenance": provenance or {}, "files": {}, "domains": {}}
        if pixel_size_yx_um is not None:
            metadata["pixel_size_yx_um"] = list(pixel_size_yx_um)
        def save(name, array, shape, dtype):
            target = stage / (name + '.npy')
            output = np.lib.format.open_memmap(target, mode='w+', dtype=dtype, shape=shape)
            for frame in range(shape[0]):
                output[frame] = 0 if array is None else array[frame]
            output.flush()
            del output
            metadata['files'][name] = {"name": target.name, "sha256": sha256(target)}
        save('images', raw, raw.shape, raw.dtype)
        save('masks', labels, (t, m, y, x), '<u4')
        metadata['domains']['raw'] = _domain(raw)
        if processed is not None:
            normal, normal_source = _read(processed, processed_axes or axes, 'processed', stage)
            arrays.append(normal)
            if normal.shape != raw.shape:
                raise ValueError("Processed images must match the original image grid and channels")
            save('processed', normal, normal.shape, normal.dtype)
            metadata['domains']['normalized'] = _domain(normal)
            metadata['sources']['processed'] = normal_source
        else:
            metadata['domains']['normalized'] = metadata['domains']['raw']
        atomic_json(stage / 'project.json', metadata)
        # Release import mappings before removing their temporary files on Windows.
        for array in arrays:
            base = array
            while getattr(base, 'base', None) is not None and not hasattr(base, '_mmap'):
                base = base.base
            if getattr(base, '_mmap', None) is not None and Path(base.filename).parent == stage:
                base._mmap.close()
        arrays.clear()
        for temporary in stage.glob('*.import'):
            temporary.unlink()
        if path.exists():
            raise FileExistsError(f"Project already exists: {path}")
        stage.rename(path)
    except BaseException:
        for array in arrays:
            base = array
            while getattr(base, 'base', None) is not None and not hasattr(base, '_mmap'):
                base = base.base
            if getattr(base, '_mmap', None) is not None and Path(base.filename).parent == stage:
                base._mmap.close()
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return path


class Dataset:
    """Validated, read-only view of one imported image sequence."""
    def __init__(self, run, require_frames=True):
        self.run = Path(run).expanduser().resolve()
        self.metadata = read_json(self.run / 'project.json')
        meta = self.metadata
        if meta.get('schema_version') != 1 or meta.get('axes') != 'TCYX':
            raise ValueError("Unsupported project format")
        self.identity = digest(meta)
        self.arrays, self.signatures = {}, {}
        for key, record in meta['files'].items():
            if key not in ('images', 'masks', 'processed') or record['name'] != key + '.npy':
                raise ValueError("Unexpected project data file")
            file = self.run / record['name']
            if file.is_symlink() or sha256(file) != record['sha256']:
                raise Conflict("Imported project data changed; recover the original copy or create a new project")
            self.arrays[key] = np.load(file, mmap_mode='r', allow_pickle=False)
            self.signatures[key] = self._stat(file)
        if not {'images', 'masks'} <= self.arrays.keys():
            raise ValueError("Project images or masks are missing")
        if list(self.arrays['images'].shape) != meta['shape'] or list(self.arrays['masks'].shape) != meta['mask_shape']:
            raise ValueError("Project dimensions do not match its manifest")
        self.channels = meta['mask_names']
        self.mask_count = len(self.channels)
        self.display_layers = [{"name": name, "image_channel": c, "mask_channel": m, "color": PALETTE[m % len(PALETTE)]}
                               for m, (name, c) in enumerate(zip(self.channels, meta['image_channels']))]
        self.display_layers += [{"name": name, "image_channel": c, "mask_channel": None, "color": "#ffffff"}
                                for c, name in enumerate(meta['channel_names']) if c not in meta['image_channels']]
        t, c, y, x = meta['shape']
        self.videos = [{"video_id": "image", "sizes": {"Y": y, "X": x}, "stored_frame_count": t,
                        "frames": list(range(t)), "elapsed_s": meta['timestamps_s'], "pixel_size_um": meta['pixel_size_um']}]
        self.by_id = {"image": self.videos[0]}
        self.frames = {"image": list(range(t))}
        self.provenance = {"label": meta['sources']['masks'].get('label', 'Imported masks'),
                           "kind": meta['sources']['masks']['kind'], "run": meta['name'],
                           "plan_id": self.identity, "model": meta['provenance'].get('model', 'Source not specified'),
                           "baseline": 'Immutable starting masks', "channels": self.channels,
                           "sources": meta['sources'], "details": meta['provenance']}

    def close(self):
        for array in self.arrays.values():
            array._mmap.close()

    @staticmethod
    def _stat(path):
        value = path.stat()
        return value.st_size, value.st_mtime_ns, value.st_ino

    def check(self, video, frame, channel=None):
        if video not in self.frames or type(frame) is not int or frame not in self.frames[video]:
            raise ValueError("Unknown image or frame")
        if channel is not None and (type(channel) is not int or not 0 <= channel < self.mask_count):
            raise ValueError("Unknown mask layer")
        for key, signature in self.signatures.items():
            if self._stat(self.run / (key + '.npy')) != signature:
                raise Conflict("Imported source changed while the editor was open; close and reopen the project")

    def frame_signature(self, video, frame):
        self.check(video, frame)
        return [self.identity, frame]

    def predictions(self, video, frame):
        self.check(video, frame)
        return self.arrays['masks'][frame]

    def images(self, video, frame, native=True):
        self.check(video, frame)
        indices = [layer['image_channel'] for layer in self.display_layers]
        return (self.arrays['images'][frame, indices], self.arrays.get('processed', self.arrays['images'])[frame, indices], True)

    def catalog(self):
        meta = self.metadata
        return {"run_name": meta['name'], "dataset_id": self.identity, "channels": self.channels,
                "display_layers": self.display_layers, "prediction_source": self.provenance,
                "videos": [{"id": 'image', "frames": self.frames['image'], "total_frames": meta['shape'][0],
                            "elapsed_s": meta['timestamps_s'], "pixel_size_um": meta['pixel_size_um']}], "sampled_pilot": False}
