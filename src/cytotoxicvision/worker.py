"""Headless, restartable analysis workers with checked inputs and atomic outputs."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import contextlib
import importlib.metadata
from importlib import import_module
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import tempfile
import uuid

import numpy as np

from .common import Conflict, atomic_json, digest, lock, now, read_json, sha256

SCHEMA = 1
STAGES = {"segmentation", "tracking", "interactions"}


def safe_path(root, relative, *, must_exist=False):
    """Resolve a workspace entry, rejecting every symlink and traversal component."""
    root = Path(root).absolute()
    if any(p.is_symlink() for p in (root, *root.parents)):
        raise ValueError("Workspace paths must not contain symbolic links")
    if not isinstance(relative, str) or not relative or "\\" in relative or any(ord(c) < 32 for c in relative):
        raise ValueError("Use a relative workspace filename")
    name = Path(relative)
    if name.is_absolute() or any(p in (".", "..") for p in name.parts):
        raise ValueError("A file must remain inside its workspace")
    path = root / name
    current = root
    for part in name.parts:
        current /= part
        if current.is_symlink():
            raise ValueError("Workspace entries must not be symbolic links")
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("A file must remain inside its workspace")
    if must_exist and not path.is_file():
        raise FileNotFoundError(f"Missing worker input: {name}")
    return path


def task_directories(root, values):
    """Read a saved job's task paths without allowing it to name another workspace."""
    if not isinstance(values, list) or not values or any(not isinstance(v, str) for v in values):
        raise ValueError("A saved job requires its own task directories")
    result = []
    for value in values:
        try:
            relative = Path(value).absolute().relative_to(Path(root).absolute())
        except ValueError as exc:
            raise ValueError("A saved task must remain inside its job directory") from exc
        result.append(str(safe_path(root, relative.as_posix() + "/task.json", must_exist=True).parent))
    if len(result) != len(set(result)):
        raise ValueError("A saved job cannot repeat a task directory")
    return result


def _json(value):
    if isinstance(value, dict):
        return {str(k): _json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json(v) for v in value]
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, np.ndarray):
        return value.tolist()
    return value


def task_spec(directory, *, verify=True):
    root = Path(directory).absolute()
    spec = read_json(safe_path(root, "task.json", must_exist=True))
    if spec.get("schema_version") != SCHEMA or spec.get("stage") not in STAGES:
        raise ValueError("Unsupported worker task schema or stage")
    if not re.fullmatch(r"[a-f0-9]{32}", str(spec.get("id", ""))):
        raise ValueError("Invalid worker task ID")
    if not isinstance(spec.get("inputs"), dict) or not spec["inputs"]:
        raise ValueError("A task requires named inputs")
    if not isinstance(spec.get("options", {}), dict) or not isinstance(spec.get("metadata", {}), dict):
        raise ValueError("Task options and metadata must be JSON objects")
    for key, record in spec["inputs"].items():
        if not re.fullmatch(r"[a-z][a-z0-9_]*", key) or not isinstance(record, dict):
            raise ValueError("Invalid worker input name")
        path = safe_path(root, record.get("path"), must_exist=verify)
        if path.suffix not in (".npy", ".json") or not re.fullmatch(r"[a-f0-9]{64}", str(record.get("sha256", ""))):
            raise ValueError("Inputs require a NumPy or JSON file and its SHA-256")
        if verify and sha256(path) != record["sha256"]:
            raise Conflict(f"Worker input changed: {key}")
    for dependency in spec.get("dependencies", []):
        if not re.fullmatch(r"[a-f0-9]{32}", str(dependency)):
            raise ValueError("Dependencies must be task IDs")
    digest(spec)
    return spec


def input_arrays(directory, spec):
    result = {}
    for name, record in spec["inputs"].items():
        path = safe_path(directory, record["path"], must_exist=True)
        if path.suffix == ".json":
            result[name] = read_json(path)
        else:
            value = np.load(path, mmap_mode="r", allow_pickle=False)
            if value.dtype.kind not in "buif" or not value.size:
                raise ValueError("Worker arrays must contain real, non-empty numerical data")
            result[name] = value
    return result


def _versions():
    versions = {}
    for package in ("cytotoxicvision", "numpy", "scikit-image", "cellpose", "stardist", "btrack", "trackpy", "ultrack", "dinov3"):
        with contextlib.suppress(importlib.metadata.PackageNotFoundError):
            versions[package] = importlib.metadata.version(package)
    return versions


