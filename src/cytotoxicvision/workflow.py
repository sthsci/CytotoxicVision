"""Reproducible frame selection, batch processing and correction projects."""
from __future__ import annotations

from copy import deepcopy
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import numpy as np

from .common import atomic_json, now, sha256
from .preprocessing import Pipeline
from .project import create_project
from .segmentation import _labels, quality, segment


def _versions():
    result = {}
    for package in ("numpy", "tifffile", "nd2", "pylibCZIrw", "scikit-image", "cellpose", "stardist", "torch", "tensorflow"):
        try:
            result[package] = version(package)
        except PackageNotFoundError:
            continue
    from . import __version__
    return dict(result, cytotoxicvision=__version__)


def _resolve(record, layer):
    channel = layer.get("channel", 0)
    if isinstance(channel, str):
        channel = record["channels"].index(channel)
    if type(channel) is not int or not 0 <= channel < record["shape"][1]:
        raise ValueError(f"Unknown input channel for {record['path']}")
    if layer.get("channel_name", record["channels"][channel]) != record["channels"][channel]:
        raise ValueError("Channel order differs across files. Select fields with the same channel layout.")
    return channel


def _prepare(experiment, record, layers, frames, z, progress):
    def planes(channel):
        for i, frame in enumerate(frames):
            progress(dict(stage="Calibrating", completed=i, total=len(frames)))
            yield experiment.read(record["id"], frame=frame, z=z)[channel]

    configured = []
    for spec in layers:
        c = _resolve(record, spec)
        if spec.get("method") == "import":
            _mask_source(experiment, record, spec.get("params", {}), z)
        pipeline = Pipeline(spec.get("steps", []))
        if spec.get("scope", "frame") == "series":
            pipeline = pipeline.fit(planes(c))
        elif spec.get("scope", "frame") != "frame":
            raise ValueError("Choose frame or series normalisation")
        configured.append((c, pipeline, spec.get("method", "watershed"), spec.get("params", {})))
    return configured


def _mask_source(experiment, record, params, z):
    try:
        source = experiment.record(params.get("source"))
    except KeyError as exc:
        raise ValueError("Select a mask TIFF in this experiment") from exc
    t, c, depth, y, x = source["shape"]
    shape = record["shape"]
    if source["id"] == record["id"] or source["error"] or not source["path"].lower().endswith((".tif", ".tiff")):
        raise ValueError("Choose a separate, readable TIFF of instance labels")
    if (t, y, x) != (shape[0], *shape[-2:]):
        raise ValueError("Mask time points and YX dimensions must match the acquisition")
    if depth != 1 and (depth != shape[2] or z in ("max", "mean")):
        raise ValueError("Choose a matching Z plane or supply single-plane labels for a projection")
    channel = params.get("channel", 0)
    if type(channel) is not int or not 0 <= channel < c:
        raise ValueError("Choose a valid mask channel")
    return source


def _predict(plane, pipeline, method, params, experiment, frame, z):
    image = pipeline.apply(plane) if pipeline.steps else plane
    if method == "manual":
        masks = np.zeros(plane.shape, np.uint32)
    elif method == "import":
        source = experiment.record(params["source"])
        plane_index = 0 if source["shape"][2] == 1 else z
        masks = _labels(experiment.read(source["id"], frame=frame, z=plane_index)[params.get("channel", 0)])
    else:
        masks = segment(image, method=method, **params)
    return image, masks


def preview(experiment, record, layer, *, frame=0, z=0, frames=None, predict=True, progress=lambda event: None):
    """Return raw, processed and predicted YX arrays for one catalogue entry.

    For series normalisation, pass the same frame indices used in the batch.
    Set predict=False to preview preprocessing without loading a model.
    """
    indices = list(range(record["shape"][0])) if frames is None else list(frames)
    c, pipeline, method, params = _prepare(experiment, record, [layer], indices, z, progress)[0]
    raw = experiment.read(record["id"], frame=frame, z=z)[c]
    return raw, *_predict(raw, pipeline, method if predict else "manual", params, experiment, frame, z)


