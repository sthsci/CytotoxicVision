"""Link reviewed 2D detections and review identities without changing their pixels."""
from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

import numpy as np


def _version(name):
    try:
        return version(name)
    except PackageNotFoundError:
        return None


def _fiji(path=None):
    value = path or os.environ.get("FIJI_APP")
    root = Path(value).expanduser() if value else Path("/Applications/Fiji.app")
    if not root.is_dir() or len(list((root / "jars").glob("TrackMate-[0-9]*.jar"))) != 1:
        raise ImportError("Select a Fiji application folder containing TrackMate, or set FIJI_APP on this worker")
    return root.resolve()


def backend_info():
    """Report installation only; a smoke test is required to verify each backend."""
    result = {name: {"available": bool(v := _version(name)), "version": v,
                     "extra": "tracking" if name != "ultrack" else "ultrack"}
              for name in ("btrack", "trackpy", "ultrack")}
    try:
        fiji = _fiji()
        trackmate = next((fiji / "jars").glob("TrackMate-[0-9]*.jar")).stem.removeprefix("TrackMate-")
    except ImportError:
        trackmate = None
    result["trackmate"] = {"available": trackmate is not None, "version": trackmate, "extra": "Fiji"}
    if result["ultrack"]["version"] and not result["ultrack"]["version"].startswith("0.7."):
        result["ultrack"].update(available=False, reason="Use the versioned Ultrack 0.7.x worker")
    result["nearest"] = {"available": True, "version": None, "extra": None,
                         "name": "Nearest-distance baseline"}
    return result


def _integer(value, name, minimum=0):
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, np.integer)) or value < minimum:
        raise ValueError(f"{name} must be an integer of at least {minimum}")
    return int(value)


def _positive(value, name):
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, float, np.number)) or not np.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a finite positive number")
    return float(value)


def _labels(value):
    a = np.asarray(value)
    if a.ndim != 3 or any(s == 0 for s in a.shape) or a.dtype.kind not in "ui":
        raise ValueError("Each candidate must be a non-empty TYX integer instance-label stack")
    if np.any(a < 0) or np.any(a > np.iinfo(np.uint32).max):
        raise ValueError("Labels must fit unsigned 32-bit integers; zero is background")
    return a


def _candidates(candidates, metadata):
    arrays = [_labels(a) for a in candidates]
    if not arrays or any(a.shape != arrays[0].shape for a in arrays):
        raise ValueError("Select at least one candidate, with matching time and spatial dimensions")
    if metadata is not None:
        if len(metadata) != len(arrays) or any(not isinstance(m, dict) for m in metadata):
            raise ValueError("Provide one provenance record per candidate")
    if len(arrays) > 1:
        keys = ("source_id", "population", "frames", "pixel_size", "z")
        if metadata is None or any(any(k not in m for k in keys) for m in metadata):
            raise ValueError("Multiple candidates require source_id, population, frames, pixel_size and z provenance")
        if any(any(not isinstance(m[k], str) or not m[k].strip() for k in ("source_id", "population")) for m in metadata):
            raise ValueError("Candidate source_id and population must be non-empty identities")
        for key in (*keys, "field", "alignment"):
            values = [m.get(key) for m in metadata]
            if any(v != values[0] for v in values[1:]):
                raise ValueError(f"Candidate {key} differs; populations and acquisition grids cannot be combined")
        frames = metadata[0]["frames"]
        if (not isinstance(frames, list) or len(frames) != arrays[0].shape[0]
                or any(type(f) is not int or f < 0 for f in frames) or frames != sorted(set(frames))):
            raise ValueError("Candidate frames must identify each original acquisition frame in order")
        spacing = metadata[0]["pixel_size"]
        if spacing is not None:
            spacing = spacing if isinstance(spacing, (tuple, list)) else [spacing, spacing]
            if len(spacing) != 2:
                raise ValueError("Candidate pixel_size must be a scalar or YX spacing pair")
            for size in spacing:
                _positive(size, "pixel_size")
    unique, hashes, original = [], [], []
    for a in arrays:
        # Use canonical uint32 content so duplicate labels with different dtypes agree.
        h = sha256()
        for plane in a:
            h.update(np.asarray(plane, dtype="<u4").tobytes())
        fingerprint = h.hexdigest()
        if fingerprint not in hashes:
            hashes.append(fingerprint)
            unique.append(a)
        original.append(hashes.index(fingerprint))
    return unique, {"sha256": hashes, "input_to_unique": original,
                    "input_count": len(arrays), "unique_count": len(unique),
                    "metadata": deepcopy(metadata)}