def check_backend(stage, options, *, defer_device_check=False):
    """Check installed code and selected model location without loading weights."""
    if stage not in STAGES or not isinstance(options, dict) or type(defer_device_check) is not bool:
        raise ValueError('Choose a supported worker stage and an options object')
    report = dict(stage=stage, inference_checked=False, weights_checked=False)
    if stage == 'segmentation':
        from .segmentation import backend_info
        method = options.get('method', 'watershed')
        info = backend_info()
        if method not in {*info, 'manual', 'import'}:
            raise ValueError('Choose a supported segmentation method')
        if method in info and not info[method]['available']:
            raise ImportError(f"Install cytotoxicvision[{info[method]['extra']}] in the selected worker")
        params = options.get('params', {})
        if not isinstance(params, dict):
            raise ValueError('Segmentation parameters must be an object')
        report['method'] = method
        if method == 'cellpose':
            import torch
            from cellpose import models
            model = str(params.get('model') or 'cpsam')
            if model in models.MODEL_NAMES:
                status = info['cellpose'].get('model_status', {}).get(model, {'available': True})
                if not status['available']:
                    raise ImportError('Selected Cellpose model needs ' + ', '.join(status['missing']))
                if model.startswith('cpdino'):
                    try:
                        import_module('dinov3.hub.backbones')
                    except ImportError as exc:
                        raise ImportError('Selected Cellpose-DINO model needs the versioned DINOv3 inference package and its dependencies') from exc
                report['weight_source'] = 'official_cache_or_download'
            else:
                path = Path(model).expanduser()
                if not path.is_file() or not path.stat().st_size:
                    raise ValueError(f'Cellpose checkpoint {model!r} is unavailable on this worker')
                with path.open('rb') as checkpoint:
                    checkpoint.read(1)
                report['weight_source'] = 'readable_custom_checkpoint'
            device = params.get('device', 'auto')
            if device not in ('auto', 'cpu', 'cuda', 'mps'):
                raise ValueError('Choose auto, CPU, CUDA or MPS for Cellpose')
            if not defer_device_check:
                devices = {'auto': True, 'cpu': True, 'cuda': torch.cuda.is_available(), 'mps': torch.backends.mps.is_available()}
                if not devices[device]:
                    raise ValueError(f'Cellpose device {device!r} is unavailable on this worker')
            report.update(model=model, device=device, device_checked=not defer_device_check)
        elif method == 'stardist':
            import_module('stardist.models')
            model = str(params.get('model') or '2D_versatile_fluo')
            if model not in info['stardist']['models']:
                path = Path(model).expanduser()
                if not path.is_dir() or not (path/'config.json').is_file() or not list(path.glob('*.h5')):
                    raise ValueError('Choose a supported StarDist model or a directory with config.json and H5 weights')
                for selected in [path/'config.json', *path.glob('*.h5')]:
                    with selected.open('rb') as checkpoint:
                        checkpoint.read(1)
                report['weight_source'] = 'readable_custom_checkpoint'
            else:
                report['weight_source'] = 'official_cache_or_download'
            if params.get('device', 'auto') != 'auto':
                raise ValueError('TensorFlow determines StarDist device placement; use device=auto')
            report.update(model=model, device_checked=False)
        elif method in ('threshold', 'watershed'):
            import_module('skimage.filters')
    elif stage == 'tracking':
        from .tracking import backend_info, _fiji
        method = options.get('method', 'btrack')
        info = backend_info()
        if method not in info:
            raise ValueError('Choose btrack, Trackpy, TrackMate, Ultrack or the named nearest-distance baseline')
        if method == 'trackmate':
            fiji = _fiji(options.get('fiji'))
            java = options.get('java') or next(iter(sorted((fiji/'java').glob('**/bin/java'))), None) or shutil.which('java')
            if not java or not Path(java).is_file() or not os.access(java, os.X_OK):
                raise ImportError('Install executable Java in the selected Fiji worker')
            reply = subprocess.run([str(java), '-version'], capture_output=True, text=True, timeout=15)
            if reply.returncode:
                raise ImportError('The selected Fiji Java runtime could not start')
        else:
            if not info[method]['available']:
                raise ImportError(info[method].get('reason') or f'Install {method} in the selected worker')
            if method != 'nearest':
                import_module(method)
            if method == 'btrack':
                from btrack.libwrapper import get_library
                get_library()
            elif method == 'ultrack':
                import_module('higra')
                import_module('mip')
        report['method'] = method
    else:
        import_module('scipy.ndimage')
        import_module('cytotoxicvision.interactions')
        report['method'] = 'contact_detection'
    return report


