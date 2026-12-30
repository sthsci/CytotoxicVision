"""Segmentation of single-channel image planes and instance quality control."""
from functools import lru_cache
from importlib import import_module
from importlib.metadata import PackageNotFoundError, distribution, version
import json
from pathlib import Path
import re
from time import perf_counter

import numpy as np

from .preprocessing import _plane, _remove_small, normalize as normalize_image


THRESHOLD_ALGORITHMS = (
    "manual", "otsu", "mean", "yen", "li", "isodata", "triangle", "minimum", "multiotsu",
    "local_gaussian", "local_mean", "local_median", "niblack", "sauvola", "hysteresis",
)

SEGMENTERS = {
    "watershed": {"min_distance": 5, "min_size": 15, "threshold": "otsu", "invert": False},
    "threshold": {"algorithm": "otsu", "invert": False, "min_size": 15, "max_hole_size": 0,
                  "clear_border": False, "connectivity": 1, "value": 0.5, "low": 0.25, "high": 0.5,
                  "classes": 3, "foreground_classes": 1, "block_size": 35, "offset": 0.0,
                  "k": 0.2, "r": 0.0},
    "cellpose": {"model": "cpsam", "device": "auto", "diameter": 0.0, "flow_threshold": 0.4,
                 "cellprob_threshold": 0.0, "min_size": 15, "normalize": True,
                 "max_size_fraction": 0.4, "batch_size": 8, "niter": 0, "tile_overlap": 0.1,
                 "resample": True, "augment": False},
    "stardist": {"model": "2D_versatile_fluo", "prob_thresh": 0.5, "nms_thresh": 0.4, "normalize": True,
                 "scale": 1.0, "tiles_y": 1, "tiles_x": 1, "sparse": True},
}

_STARDIST_MODELS = ["2D_versatile_fluo", "2D_paper_dsb2018"]
_CELLPOSE_MODELS = ["cpsam", "cpsam_v2", "cpdino", "cpdino-vitb"]


def _version(package):
    try:
        return version(package)
    except PackageNotFoundError:
        return None


def backend_info():
    """Report installed packages without initialising an accelerator or downloading weights.

    Availability means the required distributions are installed. Device support
    and the compatibility of individual weights are checked at model load time.
    """
    skimage, cellpose, stardist = map(_version, ("scikit-image", "cellpose", "stardist"))
    models = ["cpsam"]
    release = re.match(r"^4\.(\d+)", cellpose or "")
    if release and int(release.group(1)) >= 2:
        models.append("cpsam_v2")
        if _version("dinov3"):
            models.extend(["cpdino", "cpdino-vitb"])
    model_status = {}
    for model in _CELLPOSE_MODELS:
        missing = []
        if not release or (model != "cpsam" and int(release.group(1)) < 2):
            missing.append("Cellpose 4" if model == "cpsam" else "Cellpose 4.2 or newer")
        if not _version("torch"):
            missing.append("PyTorch")
        if model.startswith("cpdino") and not _version("dinov3"):
            missing.append("DINOv3 inference package")
        model_status[model] = {"available": not missing, "missing": missing,
                               "weights_checked": False, "device_checked": False}
    tensorflow = _version("tensorflow") or _version("tensorflow-cpu") or _version("tensorflow-macos")
    return {
        "watershed": {"available": bool(skimage), "version": skimage, "models": [], "extra": "processing"},
        "threshold": {"available": bool(skimage), "version": skimage, "models": [],
                      "extra": "processing", "algorithms": list(THRESHOLD_ALGORITHMS)},
        "cellpose": {"available": bool(cellpose and cellpose.startswith("4.") and _version("torch")),
                     "version": cellpose, "models": models, "extra": "cellpose", "model_status": model_status},
        "stardist": {"available": bool(stardist and tensorflow), "version": stardist,
                     "models": _STARDIST_MODELS.copy(), "extra": "stardist"},
    }