def detections(masks):
    """Measure frame-local labels; no intensity normalisation or identity inference."""
    nodes = []
    for frame, plane in enumerate(_labels(masks)):
        y, x = np.nonzero(plane)
        labels, inverse = np.unique(plane[y, x], return_inverse=True)
        count = np.bincount(inverse)
        sum_x, sum_y = np.bincount(inverse, weights=x), np.bincount(inverse, weights=y)
        for i, label in enumerate(labels):
            nodes.append(dict(frame=frame, label=int(label), x=float(sum_x[i] / count[i]),
                              y=float(sum_y[i] / count[i]), area=int(count[i]), parent=None,
                              review_status="unreviewed"))
    return nodes


def validate_nodes(nodes, masks=None):
    """Reject duplicate identities, invalid lineage and fabricated detections."""
    detections_seen, identities, grouped = set(), set(), defaultdict(list)
    for node in nodes:
        if not isinstance(node, dict):
            raise ValueError("Each detection must be a record")
        frame = _integer(node.get("frame"), "frame")
        label = _integer(node.get("label"), "label", 1)
        track = _integer(node.get("track"), "track", 1)
        if max(label, track) > np.iinfo(np.uint32).max:
            raise ValueError("Labels and track identities must fit unsigned 32-bit integers")
        if (frame, label) in detections_seen or (frame, track) in identities:
            raise ValueError("A detection or track identity occurs twice in the same frame")
        if any(not isinstance(node.get(k), (int, float, np.number)) or not np.isfinite(node[k]) for k in ("x", "y")):
            raise ValueError("Detection centroids must be finite")
        detections_seen.add((frame, label))
        identities.add((frame, track))
        grouped[track].append(node)
    children = defaultdict(list)
    for track, group in grouped.items():
        parents = {n.get("parent") for n in group}
        if len(parents) != 1:
            raise ValueError("A trajectory must have one consistent parent identity")
        parent = next(iter(parents))
        if parent is not None:
            _integer(parent, "parent", 1)
            if parent == track or parent not in grouped:
                raise ValueError("A parent must be a different existing track")
            if max(n["frame"] for n in grouped[parent]) >= min(n["frame"] for n in group):
                raise ValueError("A parent must end before its daughter trajectory begins")
            children[parent].append(track)
    if any(len(ids) > 2 for ids in children.values()):
        raise ValueError("A division may have at most two daughter trajectories")
    if masks is not None:
        expected = {(n["frame"], n["label"]) for n in detections(masks)}
        if detections_seen != expected:
            raise ValueError("Tracks must account for every supplied detection, without inventing masks")
    return nodes


def track_labels(masks, nodes):
    """Create a separate track-label stack while preserving the instance masks."""
    a = _labels(masks)
    validate_nodes(nodes, a)
    result = np.zeros(a.shape, np.uint32)
    for node in nodes:
        result[node["frame"]][a[node["frame"]] == node["label"]] = node["track"]
    return result


def _from_edges(nodes, edges, branching=()):
    incoming, outgoing = {}, defaultdict(list)
    for source, target in edges:
        source, target = int(source), int(target)
        if not (0 <= source < len(nodes) and 0 <= target < len(nodes)) or nodes[source]["frame"] >= nodes[target]["frame"]:
            raise ValueError("Tracker returned an invalid temporal link")
        if target in incoming:
            raise ValueError("Tracker returned a merge or duplicate incoming link")
        incoming[target] = source
        outgoing[source].append(target)
        if len(outgoing[source]) > 2:
            raise ValueError("Tracker returned more than two daughters")
    result = deepcopy(nodes)
    next_track = 1
    for i in sorted(range(len(nodes)), key=lambda i: (nodes[i]["frame"], nodes[i]["label"])):
        source = incoming.get(i)
        if source is None or len(outgoing[source]) > 1 or source in branching:
            result[i]["track"] = next_track
            result[i]["parent"] = None if source is None else result[source]["track"]
            next_track += 1
        else:
            result[i]["track"] = result[source]["track"]
            result[i]["parent"] = result[source]["parent"]
    return result


def _nearest(nodes, max_distance, memory):
    # shortcut: greedy distance assignment is a diagnostic baseline, not a motion model.
    result, last, next_track = deepcopy(nodes), {}, 1
    for frame in sorted({n["frame"] for n in nodes}):
        current = [i for i, n in enumerate(result) if n["frame"] == frame]
        eligible = {t: n for t, n in last.items() if frame - n["frame"] <= memory + 1}
        pairs = sorted((math.hypot(result[i]["x"] - n["x"], result[i]["y"] - n["y"]), i, t)
                       for i in current for t, n in eligible.items())
        used, assigned = set(), set()
        for distance, i, t in pairs:
            if distance <= max_distance and i not in assigned and t not in used:
                result[i]["track"] = t
                used.add(t)
                assigned.add(i)
        for i in current:
            if i not in assigned:
                result[i]["track"] = next_track
                next_track += 1
            last[result[i]["track"]] = result[i]
    return result