def _directory_ready(directory):
    directory = Path(directory)
    if not directory.is_absolute() or '..' in directory.parts:
        raise ValueError('Worker directories must be absolute paths without traversal')
    safe_path(directory.parent, directory.name)
    ancestor = directory
    while not ancestor.exists():
        ancestor = ancestor.parent
    if not ancestor.is_dir() or not os.access(ancestor, os.W_OK | os.X_OK):
        raise OSError('The selected worker directory is not writable')
    return shutil.disk_usage(ancestor).free


def prepare_cache(directory):
    _directory_ready(directory)
    root = Path(directory)
    root.mkdir(parents=True, exist_ok=True)
    for name in ('cellpose', 'keras'):
        safe_path(root, name).mkdir(exist_ok=True)
    with tempfile.TemporaryFile(dir=root):
        pass
    return dict(directory=str(root), writable=True)


def capabilities(request):
    from . import __version__
    if not isinstance(request, dict) or request.get('schema_version') != SCHEMA:
        raise ValueError('Unsupported worker capability request schema')
    requirements = request.get('requirements')
    if not isinstance(requirements, list) or not 1 <= len(requirements) <= 256 or any(not isinstance(item, dict) for item in requirements):
        raise ValueError('Select between one and 256 stage capability checks')
    checks = [check_backend(item.get('stage'), item.get('options', {}),
                            defer_device_check=request.get('defer_device_check', False)) for item in requirements]
    free = _directory_ready(request['workdir']) if request.get('workdir') else None
    if free is not None and free < 1024*1024:
        raise OSError('The selected worker has insufficient free output storage')
    return dict(schema_version=SCHEMA, application_version=__version__, versions=_versions(),
                checks=checks, free_bytes=free, checked_utc=now())


def preflight(directory, *, defer_device_check=False):
    """Check input hashes, shape and selected package without downloading models."""
    spec = task_spec(directory)
    values = input_arrays(directory, spec)
    required = sum(item.get("size", 0) for item in spec["inputs"].values())
    if shutil.disk_usage(directory).free < max(1024 * 1024, required):
        raise OSError("Insufficient free output storage for this task")
    stage, options = spec["stage"], spec.get("options", {})
    capability = check_backend(stage, options, defer_device_check=defer_device_check)
    if stage == "segmentation":
        images = values.get("images")
        if not isinstance(images, np.ndarray) or images.ndim != 3:
            raise ValueError("Segmentation requires an images TYX NumPy stack")
        method = options.get("method", "watershed")
        if method == "import":
            masks = values.get("masks")
            if not isinstance(masks, np.ndarray) or masks.shape != images.shape or masks.dtype.kind not in "bui" or np.any(masks < 0) or np.any(masks > np.iinfo(np.uint32).max):
                raise ValueError("Imported masks must match TYX images and contain unsigned 32-bit instance labels")
    elif stage == "tracking":
        candidates = [v for k, v in values.items() if k == "masks" or k.startswith("candidate_")]
        if not candidates or any(not isinstance(a, np.ndarray) or a.ndim != 3 for a in candidates):
            raise ValueError("Tracking requires masks or candidate_N TYX stacks")
    else:
        masks = values.get("masks")
        if not isinstance(masks, np.ndarray) or masks.ndim != 4 or masks.shape[1] != 2:
            raise ValueError("Interaction analysis requires a T2YX masks stack")
        if not isinstance(values.get("nodes"), list):
            raise ValueError("Interaction analysis requires nodes.json")
    from . import __version__
    return dict(task_id=spec["id"], stage=stage, input_revision=spec.get("metadata", {}).get("input_revision"),
                schema_version=SCHEMA, application_version=__version__, capability=capability,
                versions=_versions(), checked_utc=now())