def run_batch(experiment, records, layers, *, frames=None, z=0, progress=lambda event: None):
    """Create one new correction project per field and return its paths.

    records is a selection from Experiment.select. Each layer specifies name,
    channel (name or index), steps, scope ('frame' or 'series'), method and
    params. Use method='manual' for a preprocessing-only run with empty masks.
    Use method='import' with params={'source': mask_record_id, 'channel': 0}
    for a separate integer TIFF with matching time and spatial dimensions.
    frames is a strictly increasing sequence of zero-based indices or None.
    z accepts a plane number, 'mean' or 'max'. The callback receives progress
    dictionaries. Raise InterruptedError in the callback to cancel between
    planes. Completed fields survive interruption and earlier runs are immutable.
    """
    records, layers = list(records), deepcopy(list(layers))
    for spec in layers:
        params = spec.get("params", {})
        if params.get("model"):
            params["model"] = str(Path(params["model"]).expanduser())
    if not records or not layers:
        raise ValueError("Select at least one field and one mask layer")
    if len({r["id"] for r in records}) != len(records):
        raise ValueError("Choose distinct fields")
    if len(records) > 1 and any(s.get("method") == "import" for s in layers):
        raise ValueError("Pair each imported label file with one acquisition at a time")
    names = [s.get("name", f"Layer {i + 1}") for i, s in enumerate(layers)]
    if len(set(names)) != len(names) or any(not s.strip() for s in names):
        raise ValueError("Use distinct, non-empty mask names")
    requested = None if frames is None else list(frames)
    for r in records:
        if r["shape"][-1] * r["shape"][-2] > 4096**2:
            raise ValueError("Choose a smaller region. The editor supports up to 16,777,216 pixels per plane.")
        if r.get("error"):
            raise ValueError(r["error"])
        if requested is not None and (not requested or any(type(t) is not int or t < 0 or t >= r["shape"][0]
                                                         for t in requested) or requested != sorted(set(requested))):
            raise ValueError("Use distinct, increasing frame indices present in every selected field")
        if z not in ("max", "mean") and (type(z) is not int or not 0 <= z < r["shape"][2]):
            raise ValueError("Select a valid Z plane or projection")
        for layer in layers:
            _resolve(r, layer)
    root = experiment.workspace / "segmentations"
    root.mkdir(exist_ok=True)
    paths = []
    versions = _versions()
    for index, r in enumerate(records):
        count, channels, _, height, width = r["shape"]
        indices = requested if requested is not None else list(range(count))
        specs = _prepare(experiment, r, layers, indices, z, progress)
        mapping, channel_names, inputs = [], list(r["channels"]), list(range(channels))
        for c, *_ in specs:
            if c in mapping:
                mapping.append(len(inputs))
                inputs.append(c)
                channel_names.append(f"{channel_names[c]} (input {len(inputs)})")
            else:
                mapping.append(c)
        steps = [bool(p.steps) for _, p, _, _ in specs]
        shape = (len(indices), len(inputs), height, width)
        times = r.get("timestamps_s")
        selected = [times[i] for i in indices] if times and len(times) == count else []
        provenance = dict(source_id=r["id"], source_path=r["path"], series=r.get("series"),
                          groups=r["groups"], source_frames=indices, z=z, processed=steps,
                          spacing_um=r.get("metadata", {}).get("spacing_um"),
                          model=", ".join(s[2] for s in specs), versions=versions,
                          layers=layers, fitted_steps=[p.steps for _, p, _, _ in specs],
                          created_utc=now(), source_sha256=experiment.checksum(r["id"]))
        if credit := r.get("metadata", {}).get("attribution"):
            provenance["attribution"] = credit
        for spec in layers:
            if spec.get("method") == "import":
                src = experiment.record(spec["params"]["source"])
                provenance.setdefault("imported_masks", []).append(
                    dict(path=src["path"], series=src["series"], sha256=experiment.checksum(src["id"])))
            model = spec.get("params", {}).get("model")
            if model and Path(model).is_file():
                provenance.setdefault("weights_sha256", {})[model] = sha256(model)
        run = root / (Path(r["path"]).stem[:60] + "-" + uuid4().hex[:12])
        stats = []
        with TemporaryDirectory(dir=root) as scratch:
            def mapped(name, dtype, dims):
                return np.memmap(Path(scratch) / name, mode="w+", dtype=dtype, shape=dims)
            raw = processed = masks = None
            try:
                masks = mapped("masks", np.uint32, (len(indices), len(layers), height, width))
                if any(steps):
                    processed = mapped("processed", np.float32, shape)
                for j, t in enumerate(indices):
                    progress(dict(stage=f"Field {index+1}/{len(records)}", completed=j, total=len(indices)))
                    frame = experiment.read(r["id"], frame=t, z=z)
                    if raw is None:
                        raw = mapped("raw", frame.dtype, shape)
                    raw[j] = frame[inputs]
                    if processed is not None:
                        processed[j] = raw[j]
                    for k, (c, pipeline, method, params) in enumerate(specs):
                        image, labels = _predict(frame[c], pipeline, method, params, experiment, t, z)
                        masks[j, k] = labels
                        if processed is not None:
                            processed[j, mapping[k]] = image
                        stats.append(dict(frame=t, layer=names[k], **quality(labels)))
                progress(dict(stage="Saving", completed=len(indices), total=len(indices)))
                spacing = r.get("metadata", {}).get("spacing_um") or {}
                pixel_yx = [spacing.get(axis) for axis in ("Y", "X")]
                create_project(run, raw, masks, axes="TCYX", mask_axes="TCYX", processed=processed,
                               mask_names=names, channel_names=channel_names, image_channels=mapping,
                               pixel_size_um=r.get("pixel_size_um"), pixel_size_yx_um=pixel_yx if all(pixel_yx) else None, provenance=provenance,
                               timestamps_s=selected if selected else None)
                atomic_json(run / "quality.json", stats)
                paths.append(run)
            finally:
                for array in (raw, processed, masks):
                    if array is not None:
                        array._mmap.close()
    return paths
