"""Segmentation of single-channel image planes and instance quality control."""
from functools import lru_cache
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import numpy as np

from .preprocessing import _plane, _remove_small, normalize as normalize_image


SEGMENTERS = {
    "watershed": {"min_distance": 5, "min_size": 15, "threshold": "otsu", "invert": False},
    "cellpose": {"model": "cpsam", "device": "auto", "diameter": 0.0, "flow_threshold": 0.4,
                 "cellprob_threshold": 0.0, "min_size": 15, "normalize": True},
    "stardist": {"model": "2D_versatile_fluo", "prob_thresh": 0.5, "nms_thresh": 0.4, "normalize": True},
}

_STARDIST_MODELS = ["2D_versatile_fluo", "2D_paper_dsb2018"]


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
    if cellpose and cellpose.startswith("4.") and int(cellpose.split(".")[1]) >= 2:
        models.append("cpsam_v2")
        if _version("dinov3"):
            models.extend(["cpdino", "cpdino-vitb"])
    tensorflow = _version("tensorflow") or _version("tensorflow-cpu") or _version("tensorflow-macos")
    return {
        "watershed": {"available": bool(skimage), "version": skimage, "models": [], "extra": "processing"},
        "cellpose": {"available": bool(cellpose and cellpose.startswith("4.") and _version("torch")),
                     "version": cellpose, "models": models, "extra": "cellpose"},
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
    if model not in models.MODEL_NAMES:
        path = Path(model).expanduser()
        if not path.is_file():
            raise ValueError(f"Choose an existing checkpoint or a supported model: {models.MODEL_NAMES}")
        model = str(path.resolve())
    devices = {"cuda": torch.cuda.is_available(), "mps": torch.backends.mps.is_available(), "cpu": True}
    if device == "auto":
        device = next(name for name, ready in devices.items() if ready)
    if not devices.get(device):
        raise ValueError(f"Cellpose device {device!r} is unavailable")
    return models.CellposeModel(pretrained_model=model, device=torch.device(device),
                                gpu=device != "cpu", use_bfloat16=device == "cuda" and torch.cuda.is_bf16_supported())


def clear_model_cache():
    """Drop references to the last two inference models before a memory-intensive job."""
    _predictor.cache_clear()


@lru_cache(maxsize=2)
def _predictor(method, model, device, timestamp):
    if method == "cellpose":
        return load_cellpose(model, device)
    try:
        from stardist.models import StarDist2D
    except ImportError as exc:
        raise ImportError("Install cytotoxicvision[stardist] for StarDist and TensorFlow") from exc
    if model in _STARDIST_MODELS:
        predictor = StarDist2D.from_pretrained(model)
        if predictor is None:
            raise ValueError(f'Could not load {model}. Check the StarDist weights and Keras cache.')
        return predictor
    directory = Path(model)
    if not (directory / "config.json").is_file() or not any(directory.glob("*.h5")):
        raise ValueError("Choose a StarDist model directory containing config.json and trained .h5 weights")
    return StarDist2D(None, name=directory.name, basedir=str(directory.parent))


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
    method : {'cellpose', 'stardist', 'watershed'}
        Cellpose 4, a single-channel StarDist2D model or marker-based watershed.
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
        if isinstance(default, bool):
            if not isinstance(value, bool):
                raise ValueError(f"{key} must be true or false")
            continue
        if key == "threshold":
            value = float(value)
        if type(value) not in (int, float) or not np.isfinite(value):
            raise ValueError(f"{key} must be a finite number")
        if isinstance(default, int) and (not isinstance(value, int) or value < 1):
            raise ValueError(f"{key} must be a positive integer")
        if key in ("nms_thresh", "prob_thresh") and not 0 <= value <= 1:
            raise ValueError(f"{key} must be between zero and one")
        if key in ("diameter", "flow_threshold") and value < 0:
            raise ValueError(f"{key} cannot be negative")
    x = _plane(image)
    if method == "watershed":
        if model is not None:
            raise ValueError("Watershed has no model weights")
        return _labels(_watershed(x, **options))
    default_model = options.pop("model")
    model = str(default_model if model is None else model)
    options.pop("device", None)
    path = Path(model).expanduser()
    stamp = None
    if path.exists():
        model = str(path.resolve())
        stamp = max(p.stat().st_mtime_ns for p in (path, *path.glob("*.h5")))
    predictor = _predictor(method, model, device, stamp)
    if method == "cellpose":
        options["diameter"] = options["diameter"] or None
        result = predictor.eval(x.copy(), **options)[0]
    else:
        if options.pop("normalize"):
            x = normalize_image(x)
        result = predictor.predict_instances(x, **options)[0]
    labels = _labels(result)
    if labels.shape != x.shape:
        raise ValueError(f"Predicted mask shape {labels.shape} differs from image shape {x.shape}")
    return labels


def objects(labels):
    """Return per-instance area (px²), equivalent diameter (px), circularity and border status.

    Eccentricity and circularity are dimensionless. Circularity uses the
    Crofton perimeter estimate. IDs can be sparse and are local to a frame.
    """
    try:
        from skimage.measure import regionprops
    except ImportError as exc:
        raise ImportError("Install cytotoxicvision[processing] for shape measurements") from exc
    labels = _labels(labels)
    ids, dense = np.unique(labels, return_inverse=True)
    offset = int(ids[0] != 0)
    regions = regionprops(dense.reshape(labels.shape) + offset)
    rows = []
    for region in regions:
        y, x, bottom, right = region.bbox
        rows.append({
            "id": int(ids[region.label - offset]),
            "area": int(region.area),
            "diameter": float(region.equivalent_diameter_area),
            "circularity": float(4 * np.pi * region.area / region.perimeter_crofton ** 2),
            "eccentricity": float(region.eccentricity),
            "border": bool(y == 0 or x == 0 or bottom == labels.shape[0] or right == labels.shape[1]),
        })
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

