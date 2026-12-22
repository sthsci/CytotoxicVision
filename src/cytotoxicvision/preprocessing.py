"""Reproducible intensity transforms on single microscopy planes."""
from functools import partial
from pathlib import Path

import numpy as np

from .common import atomic_json, read_json


OPERATIONS = {
    "normalize": {"low": 1.0, "high": 99.8},
    "minmax": {},
    "fixed_range": {"low": 0.0, "high": 65535.0},
    "adjust_gamma": {"gamma": 1.0},
    "adjust_log": {"gain": 1.0},
    "adjust_sigmoid": {"cutoff": 0.5, "gain": 10.0},
    "equalize_hist": {},
    "equalize_adapthist": {"clip_limit": 0.01, "kernel_size": 32},
    "illumination_correction": {"sigma": 40.0, "max_gain": 3.0},
    "rolling_ball": {"radius": 50},
    "white_tophat": {"radius": 10},
    "black_tophat": {"radius": 10},
    "gaussian": {"sigma": 1.0},
    "median": {"radius": 1},
    "denoise_bilateral": {"sigma_color": 0.05, "sigma_spatial": 2.0},
    "denoise_nl_means": {"h": 0.1, "patch_size": 5, "patch_distance": 6},
    "denoise_wavelet": {"sigma": 0.05},
    "denoise_tv_chambolle": {"weight": 0.1},
    "unsharp_mask": {"radius": 1.0, "amount": 1.0},
    "threshold_otsu": {},
    "threshold_local": {"block_size": 35, "offset": 0.0},
    "threshold_multiotsu": {"classes": 3},
    "opening": {"radius": 1},
    "closing": {"radius": 1},
    "erosion": {"radius": 1},
    "dilation": {"radius": 1},
    "remove_small_objects": {"max_size": 15},
    "remove_small_holes": {"max_size": 15},
}


def _plane(image):
    pixels = np.asarray(image)
    if pixels.ndim != 2 or pixels.size == 0 or pixels.dtype.kind not in "buif":
        raise ValueError("Select one non-empty numeric image plane (Y, X)")
    pixels = pixels.astype(np.float32, copy=False)
    if not np.isfinite(pixels).all():
        raise ValueError("Image contains non-finite pixels")
    return pixels


def _scale(image, low, high):
    if low == high:
        return np.zeros_like(image)
    return (image - float(low)) / float(high - low)


def _percentiles(bounds):
    low, high = bounds
    if not 0 <= low < high <= 100:
        raise ValueError("Percentiles must satisfy 0 <= low < high <= 100")
    return low, high


def normalize(image, percentiles=(1.0, 99.8), output_range=(0.0, 1.0), clip=True):
    """Rescale a finite YX image between two intensity percentiles.

    Parameters
    ----------
    image : array-like
        One two-dimensional numeric plane.
    percentiles : pair of float
        Increasing lower and upper percentiles in [0, 100].
    output_range : pair of float
        Intensities assigned to the two percentiles.
    clip : bool
        Clamp values outside this interval.

    Returns
    -------
    numpy.ndarray
        Float32 image. If both percentiles coincide, the full intensity
        range is used. A constant plane maps to the lower output value.
    """
    image = _plane(image)
    a, b = output_range
    if not np.isfinite([a, b]).all() or a >= b:
        raise ValueError("Expected two finite increasing output intensities")
    low, high = np.percentile(image, _percentiles(percentiles))
    if low == high:
        low, high = image.min(), image.max()
    scaled = _scale(image, low, high)
    if clip:
        np.clip(scaled, 0, 1, out=scaled)
    return _plane(float(a) + scaled * float(b - a))


def illumination_correction(image, sigma=40.0, max_gain=3.0):
    """Divide out a smooth illumination field estimated from one image.

    Parameters
    ----------
    image : array-like
        Finite YX plane with a diffuse background or evenly distributed signal.
    sigma : float
        Positive Gaussian standard deviation in pixels. Choose a value larger
        than the objects and smaller than the scale of the shading.
    max_gain : float
        Maximum amplification of dim pixels. Must be at least one.

    Returns
    -------
    numpy.ndarray
        Float32 plane on the original intensity scale. Constant fields and
        images without enough positive signal for an estimate pass through.
    """
    return Pipeline().illumination_correction(sigma=sigma, max_gain=max_gain).apply(image)