def _validate_outputs(directory, spec, record):
    from .tracking import _labels, detections, validate_nodes

    files, options, stage = record["files"], spec.get("options", {}), spec["stage"]
    required = {"result"} | ({"masks", "processed"} if stage == "segmentation" else {"masks"} if stage == "tracking" else set())
    if not required <= files.keys():
        raise ValueError("Completed task is missing required stage outputs")
    result = read_json(safe_path(directory, files["result"]["path"], must_exist=True))
    if not isinstance(result, dict):
        raise ValueError("Worker result must be a JSON object")
    values = input_arrays(directory, spec)
    if stage in ("segmentation", "tracking"):
        masks = _labels(np.load(safe_path(directory, files["masks"]["path"], must_exist=True), mmap_mode="r", allow_pickle=False))
        candidates = [v for k, v in sorted(values.items()) if k == "masks" or k.startswith("candidate_")]
        expected = values["images"] if stage == "segmentation" else candidates[0]
        if masks.shape != expected.shape:
            raise ValueError("Worker masks must preserve the input time and spatial dimensions")
        method = options.get("method", "watershed" if stage == "segmentation" else "btrack")
        if result.get("method") != method:
            raise ValueError("Worker result does not identify the requested method")
        if stage == "tracking":
            validate_nodes(result.get("nodes", []), masks)
            geometry = {(n["frame"], n["label"]): n for n in detections(masks)}
            if any(not np.allclose([n["x"], n["y"]], [geometry[n["frame"], n["label"]][k] for k in ("x", "y")], rtol=0, atol=1e-5)
                   for n in result["nodes"]):
                raise ValueError("Worker detection coordinates do not match the selected masks")
            if options.get("preserve_masks") is True and not np.array_equal(masks, candidates[0]):
                raise Conflict("Worker changed approved mask geometry")
        else:
            processed = np.load(safe_path(directory, files["processed"]["path"], must_exist=True), mmap_mode="r", allow_pickle=False)
            if processed.shape != expected.shape or processed.dtype.kind not in "buif" or any(not np.isfinite(p).all() for p in processed):
                raise ValueError("Processed worker pixels must be finite and aligned to the original images")
            if result.get("source") != spec.get("metadata", {}) or result.get("params") != options.get("params", {}):
                raise Conflict("Segmentation output does not match its candidate provenance")
            from .preprocessing import Pipeline
            Pipeline(result["fitted_steps"])
    else:
        from .interactions import detect, _array_hash, _inputs, _interval, _number
        masks, nodes, _, times, frames, spacing, units = _inputs(values["masks"], values["nodes"], options.get("times"), options.get("source_frames"), options.get("pixel_size"))
        well = options.get("nanowell_mask")
        if well is not None:
            well = np.asarray(well)
            if well.ndim == 2:
                well = np.broadcast_to(well, (len(masks), *masks.shape[-2:]))
        hashes = dict(masks=_array_hash(masks), fluorescence=_array_hash(values.get("fluorescence")),
                      reporter=_array_hash(values.get("reporter")), nanowell=_array_hash(well))
        if (result.get("schema_version") != 1 or result.get("nodes") != nodes or result.get("times_s") != times
                or result.get("source_frames") != frames or result.get("input_hashes") != hashes
                or result.get("mask_sha256") != hashes["masks"]):
            raise Conflict("Interaction output does not match its source coordinates, identities or signals")
        settings = result.get("settings", {})
        if (settings.get("method") != options.get("method", "distance") or settings.get("outcomes") != options.get("outcomes", False)
                or settings.get("distance_units") != units or settings.get("pixel_size_yx_um") != (list(spacing) if units == "um" else None)):
            raise Conflict("Interaction output changed the configured method, mode or units")
        if any(result.get(key) != [] for key in ("deaths", "reviewed_cells", "history")):
            raise ValueError("Automatic interaction jobs cannot create reviewed observations or attribution")
        if any(not isinstance(result.get(key), list) for key in ("cells", "measurements", "target_measurements", "episodes", "death_proposals")):
            raise ValueError("Interaction output is missing required record tables")
        from inspect import signature
        omitted = {"masks", "nodes", "times", "pixel_size", "fluorescence", "reporter", "source_frames", "nanowell_mask", "population_names", "provenance"}
        for key, parameter in signature(detect).parameters.items():
            if key not in omitted and (key not in settings or settings[key] != options.get(key, parameter.default)):
                raise Conflict("Interaction output changed an assay setting")
        if (settings.get("population_names") != list(options.get("population_names") or ("Population A", "Population B"))
                or result.get("provenance") != options.get("provenance", {})):
            raise Conflict("Interaction output changed population or source provenance")
        observed = {(n["frame"], n["cell_id"]): n for n in nodes}
        grouped, by_frame = {}, {f: {"A": [], "B": []} for f in range(len(masks))}
        for n in nodes:
            grouped.setdefault(n["cell_id"], []).append(n)
            by_frame[n["frame"]][n["population"]].append(n["cell_id"])
        cells = [dict(id=cell, population=ns[0]["population"], track=ns[0]["track"],
                      frames=sorted(n["frame"] for n in ns), source_frames=sorted(n["source_frame"] for n in ns))
                 for cell, ns in sorted(grouped.items())]
        if result["cells"] != cells:
            raise ValueError("Interaction cell histories do not match the observed identities")
        pairs = {(f, a, b) for f, groups in by_frame.items() for a in groups["A"] for b in groups["B"]}
        actual = [(r.get("frame"), r.get("cell_a"), r.get("cell_b")) for r in result["measurements"]]
        if len(set(actual)) != len(actual) or set(actual) != pairs:
            raise ValueError("Interaction measurements must cover each observed pair exactly once")
        targets = [(r.get("frame"), r.get("cell_b")) for r in result["target_measurements"]]
        if len(set(targets)) != len(targets) or set(targets) != {(n["frame"], n["cell_id"]) for n in nodes if n["population"] == "B"}:
            raise ValueError("Target signals must cover each observed target exactly once")
        for row in [*result["measurements"], *result["target_measurements"]]:
            f = row.get("frame")
            if type(f) is not int or not 0 <= f < len(masks) or row.get("source_frame") != frames[f] or row.get("time_s") != times[f]:
                raise ValueError("Interaction measurements have invalid source coordinates")
            if (f, row.get("cell_b")) not in observed:
                raise ValueError("Interaction measurements reference an unobserved target")
            if "distance" in row:
                _number(row["distance"], "pair distance")
                if row.get("distance_units") != units:
                    raise ValueError("Interaction measurement distance units changed")
        if len({e["id"] for e in result["episodes"]}) != len(result["episodes"]):
            raise ValueError("Contact proposal IDs must be distinct")
        for event in result["episodes"]:
            checked = dict(event)
            _interval(result, checked)
            if any(event.get(key) != checked[key] for key in ("track_a", "track_b")):
                raise ValueError("Contact proposal track IDs differ from the observed partners")
            if (event.get("contact") != "unreviewed" or event.get("origin") != "automatic"
                    or event.get("outcome") != ("unreviewed" if settings["outcomes"] else None)
                    or event.get("death_id") is not None or event.get("attribution") != ("unresolved" if settings["outcomes"] else None)):
                raise ValueError("Automatic contact proposals cannot contain reviewed outcomes")