def load_cellpose(model="cpsam", device="auto"):
    """Load fresh Cellpose 4 weights for training or independent evaluation.

    Supply a built-in model name or a trusted local checkpoint. The original
    cpsam weights remain the default. Select cpsam_v2 on Cellpose 4.2 or newer.
    Device choices are auto, cpu, cuda and mps. Auto prefers CUDA, then Apple
    MPS, then CPU.
    A missing checkpoint raises an error instead of silently substituting weights.
    """
    try:
        import torch
        from cellpose import models
    except ImportError as exc:
        raise ImportError("Install cytotoxicvision[cellpose] for Cellpose-SAM") from exc
    if not (_version("cellpose") or "").startswith("4."):
        raise ImportError("Cellpose-SAM requires Cellpose 4. Install cytotoxicvision[cellpose]")
    model = str(model)
    builtin = model in models.MODEL_NAMES
    if not builtin:
        path = Path(model).expanduser()
        if not path.is_file():
            raise ValueError(f"Choose an existing checkpoint or a supported model: {models.MODEL_NAMES}")
        model = str(path.resolve())
    if model.startswith("cpdino"):
        try:
            import_module("dinov3.hub.backbones")
        except ImportError as exc:
            raise ImportError("Cellpose-DINO requires DINOv3. Install the versioned DINO worker described in the installation guide") from exc
    devices = {"cuda": torch.cuda.is_available(), "mps": torch.backends.mps.is_available(), "cpu": True}
    if device == "auto":
        device = next(name for name, ready in devices.items() if ready)
    if not devices.get(device):
        raise ValueError(f"Cellpose device {device!r} is unavailable")
    try:
        predictor = models.CellposeModel(pretrained_model=model, device=torch.device(device),
                                        gpu=device != "cpu", use_bfloat16=device == "cuda" and torch.cuda.is_bf16_supported())
    except NameError as exc:
        if "dino" in str(exc).lower():
            raise ImportError("This checkpoint requires DINOv3; install the versioned DINO worker") from exc
        raise
    actual = Path(getattr(predictor, "pretrained_model", "")).expanduser()
    if not actual.is_file() or (actual.name != model if builtin else actual.resolve() != Path(model)):
        raise RuntimeError("Cellpose loaded a different or unreported checkpoint; no substitute model is accepted")
    if str(getattr(predictor, "device", "")).split(":")[0] != device:
        raise RuntimeError("Cellpose selected a different device; choose a supported device explicitly")
    return predictor


def clear_model_cache():
    """Drop references to the last two inference models before a memory-intensive job."""
    _predictor.cache_clear()


def _remember_weights(predictor, method):
    from .common import sha256
    if method == "cellpose":
        files = [Path(predictor.pretrained_model)] if hasattr(predictor, "pretrained_model") else []
    else:
        directory = Path(predictor.logdir) if hasattr(predictor, "logdir") else None
        files = [] if directory is None else sorted(directory.glob("*.h5")) + [directory / "config.json"]
    predictor._cv_weight_snapshot = [(p, p.stat().st_mtime_ns,
                                      {"name": p.name, "bytes": p.stat().st_size, "sha256": sha256(p)})
                                     for p in files if p.is_file()]
    return predictor


@lru_cache(maxsize=2)
def _predictor(method, model, device, timestamp):
    if method == "cellpose":
        return _remember_weights(load_cellpose(model, device), method)
    try:
        from stardist.models import StarDist2D
    except ImportError as exc:
        raise ImportError("Install cytotoxicvision[stardist] for StarDist and TensorFlow") from exc
    if model in _STARDIST_MODELS:
        predictor = StarDist2D.from_pretrained(model)
        if predictor is None:
            raise ValueError(f'Could not load {model}. Check the StarDist weights and Keras cache.')
        return _remember_weights(predictor, method)
    directory = Path(model)
    if not (directory / "config.json").is_file() or not any(directory.glob("*.h5")):
        raise ValueError("Choose a StarDist model directory containing config.json and trained .h5 weights")
    return _remember_weights(StarDist2D(None, name=directory.name, basedir=str(directory.parent)), method)