def unmix_channels(channels, mixing_matrix):
    """Recover fluorophore intensities from a CYX frame and a measured C×C matrix.

    Rows describe observed channels, columns describe fluorophores. Negative
    estimates are clipped to zero. Supply the calibration for this acquisition.
    """
    pixels = np.asarray(channels, dtype=np.float32)
    matrix = np.asarray(mixing_matrix, dtype=float)
    if pixels.ndim != 3 or not pixels.size or matrix.shape != (len(pixels), len(pixels)):
        raise ValueError("Expected CYX data and a square mixing matrix matching C")
    if not np.isfinite(matrix).all() or not np.isfinite(pixels).all():
        raise ValueError("Channels and mixing matrix must contain finite values")
    if np.linalg.matrix_rank(matrix) < len(pixels):
        raise ValueError("The mixing matrix must have full rank")
    unmixed = np.linalg.solve(matrix, pixels.reshape(len(pixels), -1))
    return unmixed.reshape(pixels.shape).clip(min=0).astype(np.float32)


def _step(name, params):
    if not isinstance(name, str) or name not in OPERATIONS or not isinstance(params, dict):
        raise ValueError(f"Unknown operation or invalid parameters: {name}")
    defaults = OPERATIONS[name]
    if params.keys() - defaults.keys():
        raise ValueError(f"Unexpected parameter for {name}. Choose from {list(defaults)}")
    values = defaults | params
    for key, value in values.items():
        if type(value) not in (int, float) or not np.isfinite(value):
            raise ValueError(f"{name}.{key} must be a finite number")
        if isinstance(defaults[key], int) and not isinstance(value, int):
            raise ValueError(f"{name}.{key} must be an integer")
        if key not in {"low", "high", "offset", "cutoff", "amount"} and value <= 0:
            raise ValueError(f"{name}.{key} must be positive")
    if name == "normalize":
        _percentiles((values["low"], values["high"]))
    if name == "fixed_range" and values["low"] >= values["high"]:
        raise ValueError("Intensity limits must increase")
    if name == "threshold_local" and values["block_size"] % 2 == 0:
        raise ValueError("Choose an odd block_size for local thresholding")
    if name == "threshold_multiotsu" and not 2 <= values["classes"] <= 5:
        raise ValueError("Choose between 2 and 5 classes")
    if values.get("clip_limit", 0) > 1:
        raise ValueError("clip_limit must not exceed 1")
    if values.get("max_gain", 1) < 1:
        raise ValueError("max_gain must be at least 1")
    return {"name": name, "params": values}


def _remove_small(mask, name, max_size):
    import skimage
    from skimage import morphology

    if tuple(map(int, skimage.__version__.split(".")[:2])) >= (0, 26):
        return getattr(morphology, name)(mask, max_size=max_size)
    return getattr(morphology, name)(mask, max_size + 1)


def _transform(x, name, params):
    if name == "normalize":
        return normalize(x, (params["low"], params["high"]))
    if name == "fixed_range":
        return _scale(x, **params).clip(0, 1)
    if name == "minmax":
        return _scale(x, x.min(), x.max())

    try:
        from skimage import exposure, filters, morphology, restoration
    except ImportError as exc:
        raise ImportError("Install cytotoxicvision[processing] for scikit-image operations") from exc

    if name.startswith(("adjust_", "equalize_", "denoise_")):
        if x.min() < 0 or x.max() > 1:
            x = _scale(x, x.min(), x.max())
        if x.min() == x.max():
            return x
        if name.startswith("denoise_"):
            try:
                return getattr(restoration, name)(x, **params)
            except ImportError as exc:
                raise ImportError(f"Install cytotoxicvision[processing] for {name}: {exc}") from exc
        return getattr(exposure, name)(x, **params)
    if name == "rolling_ball":
        return x - restoration.rolling_ball(x, **params)
    if name == "illumination_correction":
        # Suppress bright outliers in the field estimate only, preserving the source signal.
        ceiling = np.percentile(x, 95)
        if ceiling <= 0 or x.min() == x.max():
            return x
        field = filters.gaussian(x.clip(0, ceiling).astype(float), sigma=params["sigma"],
                                 mode="reflect", preserve_range=True)
        reference = np.median(field)
        if reference <= 0:
            return x
        np.maximum(field, reference / params["max_gain"], out=field)
        limit = np.finfo(np.float32).max
        return (x * (reference / field)).clip(-limit, limit)
    if name in ("gaussian", "unsharp_mask"):
        return getattr(filters, name)(x, preserve_range=True, **params)
    if name == "threshold_multiotsu":
        return np.digitize(x, filters.threshold_multiotsu(x, **params))
    if name.startswith("threshold_"):
        return x > getattr(filters, name)(x, **params)
    if name.startswith("remove_small_"):
        if not ((x == 0) | (x == 1)).all():
            raise ValueError(f"Apply a binary threshold before {name}")
        return _remove_small(x.astype(bool), name, **params)
    footprint = morphology.disk(params["radius"])
    operation = filters.median if name == "median" else getattr(morphology, name)
    return operation(x, footprint=footprint)