def _btrack(nodes, shape, max_distance, memory, divisions):
    try:
        import btrack
        from btrack.models import HypothesisModel, MotionModel
    except ImportError as exc:
        raise ImportError("Install cytotoxicvision[tracking] in this worker for BayesianTracker (btrack)") from exc
    if not nodes:
        return [], {"status": "EMPTY"}
    if len({n["frame"] for n in nodes}) == 1:
        return _from_edges(nodes, []), {"status": "NO_TEMPORAL_LINKS"}
    transition = np.eye(6)
    transition[:3, 3:] = np.eye(3)
    observation = np.zeros((3, 6))
    observation[:, :3] = np.eye(3)
    motion = MotionModel(name="constant_velocity", measurements=3, states=6,
                         A=transition, H=observation, P=np.eye(6) * max_distance ** 2,
                         R=np.eye(3), G=np.array([[.5, .5, .5, 1, 1, 1]]) * max_distance / 3,
                         max_lost=memory + 1, accuracy=7.5, prob_not_assign=.1)
    hypothesis = HypothesisModel(name="reviewed_detections", hypotheses=["P_init", "P_term", "P_link"] + (["P_branch"] if divisions else []),
                                lambda_time=5, lambda_dist=5, lambda_link=10, lambda_branch=50,
                                eta=1e-10, theta_dist=max_distance, theta_time=memory + 1,
                                dist_thresh=max_distance, time_thresh=memory + 1, apop_thresh=5,
                                segmentation_miss_rate=.1, apoptosis_rate=.001, relax=True)
    objects = [btrack.btypes.PyTrackObject.from_dict({"t": n["frame"], "x": n["x"], "y": n["y"], "z": 0}) for n in nodes]
    with btrack.BayesianTracker(verbose=False) as tracker:
        tracker.configure({"motion_model": motion, "hypothesis_model": hypothesis,
                           "max_search_radius": max_distance, "tracking_updates": ["MOTION"],
                           "update_method": btrack.constants.BayesianUpdates.EXACT})
        tracker.append(objects)
        tracker.volume = ((0, shape[2]), (0, shape[1]), (-1, 1))
        tracker.track()
        if not tracker.optimise():
            raise RuntimeError("BayesianTracker optimisation failed; approved masks remain unchanged")
        paths = {t.ID: [int(ref) for ref in t.refs if ref >= 0] for t in tracker.tracks}
        edges = []
        for t in tracker.tracks:
            refs = paths[t.ID]
            edges.extend(zip(refs, refs[1:]))
            if divisions and t.parent != t.ID and t.parent in paths and refs and paths[t.parent]:
                edges.append((paths[t.parent][-1], refs[0]))
        seen = [i for values in paths.values() for i in values]
        if sorted(seen) != list(range(len(nodes))):
            raise RuntimeError("BayesianTracker omitted or duplicated an approved detection")
    branching = {a for a, count in Counter(a for a, _ in edges).items() if count > 1}
    excluded = {(a, b) for a, b in edges if nodes[b]["frame"] - nodes[a]["frame"] > memory + 1}
    # btrack's global optimiser can reconnect beyond max_lost; enforce the requested gap.
    edges = [edge for edge in edges if edge not in excluded]
    return _from_edges(nodes, edges, branching), {"status": "COMPLETED", "motion": "constant velocity",
                                                "coordinate_units": "pixels", "excluded_gap_links": len(excluded)}


def _trackpy(nodes, max_distance, memory):
    try:
        import pandas as pd
        import trackpy
    except ImportError as exc:
        raise ImportError("Install cytotoxicvision[tracking] in this worker for Trackpy") from exc
    if not nodes:
        return []
    data = pd.DataFrame(nodes)
    data["_detection"] = np.arange(len(nodes))
    linked = trackpy.link_df(data, search_range=max_distance, memory=memory,
                            pos_columns=["y", "x"], t_column="frame")
    result = deepcopy(nodes)
    for row in linked.to_dict("records"):
        result[int(row["_detection"])]["track"] = int(row["particle"]) + 1
    return result