def _watershed(x, min_distance, min_size, threshold, invert):
    try:
        from scipy import ndimage as ndi
        from skimage import feature, filters, segmentation
    except ImportError as exc:
        raise ImportError("Install cytotoxicvision[processing] for watershed segmentation") from exc

    if invert:
        x = -x
    if threshold == "otsu":
        level = filters.threshold_otsu(x)
    else:
        level = -float(threshold) if invert else float(threshold)
    foreground = x > level
    if min_size > 1:
        foreground = _remove_small(foreground, "remove_small_objects", min_size - 1)
    if not foreground.any():
        return np.zeros(x.shape, dtype=np.uint32)
    distance = ndi.distance_transform_edt(foreground)
    components, count = ndi.label(foreground)
    peaks = feature.peak_local_max(distance, labels=components, min_distance=min_distance, exclude_border=False)
    markers = np.zeros(x.shape, dtype=np.int32)
    markers[tuple(peaks.T)] = np.arange(1, len(peaks) + 1)
    # A flat distance plateau can have no local maximum within a tiny component.
    missing = np.setdiff1d(np.arange(1, count + 1), components[markers > 0])
    if missing.size:
        fallback = ndi.maximum_position(distance, components, missing)
        markers[tuple(np.asarray(fallback).T)] = np.arange(len(peaks) + 1, len(peaks) + len(missing) + 1)
    labels = segmentation.watershed(-distance, markers, mask=foreground)
    if min_size > 1:
        labels[np.bincount(labels.ravel())[labels] < min_size] = 0
    return labels


def _foreground(x, algorithm, invert, connectivity, value, low, high, classes, foreground_classes,
                block_size, offset, k, r):
    from skimage import filters

    if algorithm == "manual":
        return x < value if invert else x > value
    if algorithm == "hysteresis":
        if low > high:
            raise ValueError("Hysteresis requires low <= high")
        if invert:
            x, low, high = -x, -high, -low
        if connectivity == 1:
            return filters.apply_hysteresis_threshold(x, low, high)
        from scipy.ndimage import binary_propagation
        return binary_propagation(x > high, mask=x > low, structure=np.ones((3, 3), bool))

    if algorithm == "multiotsu" and not 1 <= foreground_classes < classes <= 5:
        raise ValueError("Multi-Otsu requires 1 <= foreground_classes < classes <= 5")
    if algorithm.startswith("local_") or algorithm in ("niblack", "sauvola"):
        if block_size < 3 or block_size % 2 == 0:
            raise ValueError("Choose an odd block_size of at least 3 pixels")
    if algorithm == "sauvola" and r < 0:
        raise ValueError("Sauvola r must be positive or zero for automatic scaling")

    lower, upper = float(x.min()), float(x.max())
    if lower == upper:
        return np.zeros(x.shape, dtype=bool)
    if invert:
        x = lower + upper - x
    if algorithm == "multiotsu":
        # Compare bin IDs to avoid splitting a class at a floating-point bin centre.
        bins = np.clip((x - lower) * (256 / (upper - lower)), 0, 255).astype(np.uint8)
        return bins > filters.threshold_multiotsu(bins, classes=classes)[-foreground_classes]
    if algorithm.startswith("local_"):
        level = filters.threshold_local(x, block_size, method=algorithm.removeprefix("local_"), offset=offset)
    elif algorithm == "niblack":
        level = filters.threshold_niblack(x, window_size=block_size, k=k)
    elif algorithm == "sauvola":
        level = filters.threshold_sauvola(x, window_size=block_size, k=k, r=r or (upper - lower) / 2)
    else:
        function = {"otsu": filters.threshold_otsu, "mean": filters.threshold_mean,
                    "yen": filters.threshold_yen, "li": filters.threshold_li,
                    "isodata": filters.threshold_isodata, "triangle": filters.threshold_triangle,
                    "minimum": filters.threshold_minimum}[algorithm]
        try:
            level = function(x)
        except (RuntimeError, IndexError) as exc:
            raise ValueError(f"{algorithm} could not separate this histogram. Try Otsu or manual.") from exc
    if not np.isfinite(level).all():
        raise ValueError(f"{algorithm} returned a non-finite threshold. Check the image and parameters.")
    return x > level