class Pipeline:
    """Ordered image operations shared by the desktop studio and Python.

    Each step is a dictionary with a name from OPERATIONS and optional
    params. Method calls append steps and return this pipeline. An empty
    pipeline copies the input as float32. Exposure and denoising operations
    first rescale values outside [0, 1] by the plane's minimum and maximum.

    Examples
    --------
    >>> recipe = Pipeline().normalize().gaussian(sigma=1.2)
    >>> recipe.apply(np.eye(32)).shape
    (32, 32)
    """

    def __init__(self, steps=()):
        self.steps = []
        for step in steps:
            if not isinstance(step, dict) or set(step) - {"name", "params"}:
                raise ValueError("Each step needs a name and optional params")
            self.steps.append(_step(step.get("name"), step.get("params", {})))

    def add(self, name, **params):
        """Append a named operation using the defaults for omitted parameters."""
        self.steps.append(_step(name, params))
        return self

    def normalize(self, percentiles=(1.0, 99.8)):
        """Append percentile normalisation."""
        low, high = _percentiles(percentiles)
        return self.add("normalize", low=low, high=high)

    def illumination_correction(self, sigma=40.0, max_gain=3.0):
        """Append multiplicative shading correction with a bounded local gain."""
        return self.add("illumination_correction", sigma=sigma, max_gain=max_gain)

    def rolling_ball(self, radius=50):
        """Subtract an additive rolling-ball background with a positive integer radius."""
        return self.add("rolling_ball", radius=radius)

    def equalize_adapthist(self, clip_limit=0.01, kernel_size=32):
        """Append CLAHE with a relative contrast limit and square tile size in pixels."""
        return self.add("equalize_adapthist", clip_limit=clip_limit, kernel_size=kernel_size)

    def __dir__(self):
        return sorted(set(super().__dir__()) | OPERATIONS.keys())

    def __getattr__(self, name):
        if name not in OPERATIONS:
            raise AttributeError(name)
        return partial(self.add, name)

    def apply(self, image):
        """Apply the recipe to one finite YX plane and return float32 pixels."""
        result = _plane(image).copy()
        for step in self.steps:
            checked = _step(step["name"], step["params"])
            result = _plane(_transform(result, **checked))
        return result

    def fit(self, frames):
        """Return a new pipeline with one shared intensity range for a series.

        Consume a sequence or iterator of YX frames. The range is measured
        after any steps preceding normalisation. Percentiles use a repeatable
        uniform sample of at most one million pixels. Extrema are exact.
        """
        indices = [i for i, s in enumerate(self.steps) if s["name"] in ("normalize", "minmax")]
        if len(indices) != 1:
            raise ValueError("Series fitting needs exactly one normalize or minmax step")
        index = indices[0]
        prefix = Pipeline(self.steps[:index])
        bounds = self.steps[index]["params"]
        rng = np.random.default_rng(0)
        sample, keys = np.empty(0, dtype=np.float32), np.empty(0)
        low, high = np.inf, -np.inf
        limit = 1_000_000
        for frame in frames:
            x = prefix.apply(frame).ravel()
            low, high = min(low, float(x.min())), max(high, float(x.max()))
            if bounds:
                # Retain the smallest random keys across the entire stream.
                scores = rng.random(x.size)
                if keys.size == limit:
                    indices = scores < keys.max()
                    x, scores = x[indices], scores[indices]
                keys = np.concatenate((keys, scores))
                sample = np.concatenate((sample, x))
                if keys.size > limit:
                    keep = np.argpartition(keys, limit)[:limit]
                    keys, sample = keys[keep], sample[keep]
        if low > high:
            raise ValueError("Select at least one frame")
        if bounds:
            a, b = np.percentile(sample, (bounds["low"], bounds["high"]))
            if a < b:
                low, high = float(a), float(b)
        fitted = Pipeline(self.steps)
        fitted.steps[index] = _step("fixed_range", {"low": low, "high": high if high > low else low + 1})
        return fitted

    def save(self, path):
        """Save the ordered steps and explicit defaults as a JSON recipe."""
        atomic_json(path, self.steps)
        return Path(path)

    @classmethod
    def load(cls, path):
        """Read and validate a JSON recipe without executing arbitrary code."""
        return cls(read_json(path))