_TRACKMATE_SCRIPT = r'''
import groovy.json.JsonSlurper
import groovy.json.JsonOutput
import fiji.plugin.trackmate.Model
import fiji.plugin.trackmate.Settings
import fiji.plugin.trackmate.Spot
import fiji.plugin.trackmate.SpotCollection
import fiji.plugin.trackmate.TrackMate
import fiji.plugin.trackmate.tracking.jaqaman.SparseLAPTrackerFactory
def spec = new JsonSlurper().parse(new File(args[0]))
def spots = new SpotCollection()
spec.nodes.eachWithIndex { n, index ->
    def spot = new Spot(n.x as double, n.y as double, 0d, Math.sqrt(n.area / Math.PI), 1d)
    spot.putFeature('CV_INDEX', index as double)
    spot.putFeature(Spot.POSITION_T, n.frame as double)
    spots.add(spot, n.frame as int)
}
def model = new Model()
model.setSpots(spots, false)
def settings = new Settings()
settings.trackerFactory = new SparseLAPTrackerFactory()
settings.trackerSettings = settings.trackerFactory.getDefaultSettings()
settings.trackerSettings['LINKING_MAX_DISTANCE'] = spec.max_distance as double
settings.trackerSettings['ALLOW_GAP_CLOSING'] = spec.memory > 0
settings.trackerSettings['GAP_CLOSING_MAX_DISTANCE'] = spec.max_distance as double
settings.trackerSettings['MAX_FRAME_GAP'] = (spec.memory + 1) as int
settings.trackerSettings['ALLOW_TRACK_SPLITTING'] = spec.divisions as boolean
settings.trackerSettings['SPLITTING_MAX_DISTANCE'] = spec.max_distance as double
settings.trackerSettings['ALLOW_TRACK_MERGING'] = false
def tracker = new TrackMate(model, settings)
if (!tracker.execTracking()) throw new IllegalStateException(tracker.getErrorMessage())
def tm = model.getTrackModel()
def edges = tm.edgeSet().collect { edge ->
    def a = tm.getEdgeSource(edge)
    def b = tm.getEdgeTarget(edge)
    if (a.getFeature(Spot.FRAME) > b.getFeature(Spot.FRAME)) { def swap = a; a = b; b = swap }
    [a.getFeature('CV_INDEX') as int, b.getFeature('CV_INDEX') as int]
}
new File(args[1]).text = JsonOutput.toJson([edges: edges, version: TrackMate.PLUGIN_NAME_STR])
'''


def _trackmate(nodes, max_distance, memory, divisions, fiji=None, java=None, timeout=300):
    root = _fiji(fiji)
    if java is None:
        bundled = sorted((root / "java").glob("**/bin/java"))
        java = str(bundled[0]) if bundled else shutil.which("java")
    if not java or not Path(java).is_file():
        raise ImportError("Install a compatible Java runtime for the selected Fiji application")
    jars = sorted((root / "jars").glob("*.jar")) + sorted((root / "plugins").glob("*.jar"))
    with TemporaryDirectory(prefix="cytotoxicvision-trackmate-") as directory:
        folder = Path(directory)
        (folder / "track.groovy").write_text(_TRACKMATE_SCRIPT, encoding="utf-8")
        (folder / "input.json").write_text(json.dumps(dict(nodes=nodes, max_distance=max_distance,
                                                         memory=memory, divisions=divisions)), encoding="utf-8")
        command = [str(java), "-Djava.awt.headless=true", "-cp", os.pathsep.join(map(str, jars)),
                   "groovy.ui.GroovyMain", str(folder / "track.groovy"), str(folder / "input.json"), str(folder / "output.json")]
        try:
            process = subprocess.run(command, cwd=folder, capture_output=True, text=True,
                                     timeout=_positive(timeout, "TrackMate timeout"), check=False)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("TrackMate exceeded its time limit; approved masks remain unchanged") from exc
        except OSError as exc:
            raise RuntimeError("Cannot execute the configured Java runtime: " + str(exc.strerror)) from exc
        if process.returncode or not (folder / "output.json").is_file():
            raise RuntimeError("Headless Fiji TrackMate failed: " + (process.stderr or process.stdout)[-3000:])
        result = json.loads((folder / "output.json").read_text())
    edges = result["edges"]
    if any(nodes[b]["frame"] - nodes[a]["frame"] > memory + 1 for a, b in edges):
        raise RuntimeError("TrackMate returned a link beyond the requested missing-frame limit")
    version_name = next((root / "jars").glob("TrackMate-[0-9]*.jar")).stem.removeprefix("TrackMate-")
    return _from_edges(nodes, edges), version_name