def _threshold(x, min_size, max_hole_size, clear_border, connectivity, **options):
    if connectivity not in (1, 2):
        raise ValueError("Choose connectivity 1 (four neighbours) or 2 (eight neighbours)")
    try:
        from skimage import measure, segmentation
    except ImportError as exc:
        raise ImportError("Install cytotoxicvision[processing] for threshold segmentation") from exc
    mask = _foreground(x, connectivity=connectivity, **options)
    if max_hole_size:
        holes = measure.label(~mask, connectivity=connectivity)
        segmentation.clear_border(holes, out=holes)
        fill = np.bincount(holes.ravel()) <= max_hole_size
        fill[0] = False
        mask |= fill[holes]
    labels = measure.label(mask, connectivity=connectivity)
    if clear_border:
        segmentation.clear_border(labels, out=labels)
    keep = np.bincount(labels.ravel()) >= min_size
    keep[0] = False
    ids = np.cumsum(keep, dtype=np.uint32)
    ids[~keep] = 0
    return ids[labels]


def _labels(array):
    labels = np.asarray(array)
    if (labels.ndim != 2 or not labels.size or labels.dtype.kind not in "ui"
            or labels.min() < 0 or labels.max() > np.iinfo(np.uint32).max):
        raise ValueError("Expected a non-empty YX plane of nonnegative integer instance IDs up to 2³²−1")
    return labels.astype(np.uint32, copy=False)


def segment(image, method="cellpose", model=None, device="auto", **params):
    """Segment one YX image and return a uint32 plane with background zero.

    Parameters
    ----------
    image : array-like
        A finite 2D image. Choose one time point, channel and z plane first.
    method : {'cellpose', 'stardist', 'watershed', 'threshold'}
        Cellpose 4, a single-channel StarDist2D model, marker-based watershed
        or connected components of a thresholded image.
    model : str or pathlib.Path, optional
        Built-in weights or a trusted local Cellpose checkpoint or StarDist
        directory. First use of built-in weights can require a download.
    device : {'auto', 'cpu', 'cuda', 'mps'}
        Explicit device selection is available for Cellpose. TensorFlow
        determines placement for StarDist. Watershed runs on the CPU.
    **params
        See SEGMENTERS for defaults. Cellpose diameter zero keeps the native
        image scale. Disable normalize if inputs already have the correct
        intensity scale. StarDist normalises the 1st to 99.8th percentiles.
        Watershed accepts 'otsu' or a numeric threshold in input units.
        Set invert=True for dark objects. Distances are pixels and min_size
        is the minimum number of foreground pixels per retained object.

        For threshold segmentation, choose algorithm from THRESHOLD_ALGORITHMS.
        Manual value and hysteresis low/high are in the units of the supplied
        image. Automatic methods return no objects on a constant plane. Multi-Otsu
        keeps foreground_classes of the brightest classes (darkest if inverted).
        Local methods use an odd block_size, and Sauvola r=0 uses half the image
        range. Connectivity 1 joins edge neighbours, 2 also joins corners.
        Fill enclosed holes up to max_hole_size pixels before excluding objects
        touching the edge (clear_border) or smaller than min_size.
    """
    if method not in SEGMENTERS:
        raise ValueError(f"Choose a segmentation method from {list(SEGMENTERS)}")
    if method != "cellpose" and device != "auto":
        raise ValueError("Explicit device selection is supported for Cellpose only")
    defaults = SEGMENTERS[method]
    if params.keys() - defaults.keys():
        raise ValueError(f"Unsupported {method} parameters: {sorted(params.keys() - defaults.keys())}")
    options = defaults | params
    for key, default in defaults.items():
        value = options[key]
        if key in ("device", "model") or (key == "threshold" and value == "otsu"):
            continue
        if key == "algorithm":
            if not isinstance(value, str) or value not in THRESHOLD_ALGORITHMS:
                raise ValueError(f"Choose a threshold algorithm from {THRESHOLD_ALGORITHMS}")
            continue
        if isinstance(default, bool):
            if not isinstance(value, bool):
                raise ValueError(f"{key} must be true or false")
            continue
        if key == "threshold":
            value = float(value)
        if type(value) not in (int, float) or not np.isfinite(value):
            raise ValueError(f"{key} must be a finite number")
        if isinstance(default, int):
            minimum = 0 if key in ("max_hole_size", "niter") else 1
            if not isinstance(value, int) or value < minimum:
                raise ValueError(f"{key} must be an integer of at least {minimum}")
        if key in ("nms_thresh", "prob_thresh") and not 0 <= value <= 1:
            raise ValueError(f"{key} must be between zero and one")
        if key == "max_size_fraction" and not 0 < value <= 1:
            raise ValueError("Maximum area fraction must be in (0, 1]")
        if key == "tile_overlap" and not 0.05 <= value <= 0.5:
            raise ValueError("Tile overlap must be between 0.05 and 0.5")
        if key == "scale" and value <= 0:
            raise ValueError("Prediction scale must be positive")
        if key in ("diameter", "flow_threshold") and value < 0:
            raise ValueError(f"{key} cannot be negative")
    x = _plane(image)
    if method in ("watershed", "threshold"):
        if model is not None:
            raise ValueError(f"{method.capitalize()} has no model weights")
        if method == "threshold":
            return _threshold(x, **options)
        return _labels(_watershed(x, **options))
    if method == "stardist":
        tiles = (options.pop("tiles_y"), options.pop("tiles_x"))
        scale = options.pop("scale")
        if any(n > size for n, size in zip(tiles, x.shape)) or any(
                scale * size < 1 or scale * size > 16384 for size in x.shape):
            raise ValueError("Check StarDist tiling and scaled image dimensions (1 to 16384 pixels per axis)")
        if tiles != (1, 1):
            options["n_tiles"] = tiles
        if scale != 1:
            options["scale"] = scale
        if options.pop("sparse") is False:
            options["sparse"] = False
    default_model = options.pop("model")
    model = str(default_model if model is None else model)
    options.pop("device", None)
    path = Path(model).expanduser()
    stamp = None
    if path.exists():
        model = str(path.resolve())
    predictor = _predictor(method, model, device, stamp)
    if any(not p.is_file() or p.stat().st_mtime_ns != mtime or p.stat().st_size != record["bytes"]
           for p, mtime, record in predictor._cv_weight_snapshot):
        clear_model_cache()
        predictor = _predictor(method, model, device, stamp)
    if method == "cellpose":
        options["diameter"] = options["diameter"] or None
        options["niter"] = options["niter"] or None
        result = predictor.eval(x.copy(), **options)[0]
    else:
        if options.pop("normalize"):
            x = normalize_image(x)
        result = predictor.predict_instances(x, **options)[0]
    labels = _labels(result)
    if labels.shape != x.shape:
        raise ValueError(f"Predicted mask shape {labels.shape} differs from image shape {x.shape}")
    return labels