def completion(directory):
    """Return a verified completion, or None if no completed attempt exists."""
    directory = Path(directory).absolute()
    path = safe_path(directory, "completion.json")
    if not path.exists():
        return None
    spec = task_spec(directory)
    record = read_json(path)
    if record.get("task_id") != spec["id"] or record.get("spec_hash") != digest(spec):
        raise Conflict("Completed output belongs to another input revision")
    if not record.get("files") or record.get("state") != "completed":
        raise ValueError("Invalid worker completion record")
    for item in record["files"].values():
        output = safe_path(directory, item["path"], must_exist=True)
        if sha256(output) != item["sha256"]:
            raise Conflict("Completed worker output checksum does not match")
        if output.suffix == ".npy":
            np.load(output, mmap_mode="r", allow_pickle=False)
        elif output.suffix == ".json":
            digest(read_json(output))
        else:
            raise ValueError("Unexpected output type")
    try:
        _validate_outputs(directory, spec, record)
    except (KeyError, TypeError, IndexError) as exc:
        raise ValueError("Malformed worker output records") from exc
    return record


def run(directory):
    """Run one immutable task, reusing a verified result and preserving failed attempts."""
    root = Path(directory).absolute()
    safe_path(root, "task.json", must_exist=True)
    with lock(safe_path(root, ".worker.lock"), blocking=False):
        if finished := completion(root):
            return finished
        checked = preflight(root)
        spec = task_spec(root)
        spec_hash = digest(spec)
        attempt = safe_path(root, "attempts/" + uuid.uuid4().hex)
        attempt.mkdir(parents=True)
        report = dict(checked, spec_hash=spec_hash, state="running", started_utc=now(),
                      attempt=attempt.relative_to(root).as_posix(), completed=0, total=1)

        def checkpoint(completed=0, total=1):
            if safe_path(root, "cancel.request").exists():
                raise InterruptedError("Cancellation requested; stopped at a safe stage boundary")
            report.update(completed=completed, total=total, updated_utc=now())
            atomic_json(safe_path(root, "state.json"), report)

        try:
            checkpoint()
            values = input_arrays(root, spec)
            options = dict(spec.get("options", {}))
            stage = spec["stage"]
            outputs = {}
            if stage == "segmentation":
                from .preprocessing import Pipeline
                from .segmentation import model_provenance, segment
                images = values["images"]
                method = options.pop("method", "watershed")
                params = options.pop("params", {})
                pipeline = Pipeline(options.pop("steps", []))
                scope = options.pop("scope", "frame")
                if options or scope not in ("frame", "series"):
                    raise ValueError("Unknown segmentation option or normalisation scope")
                if scope == "series":
                    pipeline = pipeline.fit(iter(images))
                labels = np.lib.format.open_memmap(attempt / "masks.npy", mode="w+", dtype="<u4", shape=images.shape)
                processed = np.lib.format.open_memmap(attempt / "processed.npy", mode="w+",
                                                     dtype=np.float32 if pipeline.steps else images.dtype, shape=images.shape)
                for frame, plane in enumerate(images):
                    checkpoint(frame, len(images))
                    processed[frame] = pipeline.apply(plane) if pipeline.steps else plane
                    if method == "manual":
                        labels[frame] = 0
                    elif method == "import":
                        labels[frame] = values["masks"][frame]
                    else:
                        labels[frame] = segment(processed[frame], method=method, **params)
                labels.flush()
                processed.flush()
                del labels
                del processed
                outputs["masks"] = "masks.npy"
                outputs["processed"] = "processed.npy"
                model_record = model_provenance(method, model=params.get("model"), device=params.get("device", "auto")) if method not in ("manual", "import") else None
                atomic_json(attempt / "result.json", dict(method=method, params=params, fitted_steps=pipeline.steps,
                                                           scope=scope, source=spec.get("metadata", {}), versions=checked["versions"],
                                                           model_provenance=model_record))
            elif stage == "tracking":
                from .tracking import track
                candidates = [v for k, v in sorted(values.items()) if k == "masks" or k.startswith("candidate_")]
                if options.get("output_dir") is not None:
                    raise ValueError("Worker tracking output directories are managed inside the task")
                options["output_dir"] = str(attempt / "tracking")
                result = track(candidates, **options)
                np.save(attempt / "masks.npy", result.pop("masks"), allow_pickle=False)
                outputs["masks"] = "masks.npy"
                atomic_json(attempt / "result.json", _json(result))
            else:
                from .interactions import detect
                result = detect(values["masks"], values["nodes"],
                                fluorescence=values.get("fluorescence"), reporter=values.get("reporter"), **options)
                atomic_json(attempt / "result.json", _json(result))
            checkpoint(1, 1)
            if digest(task_spec(root)) != spec_hash:
                raise Conflict("Task changed during processing; result will not replace newer work")
            outputs["result"] = "result.json"
            files = {name: dict(path=(attempt / filename).relative_to(root).as_posix(), sha256=sha256(attempt / filename))
                     for name, filename in outputs.items()}
            report.update(state="completed", finished_utc=now(), files=files)
            atomic_json(attempt / "record.json", report)
            atomic_json(safe_path(root, "completion.json"), report)
            atomic_json(safe_path(root, "state.json"), report)
            return report
        except BaseException as exc:
            report.update(state="cancelled" if isinstance(exc, (InterruptedError, KeyboardInterrupt)) else "failed",
                          error=f"{type(exc).__name__}: {exc}", finished_utc=now())
            atomic_json(attempt / "record.json", report)
            atomic_json(safe_path(root, "state.json"), report)
            raise