def _ultrack(arrays, max_distance, divisions, preserve_masks, output_dir, options):
    try:
        from ultrack import MainConfig, add_new_node, link, segment, to_tracks_layer, tracks_to_zarr
        from ultrack.config.config import save_config
        from ultrack.core.database import Base, LinkDB, NodeDB, VarAnnotation
        from ultrack.core.solve.sqltracking import SQLTracking
        from ultrack.utils import labels_to_contours
        from sqlalchemy import create_engine, update, delete
        from sqlalchemy.orm import Session
    except ImportError as exc:
        raise ImportError("Install the isolated cytotoxicvision[ultrack] worker with a compatible CBC solver") from exc
    if not (_version("ultrack") or "").startswith("0.7."):
        raise ImportError("This constrained adapter requires Ultrack 0.7.x; use the versioned Ultrack worker")
    folder = Path(output_dir)
    if folder.is_symlink():
        raise ValueError("Ultrack output directory cannot be a symbolic link")
    if folder.exists() and any(folder.iterdir()):
        raise FileExistsError("Ultrack output directory must be empty; previous results are immutable")
    folder.mkdir(parents=True, exist_ok=True)
    shape = arrays[0].shape
    configuration = dict(data={"working_dir": folder, "n_workers": 1},
                         segmentation={"min_area": options.get("min_area", 1), "min_area_factor": 1.,
                                       "max_area": options.get("max_area", shape[1] * shape[2]), "n_workers": 1, "min_frontier": 0.},
                         linking={"max_distance": max_distance, "n_workers": 1, "max_neighbors": 5},
                         tracking={"solver_name": "CBC", "n_threads": 1,
                                   "solution_gap": options.get("solution_gap", .001),
                                   "time_limit": options.get("time_limit", 300),
                                   "appear_weight": -.1, "disappear_weight": -.1, "division_weight": -.1})
    cfg = MainConfig(**configuration)
    save_config(cfg, folder / "config.toml")
    original = detections(arrays[0])
    if not any(np.any(a) for a in arrays):
        return np.zeros(shape, np.uint32), [], {"status": "EMPTY"}, {"nodes": [], "links": []}
    engine = create_engine(cfg.data_config.database_path)
    lookup = {}
    if preserve_masks:
        Base.metadata.create_all(engine)
        cfg.data_config.metadata_add({"shape": list(shape)})
        for index, n in enumerate(original, 1):
            mask = arrays[0][n["frame"]] == n["label"]
            y, x = np.nonzero(mask)
            bbox = np.array([y.min(), x.min(), y.max() + 1, x.max() + 1])
            crop = mask[bbox[0]:bbox[2], bbox[1]:bbox[3]]
            add_new_node(cfg, n["frame"], crop, bbox=bbox, index=index, include_overlaps=False)
            lookup[index] = n
        with Session(engine) as db:
            db.execute(update(NodeDB).values(node_annot=VarAnnotation.REAL))
            db.execute(delete(LinkDB))
            db.commit()
    else:
        fg, contours = labels_to_contours(arrays, sigma=None,
                                          foreground_store_or_path=folder / "foreground.zarr",
                                          contours_store_or_path=folder / "contours.zarr")
        segment(fg, contours, cfg)
    with Session(engine) as db:
        node_ids = [int(i) for i, in db.query(NodeDB.id)]
        populated = {int(t) for t, in db.query(NodeDB.t).distinct()}
    if not node_ids:
        raise RuntimeError("Ultrack generated no candidate nodes; inspect its minimum and maximum area settings")
    # Ultrack 0.7 cannot link into an empty frame; skip those absent intervals.
    for t in sorted(populated):
        if t + 1 in populated:
            link(cfg, batch_index=t)
    tracker = SQLTracking(cfg)
    if tracker.num_batches == 0:
        # Ultrack 0.7 rounds a sole frame at index zero to zero batches.
        tracker.num_batches = 1
    tracker.construct_model(0)
    if preserve_masks:
        tracker.fix_annotations(0)
    if not divisions:
        tracker.solver.enforce_nodes_solution_value(node_ids, "division", False)
    tracker.solve()
    solver_model = tracker.solver._model
    status = solver_model.status.name
    gap = float(solver_model.gap)
    # CBC reports an undefined relative gap for a certified zero-objective optimum.
    if status != "OPTIMAL" and (status != "FEASIBLE" or not np.isfinite(gap) or gap > configuration["tracking"]["solution_gap"] + 1e-8):
        raise RuntimeError(f"Ultrack did not reach the required solution gap: {status}, gap={gap}")
    if any(edge.x > .5 for edge in tracker.solver._edges):
        tracker.add_solution(0)
    else:
        # Ultrack 0.7's exporter rejects valid isolated detections; save the solved nodes.
        selected_ids = [int(tracker.solver._backward_map[i])
                        for i, node in enumerate(tracker.solver._nodes) if node.x > .5]
        if not selected_ids:
            raise RuntimeError("Ultrack selected no detections; review the candidate boundaries and tracking costs")
        with Session(engine) as db:
            db.execute(update(NodeDB).where(NodeDB.id.in_(selected_ids)).values(selected=True, parent_id=-1))
            db.commit()
    frame, graph = to_tracks_layer(cfg, include_parents=True, include_node_ids=True)
    if preserve_masks:
        masks = np.array(arrays[0], dtype=np.uint32, copy=True)
        nodes = []
        for row in frame.to_dict("records"):
            node = deepcopy(lookup[int(row["id"])])
            node.update(track=int(row["track_id"]), parent=int(row["parent_track_id"]) if row["parent_track_id"] > 0 else None,
                        backend_node=int(row["id"]))
            nodes.append(node)
    else:
        selected = np.asarray(tracks_to_zarr(cfg, frame, folder / "selected.zarr"))
        masks = np.zeros(shape, np.uint32)
        nodes = []
        for t in range(shape[0]):
            subset = frame[frame.t == t].sort_values("track_id")
            for label, row in enumerate(subset.to_dict("records"), 1):
                pixels = selected[t] == int(row["track_id"])
                if not pixels.any():
                    raise RuntimeError("Ultrack exported a detection without its selected pixels")
                masks[t][pixels] = label
                y, x = np.nonzero(pixels)
                nodes.append(dict(frame=t, label=label, track=int(row["track_id"]),
                                  parent=int(row["parent_track_id"]) if row["parent_track_id"] > 0 else None,
                                  x=float(x.mean()), y=float(y.mean()), area=int(pixels.sum()),
                                  backend_node=int(row["id"]), review_status="unreviewed"))
    with Session(engine) as db:
        detection_graph = {"nodes": [dict(id=int(i), frame=int(t), x=float(x), y=float(y), area=int(area), selected=bool(selected))
                                      for i, t, x, y, area, selected in db.query(NodeDB.id, NodeDB.t, NodeDB.x, NodeDB.y, NodeDB.area, NodeDB.selected)],
                           "links": [dict(source=int(a), target=int(b), weight=float(w))
                                      for a, b, w in db.query(LinkDB.source_id, LinkDB.target_id, LinkDB.weight)],
                           "lineage": {str(k): list(map(int, v)) for k, v in graph.items()}}
    engine.dispose()
    return masks, nodes, {"status": status, "gap": gap if np.isfinite(gap) else None,
                          "objective": float(solver_model.objective_value), "scope": "whole movie"}, detection_graph