def objects(labels, intensity_image=None):
    """Return per-instance area (px²), equivalent diameter (px), circularity and border status.

    Eccentricity and circularity are dimensionless. Circularity uses the
    Crofton perimeter estimate. IDs can be sparse and are local to a frame.

    Supply the matching raw YX image to include zero-based centroid coordinates,
    major and minor axis lengths, solidity, extent, perimeter, Euler number and
    intensity mean, minimum, maximum and population standard deviation. Lengths
    are in pixels. Intensity statistics retain the supplied image's units.
    """
    try:
        from skimage.measure import regionprops
    except ImportError as exc:
        raise ImportError("Install cytotoxicvision[processing] for shape measurements") from exc
    labels = _labels(labels)
    if intensity_image is not None:
        intensity_image = np.asarray(intensity_image)
        if (intensity_image.shape != labels.shape or intensity_image.dtype.kind not in "buif"
                or not np.isfinite(intensity_image).all()):
            raise ValueError("Supply a finite numeric intensity image matching the YX label plane")
        intensity_image = intensity_image.astype(np.float64, copy=False)
    ids, dense = np.unique(labels, return_inverse=True)
    offset = int(ids[0] != 0)
    regions = regionprops(dense.reshape(labels.shape) + offset, intensity_image=intensity_image)
    rows = []
    for region in regions:
        y, x, bottom, right = region.bbox
        row = {
            "id": int(ids[region.label - offset]),
            "area": int(region.area),
            "diameter": float(region.equivalent_diameter_area),
            "circularity": float(4 * np.pi * region.area / region.perimeter_crofton ** 2),
            "eccentricity": float(region.eccentricity),
            "border": bool(y == 0 or x == 0 or bottom == labels.shape[0] or right == labels.shape[1]),
        }
        if intensity_image is not None:
            cy, cx = region.centroid
            row.update(centroid_x=float(cx), centroid_y=float(cy), euler_number=int(region.euler_number))
            for key in ("axis_major_length", "axis_minor_length", "solidity", "extent", "perimeter",
                        "intensity_mean", "intensity_min", "intensity_max", "intensity_std"):
                row[key] = float(getattr(region, key))
            if not np.isfinite(list(row.values())).all():
                raise ValueError("Non-finite object measurements. Check the raw intensity range.")
        rows.append(row)
    return rows