def _batch_manifest(path):
    path = Path(path).absolute()
    data = read_json(safe_path(path.parent, path.name, must_exist=True))
    if data.get("schema_version") != SCHEMA or not isinstance(data.get("tasks"), list) or not data["tasks"]:
        raise ValueError("Invalid worker batch manifest")
    tasks = []
    for task in data["tasks"]:
        task_path = Path(task)
        if not task_path.is_absolute():
            task_path = safe_path(path.parent, task)
        task_spec(task_path, verify=False)
        tasks.append(task_path)
    if type(data.get("concurrency", 1)) is not int or not 1 <= data.get("concurrency", 1) <= 128:
        raise ValueError("Worker concurrency must be between 1 and 128")
    return path, data, tasks


def batch(path):
    path, data, tasks = _batch_manifest(path)
    root = path.parent
    with lock(safe_path(root, ".batch.lock"), blocking=False):
        state = dict(state="running", started_utc=now(), task_count=len(tasks))
        atomic_json(safe_path(root, "batch-state.json"), state)

        def one(task):
            try:
                if safe_path(root, "cancel.request").exists():
                    return "cancelled"
                if completion(task):
                    return "completed"
                with (task / "worker.log").open("ab") as log:
                    process = subprocess.Popen([sys.executable, "-m", "cytotoxicvision.worker", str(task)],
                                               stdout=log, stderr=subprocess.STDOUT)
                    while process.poll() is None:
                        if safe_path(root, "cancel.request").exists():
                            safe_path(task, "cancel.request").touch()
                        time.sleep(.2)
                    if process.returncode:
                        record = read_json(task / "state.json") if (task / "state.json").is_file() else {}
                        return record.get("state", "failed")
                return "completed" if completion(task) else "failed"
            except (OSError, ValueError, RuntimeError) as exc:
                atomic_json(safe_path(task, "state.json"), dict(state="failed", error=str(exc), updated_utc=now()))
                return "failed"

        with ThreadPoolExecutor(max_workers=data.get("concurrency", 1)) as pool:
            states = list(pool.map(one, tasks))
        final = "completed" if all(s == "completed" for s in states) else "cancelled" if "cancelled" in states else "failed"
        state.update(state=final, finished_utc=now(), task_states=states)
        atomic_json(safe_path(root, "batch-state.json"), state)
        return state