def quality(nodes, *, max_distance=30, short_length=3):
    """Return inspectable warnings, without silently deleting tracks or links."""
    grouped, frames, issues = defaultdict(list), defaultdict(list), []
    for n in nodes:
        grouped[n["track"]].append(n)
        frames[n["frame"]].append(n)
    for track, group in grouped.items():
        group.sort(key=lambda n: n["frame"])
        if len(group) < short_length:
            issues.append(dict(kind="short_fragment", track=track, frame=group[0]["frame"], observed_frames=len(group)))
        for a, b in zip(group, group[1:]):
            distance = math.hypot(b["x"] - a["x"], b["y"] - a["y"])
            if b["frame"] > a["frame"] + 1:
                issues.append(dict(kind="missing_detection", track=track, frame=b["frame"], missing_frames=b["frame"]-a["frame"]-1))
            if distance > max_distance:
                issues.append(dict(kind="large_jump", track=track, frame=b["frame"], distance_px=distance))
            if a.get("area") and b.get("area") and not .5 <= b["area"] / a["area"] <= 2:
                issues.append(dict(kind="area_change", track=track, frame=b["frame"], area_ratio=b["area"] / a["area"]))
    for frame, group in frames.items():
        locations = defaultdict(list)
        previous = frames.get(frame - 1, [])
        for n in group:
            locations[(round(n["x"], 4), round(n["y"], 4))].append(n["track"])
            prior = next((p for p in previous if p["track"] == n["track"]), None)
            if prior is not None:
                displacement = math.hypot(n["x"] - prior["x"], n["y"] - prior["y"])
                alternatives = [p["track"] for p in previous if p["track"] != n["track"]
                                and math.hypot(n["x"] - p["x"], n["y"] - p["y"]) <= min(max_distance, displacement * 1.2 + .5)]
                if alternatives:
                    issues.append(dict(kind="competing_link", track=n["track"], frame=frame,
                                       alternatives=alternatives, note="Similar-distance alternatives; inspect identity"))
        for ids in locations.values():
            if len(ids) > 1:
                issues.append(dict(kind="coincident_centroids", frame=frame, tracks=ids,
                                   note="Inspect overlapping shapes or a projection collision"))
    return issues