def quality(labels):
    """Summarise a label plane. Coverage is the fraction occupied by instances."""
    labels = _labels(labels)
    ids, areas = np.unique(labels, return_counts=True)
    areas = areas[ids != 0]
    border = np.unique(np.concatenate((labels[0], labels[-1], labels[:, 0], labels[:, -1])))
    return {
        "count": len(areas),
        "coverage": float(areas.sum() / labels.size),
        "mean_area": float(areas.mean()) if areas.size else 0.0,
        "mean_diameter": float(2 * np.sqrt(areas / np.pi).mean()) if areas.size else 0.0,
        "border_count": int(np.count_nonzero(border)),
    }


def model_provenance(method, *, model=None, device="auto"):
    """Describe the cached predictor without repeating inference.

    Call after ``segment`` with the same method, model and device. If there is
    no cached predictor, this loads it and may download its requested weights.
    """
    if method not in SEGMENTERS:
        raise ValueError("Choose a built-in segmentation method")
    selected = model if model is not None else SEGMENTERS[method].get("model")
    checkpoints, actual_device, versions = [], "cpu", {}
    if method in {"cellpose", "stardist"}:
        selected = str(selected)
        path = Path(selected).expanduser()
        stamp = None
        if path.exists():
            selected = str(path.resolve())
        predictor = _predictor(method, selected, device, stamp)
        if method == "cellpose":
            actual_device = str(predictor.device)
            versions = {p: _version(p) for p in ("cellpose", "torch", "dinov3") if _version(p)}
        else:
            actual_device = "TensorFlow automatic placement"
            versions = {p: _version(p) for p in ("stardist", "tensorflow", "tensorflow-cpu", "tensorflow-macos") if _version(p)}
        if not predictor._cv_weight_snapshot:
            raise RuntimeError("The loaded model did not report readable checkpoint files")
        checkpoints = [dict(record) for _, _, record in predictor._cv_weight_snapshot]
    else:
        versions = {"scikit-image": _version("scikit-image")}
    revisions = {}
    for package in versions:
        try:
            source = json.loads(distribution(package).read_text("direct_url.json") or "{}")
            revision = source.get("vcs_info", {}).get("commit_id")
            if revision:
                revisions[package] = revision
        except (PackageNotFoundError, json.JSONDecodeError):
            pass
    return dict(method=method, model=Path(selected).name if selected is not None else None,
                requested_device=device, device=actual_device, versions=versions,
                package_revisions=revisions, checkpoint_files=checkpoints)


def check_model(method, *, model=None, device="auto", **params):
    """Run the exact model/device combination on a synthetic YX image.

    This checks software execution and records checkpoint hashes. It does not
    measure segmentation accuracy or establish suitability for an assay.
    No verification of another model or device is implied by a successful run.
    """
    from .common import digest
    if method not in SEGMENTERS:
        raise ValueError("Choose a built-in segmentation method")
    configured = SEGMENTERS[method] | params
    selected = model if model is not None else configured.get("model")
    y, x = np.mgrid[:128, :128]
    image = sum(np.exp(-((y - cy)**2 + (x - cx)**2) / (2 * radius**2))
                for cy, cx, radius in [(40, 40, 6.5), (82, 76, 8), (35, 95, 5)]).astype(np.float32)
    started = perf_counter()
    labels = segment(image, method=method, model=selected, device=device, **params)
    elapsed = perf_counter() - started
    result = model_provenance(method, model=selected, device=device)
    parameters = {k: v for k, v in configured.items() if k not in {"model", "device"}}
    result["parameters"] = parameters
    result.update(signature=digest(result), runtime_s=elapsed, shape=list(labels.shape),
                  object_count=quality(labels)["count"], validation="synthetic execution only")
    return result