def _windows_process_alive(pid):
    import ctypes
    api = ctypes.WinDLL('kernel32', use_last_error=True)
    api.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    api.OpenProcess.restype = ctypes.c_void_p
    api.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    api.GetExitCodeProcess.restype = ctypes.c_int
    api.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = api.OpenProcess(0x1000, False, pid)
    if not handle:
        return False if ctypes.get_last_error() == 87 else None
    try:
        code = ctypes.c_ulong()
        return code.value == 259 if api.GetExitCodeProcess(handle, ctypes.byref(code)) else None
    finally:
        api.CloseHandle(handle)


def _process_alive(pid):
    if type(pid) is not int or not 0 < pid < 2**32:
        return None
    if sys.platform == 'win32':
        return _windows_process_alive(pid)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except OSError:
        return None


def _detach_options():
    if sys.platform == 'win32':
        return dict(creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
    return dict(start_new_session=True)


def inspect_batch(path):
    path, data, tasks = _batch_manifest(path)
    result = {"state": "planned", "tasks": []}
    if safe_path(path.parent, "batch-state.json").exists():
        result.update(read_json(path.parent / "batch-state.json"))
    elif safe_path(path.parent, "launch.json").exists():
        launch = read_json(path.parent / "launch.json")
        result["state"] = launch.get("state", "unknown")
        if result["state"] == "submitted":
            alive = _process_alive(launch.get('pid'))
            if alive is False:
                result.update(state="failed", error="Worker launcher exited before starting the batch")
            elif alive is None:
                result["state"] = "unknown"
    for task in tasks:
        record = {"task_id": task_spec(task, verify=False)["id"], "state": "planned"}
        if (task / "state.json").exists():
            record.update(read_json(safe_path(task, "state.json", must_exist=True)))
        logfile = safe_path(task, "worker.log")
        if logfile.is_file():
            with logfile.open("rb") as handle:
                handle.seek(max(0, logfile.stat().st_size - 16000))
                record["log_tail"] = handle.read().decode("utf-8", errors="replace")
        try:
            finished = completion(task)
        except (OSError, ValueError, RuntimeError) as exc:
            finished = None
            record.update(state="failed", error=str(exc))
        if finished:
            record.update(finished)
        elif record.get("state") == "running":
            try:
                with lock(safe_path(task, ".worker.lock"), blocking=False):
                    # The worker may have committed its result after the first
                    # snapshot and released the lock before this inspection.
                    finished = completion(task)
                    if finished:
                        record.update(finished)
                    else:
                        record.update(read_json(safe_path(task, "state.json", must_exist=True)))
                        if record.get("state") == "running":
                            record.update(state="failed", error="Worker stopped before completing its output")
                            atomic_json(safe_path(task, "state.json"), record)
            except sqlite3.OperationalError:
                pass
            except (OSError, ValueError, RuntimeError) as exc:
                record.update(state="failed", error=str(exc))
        result["tasks"].append(record)
    if result["state"] == "running":
        try:
            with lock(safe_path(path.parent, ".batch.lock"), blocking=False):
                # Read again under the lock: a final cancelled/completed state
                # can replace the earlier running snapshot while we inspect tasks.
                result.update(read_json(safe_path(path.parent, "batch-state.json", must_exist=True)))
                if result["state"] == "running" and not any(r["state"] == "running" for r in result["tasks"]):
                    result["state"] = "failed"
        except sqlite3.OperationalError:
            pass
    if result["state"] == "completed" and any(r["state"] == "failed" for r in result["tasks"]):
        result["state"] = "running" if any(r["state"] in ("running", "submitted") for r in result["tasks"]) else "failed"
    return result


def launch_batch(path):
    path, _, _ = _batch_manifest(path)
    root = path.parent
    with lock(safe_path(root, ".launch.lock")):
        receipt_path = safe_path(root, "launch.json")
        if receipt_path.exists():
            return read_json(receipt_path)
        receipt = dict(state="submitting", created_utc=now())
        atomic_json(receipt_path, receipt)
        with safe_path(root, "batch.log").open("ab") as log:
            try:
                process = subprocess.Popen([sys.executable, "-m", "cytotoxicvision.worker", "--batch", str(path)],
                                           stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                           **_detach_options())
            except OSError as exc:
                receipt.update(state="failed", error=str(exc))
                atomic_json(receipt_path, receipt)
                raise
        receipt.update(state="submitted", pid=process.pid)
        atomic_json(receipt_path, receipt)
        return receipt


def put_file(root, relative, expected, source):
    if not re.fullmatch(r"[a-f0-9]{64}", expected):
        raise ValueError("A transfer requires the source checksum")
    path = safe_path(root, relative)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if sha256(path) != expected:
            raise Conflict("Remote destination already contains different data")
        return dict(path=relative, sha256=expected, reused=True)
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".partial")
    try:
        with temporary.open("xb") as target:
            shutil.copyfileobj(source, target, length=1024 * 1024)
        if sha256(temporary) != expected:
            raise Conflict("Transferred data checksum does not match")
        if path.exists():
            raise Conflict("Transfer destination was created by another job")
        temporary.rename(path)
    finally:
        temporary.unlink(missing_ok=True)
    return dict(path=relative, sha256=expected, reused=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--preflight", metavar="TASK")
    group.add_argument("--capabilities", action='store_true')
    group.add_argument("--prepare-cache", metavar='DIRECTORY')
    group.add_argument("--check-directory", metavar='DIRECTORY')
    group.add_argument("--batch", metavar="MANIFEST")
    group.add_argument("--launch-batch", metavar="MANIFEST")
    group.add_argument("--inspect", metavar="MANIFEST")
    group.add_argument("--array", metavar="MANIFEST")
    group.add_argument("--cancel", metavar="MANIFEST")
    group.add_argument("--put", nargs=3, metavar=("ROOT", "RELATIVE", "SHA256"))
    group.add_argument("--get", nargs=2, metavar=("ROOT", "RELATIVE"))
    group.add_argument("--copy", nargs=5, metavar=("ROOT", "RELATIVE", "DATA_ROOT", "SOURCE", "SHA256"))
    parser.add_argument("--slot", type=int)
    parser.add_argument("--defer-device-check", action='store_true')
    args = parser.parse_args(argv)
    try:
        if args.get:
            with safe_path(*args.get, must_exist=True).open("rb") as source:
                shutil.copyfileobj(source, sys.stdout.buffer)
            return 0
        if args.copy:
            root, relative, data_root, source, expected = args.copy
            source_path = Path(source)
            if not source_path.is_absolute() or not source_path.is_relative_to(data_root):
                raise ValueError("Remote input must remain inside the selected data root")
            path = safe_path(data_root, source_path.relative_to(data_root).as_posix(), must_exist=True)
            with path.open("rb") as stream:
                result = put_file(root, relative, expected, stream)
        elif args.put:
            result = put_file(*args.put, sys.stdin.buffer)
        elif args.capabilities:
            request = sys.stdin.read(1024*1024+1)
            if len(request)>1024*1024:
                raise ValueError('Worker capability request is too large')
            with contextlib.redirect_stdout(sys.stderr):
                result = capabilities(json.loads(request))
        elif args.prepare_cache:
            result = prepare_cache(args.prepare_cache)
        elif args.check_directory:
            result = dict(directory=args.check_directory, free_bytes=_directory_ready(args.check_directory))
        elif args.preflight:
            with contextlib.redirect_stdout(sys.stderr):
                result = preflight(args.preflight, defer_device_check=args.defer_device_check)
        elif args.batch:
            result = batch(args.batch)
        elif args.launch_batch:
            result = launch_batch(args.launch_batch)
        elif args.inspect:
            result = inspect_batch(args.inspect)
        elif args.array:
            _, _, tasks = _batch_manifest(args.array)
            if args.slot is None or not 1 <= args.slot <= len(tasks):
                raise ValueError("Array slot must be a one-based index in this manifest")
            result = run(tasks[args.slot - 1])
        elif args.cancel:
            path, _, tasks = _batch_manifest(args.cancel)
            safe_path(path.parent, "cancel.request").touch()
            for task in tasks:
                safe_path(task, "cancel.request").touch()
            result = dict(state="cancelling")
        elif args.directory:
            result = run(args.directory)
        else:
            parser.error("Specify a task directory or worker action")
        print(json.dumps(result, allow_nan=False))
        return 0
    except Exception as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