def track(candidates, method="btrack", *, max_distance=30, memory=0, divisions=False,
          candidate_metadata=None, preserve_masks=None, output_dir=None, **options):
    """Track one population; ``frame`` remains the local array index.

    Multiple aligned candidates are combined only by Ultrack. Pass original
    frame indices in candidate_metadata; these are retained in provenance.
    ``preserve_masks=True`` constrains Ultrack to the supplied approved objects.
    Set it to False to select boundaries jointly, including a one-candidate run.
    Distances and motion-model settings use image pixels, not elapsed seconds.
    """
    max_distance = _positive(max_distance, "max_distance")
    memory = _integer(memory, "memory")
    if type(divisions) is not bool:
        raise ValueError("divisions must be true or false for this population")
    arrays, provenance = _candidates([candidates] if isinstance(candidates, np.ndarray) else list(candidates), candidate_metadata)
    if method not in {"nearest", "btrack", "trackpy", "trackmate", "ultrack"}:
        raise ValueError("Choose btrack, trackpy, trackmate, ultrack or the nearest-distance baseline")
    preserve = provenance["input_count"] == 1 if preserve_masks is None else preserve_masks
    if type(preserve) is not bool or (preserve and len(arrays) > 1):
        raise ValueError("Preserving approved geometry requires exactly one distinct candidate")
    if method != "ultrack" and (len(arrays) != 1 or not preserve):
        raise ValueError("Only Ultrack combines candidate boundaries; select one approved candidate for this tracker")
    if divisions and method in {"nearest", "trackpy"}:
        raise ValueError("This tracker does not infer divisions; mark a division manually or select btrack, TrackMate or Ultrack")
    allowed = {"trackmate": {"fiji", "java", "timeout"}, "ultrack": {"min_area", "max_area", "solution_gap", "time_limit"}}.get(method, set())
    if options.keys() - allowed:
        raise ValueError(f"Unsupported {method} settings: {sorted(options.keys() - allowed)}")
    if method == "ultrack":
        minimum = _integer(options.get("min_area", 1), "min_area", 1)
        _integer(options.get("max_area", arrays[0].shape[1] * arrays[0].shape[2]), "max_area", minimum)
        _integer(options.get("time_limit", 300), "time_limit", 1)
        gap = options.get("solution_gap", .001)
        if type(gap) not in (int, float) or not np.isfinite(gap) or not 0 <= gap <= 1:
            raise ValueError("solution_gap must be a finite fraction between zero and one")
    masks = np.array(arrays[0], dtype=np.uint32, copy=True)
    nodes, solver, graph = detections(masks), {"status": "COMPLETED"}, None
    backend_version = _version(method)
    if method == "btrack":
        nodes, solver = _btrack(nodes, masks.shape, max_distance, memory, divisions)
    elif method == "trackpy":
        nodes = _trackpy(nodes, max_distance, memory)
    elif method == "trackmate":
        nodes, backend_version = _trackmate(nodes, max_distance, memory, divisions, **options)
    elif method == "nearest":
        nodes = _nearest(nodes, max_distance, memory)
    else:
        if memory:
            raise ValueError("Ultrack 0.7 links adjacent observations; use memory=0 and review missing intervals explicitly")
        if output_dir is None:
            with TemporaryDirectory(prefix="cytotoxicvision-ultrack-") as directory:
                masks, nodes, solver, graph = _ultrack(arrays, max_distance, divisions, preserve, directory, options)
        else:
            masks, nodes, solver, graph = _ultrack(arrays, max_distance, divisions, preserve, output_dir, options)
    validate_nodes(nodes, masks)
    if preserve and not np.array_equal(masks, arrays[0]):
        raise RuntimeError("Tracker changed approved mask pixels; result rejected")
    return dict(masks=masks, nodes=nodes, method=method, version=backend_version,
                geometry_preserved=preserve, candidates=provenance, solver=solver,
                detection_graph=graph, quality=quality(nodes, max_distance=max_distance),
                settings=dict(max_distance=max_distance, memory=memory, divisions=divisions,
                              **{k: str(v) if isinstance(v, Path) else v for k, v in options.items()}))


def edit_tracks(nodes, action, track, frame, other=None, **options):
    """Return a checked identity edit; the caller saves its immutable revision.

    Split/break starts a new identity at frame. Join/link joins complete,
    non-overlapping fragments. Swap exchanges identities from frame onwards.
    Division links one parent to two existing daughters supplied as other=[a,b].
    Reject marks the selected association for review without fabricating pixels.
    """
    validate_nodes(nodes)
    track, frame = _integer(track, "track", 1), _integer(frame, "frame")
    result = deepcopy(nodes)
    group = sorted((n for n in result if n["track"] == track), key=lambda n: n["frame"])
    if not group:
        raise ValueError("Choose an existing trajectory")
    if options:
        raise ValueError(f"Unsupported edit options: {sorted(options)}")
    next_id = max(n["track"] for n in result) + 1
    if action in {"split", "break"}:
        before, after = [n for n in group if n["frame"] < frame], [n for n in group if n["frame"] >= frame]
        if not before or not after:
            raise ValueError("Split at an observed point with detections on both sides")
        for n in after:
            n.update(track=next_id, parent=None, review_status="reviewed")
        for n in result:
            if n.get("parent") == track:
                n["parent"] = next_id
    elif action in {"join", "link"}:
        other = _integer(other, "other track", 1)
        later = [n for n in result if n["track"] == other]
        if not later or other == track or max(n["frame"] for n in group) >= min(n["frame"] for n in later):
            raise ValueError("Join an earlier track to a different later fragment without overlapping frames")
        if any(n.get("parent") == track for n in result) or later[0].get("parent") is not None:
            raise ValueError("Review the existing division before joining these fragments")
        if frame != min(n["frame"] for n in later):
            raise ValueError("Choose the first observed frame of the later fragment")
        for n in later:
            n.update(track=track, parent=group[0].get("parent"), review_status="reviewed")
        for n in result:
            if n.get("parent") == other:
                n["parent"] = track
    elif action == "swap":
        other = _integer(other, "other track", 1)
        second = [n for n in result if n["track"] == other]
        if not second or other == track or not any(n["frame"] >= frame for n in group) or not any(n["frame"] >= frame for n in second):
            raise ValueError("Choose two different trajectories continuing at or after the swap frame")
        if any(n.get("parent") in {track, other} for n in result):
            raise ValueError("Review daughter links before swapping a divided trajectory")
        parents = {track: group[0].get("parent"), other: second[0].get("parent")}
        for n in result:
            if n["track"] in {track, other} and n["frame"] >= frame:
                n["track"] = other if n["track"] == track else track
                n.update(parent=parents[n["track"]], review_status="reviewed")
    elif action == "division":
        if not isinstance(other, (list, tuple)) or len(other) != 2 or len(set(other)) != 2:
            raise ValueError("Select two distinct existing daughter trajectories")
        for child in other:
            _integer(child, "daughter", 1)
            daughter = [n for n in result if n["track"] == child]
            if child == track or not daughter or min(n["frame"] for n in daughter) != frame:
                raise ValueError("Both daughters must begin at the chosen division frame")
            if any(n.get("parent") not in {None, track} for n in daughter):
                raise ValueError("A daughter already has a different parent")
            for n in daughter:
                n.update(parent=track, review_status="reviewed")
    elif action == "reject":
        selected = [n for n in group if n["frame"] == frame]
        if not selected:
            raise ValueError("Choose an observed detection to reject its suggestion")
        selected[0]["suggestion_status"] = "rejected"
    else:
        raise ValueError("Choose split, break, join, link, swap, division or reject")
    validate_nodes(result)
    return result


def endpoint_suggestions(nodes, *, max_distance=30, memory=2, method="distance", masks=None):
    """Preview fragment joins by distance or independent btrack agreement.

    Bayesian suggestions require the frozen masks underlying the edited nodes.
    Neither method inserts masks or automatically accepts an association.
    """
    validate_nodes(nodes)
    max_distance = _positive(max_distance, "max_distance")
    memory = _integer(memory, "memory")
    if method not in {"distance", "btrack"}:
        raise ValueError("Choose distance or btrack endpoint suggestions")
    agreed = None
    if method == "btrack":
        if masks is None:
            raise ValueError("Bayesian suggestions require the current frozen masks")
        validate_nodes(nodes, masks)
        proposal = track(masks, "btrack", max_distance=max_distance, memory=memory)["nodes"]
        proposed_groups = defaultdict(list)
        for n in proposal:
            proposed_groups[n["track"]].append(n)
        agreed = set()
        for group in proposed_groups.values():
            group.sort(key=lambda n: n["frame"])
            agreed.update((a["frame"], a["label"], b["frame"], b["label"]) for a, b in zip(group, group[1:]))
    groups = defaultdict(list)
    for n in nodes:
        groups[n["track"]].append(n)
    bounds = {k: (min(v, key=lambda n: n["frame"]), max(v, key=lambda n: n["frame"])) for k, v in groups.items()}
    divided = {n.get("parent") for n in nodes}
    result = []
    for earlier, (_, a) in bounds.items():
        for later, (b, _) in bounds.items():
            gap = b["frame"] - a["frame"] - 1
            distance = math.hypot(b["x"] - a["x"], b["y"] - a["y"])
            if (earlier != later and earlier not in divided and b.get("parent") is None
                    and b.get("suggestion_status") != "rejected" and 0 <= gap <= memory and distance <= max_distance
                    and (agreed is None or (a["frame"], a["label"], b["frame"], b["label"]) in agreed)):
                result.append(dict(track=earlier, other=later, frame=b["frame"], source_frame=a["frame"],
                                   gap_frames=gap, displacement_px=distance,
                                   method="btrack endpoint proposal" if method == "btrack" else "endpoint distance", review_status="unreviewed"))
    return sorted(result, key=lambda s: (s["gap_frames"], s["displacement_px"], s["track"], s["other"]))
