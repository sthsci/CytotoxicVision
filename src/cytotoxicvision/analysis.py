"""Immutable analysis revisions alongside the existing mask-review journal."""
from __future__ import annotations

from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

import numpy as np
import tifffile

from .common import Conflict, atomic_json, digest, now, sha256
from .project import Dataset
from .review import ReviewStore, encoded


class AnalysisStore:
    """Save population settings, frozen masks, trajectories and reviewed contacts.

    The schema-1 project and its imported pixels remain unchanged. Each save
    appends a revision, with an optimistic revision check across processes.
    """

    def __init__(self, project):
        self.dataset = Dataset(project)
        self.project = self.dataset.run
        self.root = self.project / "analysis"
        if self.root.is_symlink():
            raise ValueError("The analysis directory cannot be a symbolic link")
        self.root.mkdir(exist_ok=True)
        self.database = self.root / "revisions.sqlite3"
        if self.database.is_symlink():
            raise ValueError("The analysis journal cannot be a symbolic link")
        if (self.project / "review").is_symlink():
            raise ValueError("The mask review directory cannot be a symbolic link")
        self.masks = ReviewStore(self.dataset, self.project / "review")
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS revisions (id INTEGER PRIMARY KEY, parent INTEGER NOT NULL, "
                       "created TEXT NOT NULL, reviewer TEXT NOT NULL, operation TEXT NOT NULL, notes TEXT NOT NULL, "
                       "source TEXT NOT NULL, payload TEXT NOT NULL)")
            row = db.execute("SELECT source FROM revisions LIMIT 1").fetchone()
            if row and row[0] != self.dataset.identity:
                raise Conflict("This analysis journal belongs to another project")

    def close(self):
        self.dataset.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _initial(self):
        meta = self.dataset.metadata
        return dict(schema_version=1, revision=0, route="review_first", mode="contacts",
                    populations=[dict(id=key, name=meta["mask_names"][i] if i < self.dataset.mask_count else f"Population {key}",
                                      mask_layer=i if i < self.dataset.mask_count else None,
                                      candidates=[i] if i < self.dataset.mask_count else [],
                                      fluorescence_channel=None, reporter_channel=None, divisions=False)
                                 for i, key in enumerate(("A", "B"))],
                    approved_masks={}, tracks={}, contacts=None, execution_profiles={}, assay_presets={})

    def _read(self, db, revision=None):
        row = db.execute("SELECT id,payload FROM revisions " + ("ORDER BY id DESC LIMIT 1" if revision is None else "WHERE id=?"),
                         () if revision is None else (revision,)).fetchone()
        if row is None:
            if revision not in (None, 0):
                raise ValueError("Unknown analysis revision")
            return self._initial()
        return dict(json.loads(row[1]), revision=row[0])

    def _signature(self, db, layers):
        return [[frame, layer, (row["id"] if (row := self.masks.latest(db, "image", frame, layer)) else 0)]
                for layer in sorted(set(layers)) for frame in self.dataset.frames["image"]]

    def state(self):
        with closing(sqlite3.connect(self.database)) as db:
            result = self._read(db)
        with self.masks.connect() as db:
            for key, frozen in result["approved_masks"].items():
                frozen["stale"] = frozen["signature"] != self._signature(db, frozen["layers"])
            for key, tracked in result["tracks"].items():
                tracked["stale"] = (tracked["signature"] != self._signature(db, tracked["layers"]) or
                                    tracked.get("population_hash") != digest(next(p for p in result["populations"] if p["id"] == key)))
                if tracked["stale"]:
                    tracked["status"] = "needs_review"
        if result.get("selected_review"):
            from .selected_masks import annotate_state
            annotate_state(self, result)
        if result["contacts"] is not None:
            result["contacts"]["stale"] = bool(result["contacts"].get("stale")) or any(
                t.get("stale") or t["status"] != "approved" for t in result["tracks"].values())
        result["metadata"] = {k: self.dataset.metadata.get(k) for k in
                              ("name", "shape", "mask_shape", "channel_names", "mask_names", "timestamps_s", "pixel_size_um", "pixel_size_yx_um")}
        result["source_frames"] = self.dataset.metadata["provenance"].get("source_frames", list(range(self.dataset.metadata["shape"][0])))
        result["z"] = self.dataset.metadata["provenance"].get("z")
        return result

    def history(self):
        with closing(sqlite3.connect(self.database)) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute("SELECT id,parent,created,reviewer,operation,notes FROM revisions ORDER BY id DESC")]

    def _trajectory_history(self, revision, source_frames):
        events = []
        query = """SELECT r.id,r.parent,r.created,r.reviewer,r.operation,r.notes,r.source,
                          json_extract(p.payload,'$.tracks'),json_extract(r.payload,'$.tracks')
                   FROM revisions r LEFT JOIN revisions p ON p.id=r.parent
                   WHERE r.id<=? AND (r.operation IN ('track','approve_masks','adopt_selected_tracking')
                     OR r.operation LIKE 'track:%' OR r.operation LIKE 'restore:%'
                     OR r.operation LIKE 'adopt_job:%') ORDER BY r.id"""
        with closing(sqlite3.connect(self.database)) as db:
            for row in db.execute(query, (revision,)):
                before, after = (json.loads(value) if value else {} for value in row[7:])
                indexed = [{(key, node["frame"], node["label"]):
                            {k: v for k, v in node.items() if k not in ("population", "frame", "label", "source_frame")}
                            for key, track in tracks.items() for node in track["nodes"]}
                           for tracks in (before, after)]
                changes = [dict(population=key, local_frame=frame, source_frame=source_frames[frame],
                                label=label, old=indexed[0].get((key, frame, label)),
                                new=indexed[1].get((key, frame, label)))
                           for key, frame, label in sorted(indexed[0].keys() | indexed[1].keys())
                           if indexed[0].get((key, frame, label)) != indexed[1].get((key, frame, label))]
                mask_hashes = [{key: track["masks"]["sha256"] for key, track in tracks.items()}
                               for tracks in (before, after)]
                if changes or mask_hashes[0] != mask_hashes[1]:
                    events.append(dict(revision=row[0], parent_revision=row[1], created_utc=row[2],
                                       reviewer=row[3], operation=row[4], notes=row[5], source_identity=row[6],
                                       mask_hashes_before=mask_hashes[0], mask_hashes_after=mask_hashes[1],
                                       changes=changes))
        return dict(schema_version=1, exported_analysis_revision=revision,
                    source_frames=source_frames, events=events)

    def _commit(self, state, base_revision, reviewer, operation, notes="", expected=None):
        if type(base_revision) is not int or base_revision < 0:
            raise ValueError("Supply the current analysis revision")
        if not isinstance(reviewer, str) or not 1 <= len(reviewer.strip()) <= 120:
            raise ValueError("Enter a reviewer name before saving")
        if not isinstance(notes, str) or len(notes) > 10000:
            raise ValueError("Notes must be text of at most 10,000 characters")
        value = deepcopy(state)
        for key in ("metadata", "source_frames", "z", "revision"):
            value.pop(key, None)
        payload = json.dumps(value, allow_nan=False)
        # Hold the mask journal while checking dependencies and committing the result.
        with self.masks.connect() as masks_db:
            masks_db.execute("BEGIN IMMEDIATE")
            if expected is not None:
                layers = {row[1] for row in expected}
                if expected != self._signature(masks_db, layers):
                    raise Conflict("Masks changed during this operation. Review the current masks and rerun.")
            with closing(sqlite3.connect(self.database, timeout=15)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                if self._read(db)["revision"] != base_revision:
                    raise Conflict("Another editor or job saved a newer analysis revision. Reload before continuing.")
                db.execute("INSERT INTO revisions(parent,created,reviewer,operation,notes,source,payload) VALUES (?,?,?,?,?,?,?)",
                           (base_revision, now(), reviewer.strip(), operation, notes, self.dataset.identity, payload))
        return self.state()

    @staticmethod
    def _invalidate(state):
        if state["contacts"] is not None:
            state["contacts"]["stale"] = True

    def configure(self, populations, *, base_revision, reviewer, route="review_first", mode="contacts", notes=""):
        if route not in ("review_first", "combine") or mode not in ("contacts", "outcomes"):
            raise ValueError("Choose a supported workflow and analysis mode")
        if not isinstance(populations, list) or len(populations) != 2:
            raise ValueError("Configure two biological populations")
        result = []
        channels = self.dataset.metadata["shape"][1]
        for key, p in zip(("A", "B"), populations):
            name, layer = p.get("name"), p.get("mask_layer")
            if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120:
                raise ValueError("Use a distinct name for each population")
            if type(layer) is not int or not 0 <= layer < self.dataset.mask_count:
                raise ValueError("Choose an existing mask layer for each population")
            candidates = p.get("candidates", [layer])
            if not isinstance(candidates, list) or not candidates or len(set(candidates)) != len(candidates) or any(
                    type(v) is not int or not 0 <= v < self.dataset.mask_count for v in candidates):
                raise ValueError("Choose distinct candidate layers for each population")
            signals = {signal: p.get(signal) for signal in ("fluorescence_channel", "reporter_channel")}
            if any(v is not None and (type(v) is not int or not 0 <= v < channels) for v in signals.values()):
                raise ValueError("Choose an existing raw signal channel or None")
            if type(p.get("divisions", False)) is not bool:
                raise ValueError("Division settings must be true or false")
            result.append(dict(id=key, name=name.strip(), mask_layer=layer, candidates=candidates,
                               divisions=p.get("divisions", False), **signals))
        if result[0]["name"] == result[1]["name"] or set(result[0]["candidates"]) & set(result[1]["candidates"]):
            raise ValueError("Populations need distinct names and separate candidate layers")
        state = self.state()
        if result != state["populations"] or route != state["route"]:
            state.pop("selected_review", None)
            state["approved_masks"] = {}
            for tracked in state["tracks"].values():
                tracked["status"] = "needs_review"
            self._invalidate(state)
        if mode != state["mode"]:
            self._invalidate(state)
        state.update(populations=result, route=route, mode=mode)
        return self._commit(state, base_revision, reviewer, "configure", notes)

    def _snapshot(self, layers, approved):
        stacks, signature = [], []
        with self.masks.connect() as db:
            db.execute("BEGIN")
            signature = self._signature(db, layers)
            for layer in layers:
                frames = []
                for frame in self.dataset.frames["image"]:
                    row = self.masks.latest(db, "image", frame, layer)
                    details = json.loads(row["details"]) if row else {}
                    if approved and (details.get("status") not in ("correct", "corrected") or
                                     any(v != "correct" for v in details.get("objects", {}).values())):
                        raise ValueError(f"Review and save mask layer {layer + 1}, frame {frame}, before approval")
                    frames.append(self.masks.plane(self.dataset.predictions("image", frame)[layer], row))
                stacks.append(np.stack(frames))
        return stacks, signature

    def _array(self, array):
        path = self.root / (uuid4().hex + ".npy")
        np.save(path, array, allow_pickle=False)
        return dict(file=path.name, sha256=sha256(path))

    def _load(self, record):
        name = record["file"]
        if not isinstance(name, str) or Path(name).name != name:
            raise ValueError("Invalid analysis array name")
        path = self.root / name
        if path.is_symlink() or sha256(path) != record["sha256"]:
            raise Conflict("An immutable analysis array changed")
        return np.load(path, mmap_mode="r", allow_pickle=False)

    def approve_masks(self, *, base_revision, reviewer, notes=""):
        state = self.state()
        expected = []
        for p in state["populations"]:
            if p["mask_layer"] is None:
                raise ValueError("Configure both populations first")
            layers = [p["mask_layer"]]
            stacks, signature = self._snapshot(layers, approved=True)
            state["approved_masks"][p["id"]] = dict(self._array(stacks[0]), signature=signature, layers=layers, stale=False)
            expected.extend(signature)
        state["tracks"] = {}
        self._invalidate(state)
        return self._commit(state, base_revision, reviewer, "approve_masks", notes, sorted(expected, key=lambda r: (r[1], r[0])))

    def run_tracking(self, *, base_revision, reviewer, method="btrack", options=None, progress=lambda event: None):
        from .tracking import track
        state = self.state()
        if state.get("selected_review") or any(t["status"] == "approved" or t.get("protected_nodes") for t in state["tracks"].values()):
            raise ValueError("Use selected-mask review and preview corrected tracking to preserve accepted boundaries and identities")
        expected = []
        for i, p in enumerate(state["populations"]):
            progress(dict(stage="Tracking " + p["name"], completed=i, total=2))
            if state["route"] == "review_first":
                frozen = state["approved_masks"].get(p["id"])
                if not frozen or frozen.get("stale"):
                    raise ValueError("Approve the current masks before tracking")
                candidates, signature, layers = [self._load(frozen)], frozen["signature"], frozen["layers"]
                metadata = None
            else:
                if method != "ultrack":
                    raise ValueError("The combined route requires Ultrack")
                layers = p["candidates"]
                candidates, signature = self._snapshot(layers, approved=False)
                metadata = [dict(source_id=self.dataset.identity, population=p["id"], field=self.dataset.metadata["name"],
                                 frames=state["source_frames"], pixel_size=self.dataset.metadata.get("pixel_size_yx_um") or
                                 self.dataset.metadata["pixel_size_um"], z=state["z"], shape=list(c.shape),
                                 candidate=self.dataset.channels[layer]) for layer, c in zip(layers, candidates)]
            result = track(candidates, method, divisions=p["divisions"], candidate_metadata=metadata, preserve_masks=state["route"] == "review_first", **(options or {}))
            selected = result.pop("masks")
            if state["route"] == "review_first" and not np.array_equal(selected, candidates[0]):
                raise Conflict("Tracker changed approved geometry; its output was not adopted")
            for node in result["nodes"]:
                node.update(population=p["id"], source_frame=state["source_frames"][node["frame"]],
                            time_s=self.dataset.metadata["timestamps_s"][node["frame"]])
            state["tracks"][p["id"]] = dict(result, masks=self._array(selected), signature=signature, layers=layers,
                                                 status="unreviewed", stale=False, population_hash=digest(p))
            expected.extend(signature)
        self._invalidate(state)
        return self._commit(state, base_revision, reviewer, "track", expected=sorted(expected, key=lambda r: (r[1], r[0])))

    def edit_track(self, *, population, action, track, frame, base_revision, reviewer, other=None, notes="", **options):
        from .tracking import edit_tracks
        state = self.state()
        tracked = state["tracks"].get(population)
        if not tracked or tracked.get("stale"):
            raise ValueError("Run tracking on the current masks first")
        tracked["nodes"] = edit_tracks(tracked["nodes"], action, track, frame, other=other, **options)
        from .selected_masks import locked_nodes
        tracked["protected_nodes"] = locked_nodes(tracked)
        tracked["status"] = "unreviewed"
        self._invalidate(state)
        return self._commit(state, base_revision, reviewer, "track:" + action, notes, tracked["signature"])

    def approve_tracks(self, *, base_revision, reviewer, notes=""):
        state = self.state()
        if set(state["tracks"]) != {"A", "B"} or any(t.get("stale") for t in state["tracks"].values()):
            raise ValueError("Both populations need current trajectories before approval")
        expected = []
        from .selected_masks import locked_nodes
        for t in state["tracks"].values():
            t["status"] = "approved"
            t["protected_nodes"] = locked_nodes(t)
            expected.extend(t["signature"])
        from .selected_masks import locked_review
        with locked_review(self, state):
            return self._commit(state, base_revision, reviewer, "approve_tracks", notes, sorted(expected, key=lambda r: (r[1], r[0])))

    def create_selected_review(self, *, base_revision, reviewer):
        from .selected_masks import create_review
        return create_review(self, base_revision=base_revision, reviewer=reviewer)

    def replace_selected_contour(self, *, population, frame, label, candidate_layer, candidate_label,
                                 base_revision, reviewer, notes=""):
        from .selected_masks import replace_contour
        return replace_contour(self, population=population, frame=frame, label=label,
                               candidate_layer=candidate_layer, candidate_label=candidate_label,
                               base_revision=base_revision, reviewer=reviewer, notes=notes)

    def prepare_selected_tracking(self, *, base_revision, reviewer, method="btrack", options=None,
                                  progress=lambda event: None):
        from .selected_masks import prepare_tracking
        return prepare_tracking(self, base_revision=base_revision, reviewer=reviewer,
                                method=method, options=options, progress=progress)

    def adopt_selected_tracking(self, *, base_revision, reviewer, notes=""):
        from .selected_masks import adopt_tracking
        return adopt_tracking(self, base_revision=base_revision, reviewer=reviewer, notes=notes)

    def detect_contacts(self, *, base_revision, reviewer, options=None):
        from .interactions import detect
        state = self.state()
        if set(state["tracks"]) != {"A", "B"} or any(t["status"] != "approved" or t.get("stale") for t in state["tracks"].values()):
            raise ValueError("Review and approve both track sets before detecting contacts")
        masks = np.stack([self._load(state["tracks"][key]["masks"]) for key in ("A", "B")], axis=1)
        nodes = [n for key in ("A", "B") for n in state["tracks"][key]["nodes"]]
        signals = {}
        for signal, population, name in (("fluorescence", 0, "fluorescence_channel"), ("reporter", 1, "reporter_channel")):
            channel = state["populations"][population][name]
            if channel is not None:
                signals[signal] = self.dataset.arrays["images"][:, channel]
        settings = dict(options or {})
        reserved = {"times", "pixel_size", "source_frames", "outcomes", "population_names", "provenance", "fluorescence", "reporter"}
        if reserved.intersection(settings):
            raise ValueError("Source coordinates, signals and population settings come from the saved workspace")
        full_well = settings.pop("nanowell_full_frame", False)
        if type(full_well) is not bool:
            raise ValueError("Confirm explicitly whether the selected field is one complete nanowell")
        if full_well:
            if "nanowell_mask" in settings:
                raise ValueError("Choose a complete-field well or a supplied well mask, not both")
            settings["nanowell_mask"] = np.ones(masks.shape[-2:], dtype=bool)
        provenance = dict(project_id=self.dataset.metadata["project_id"], dataset_identity=self.dataset.identity,
                          input_analysis_revision=state["revision"], source=self.dataset.metadata["provenance"],
                          populations=state["populations"], nanowell_full_frame_confirmed=full_well,
                          tracks={key: {field: value.get(field) for field in
                                        ("method", "version", "settings", "signature", "masks", "status")}
                                  for key, value in state["tracks"].items()})
        state["contacts"] = detect(masks, nodes, times=self.dataset.metadata["timestamps_s"],
                                   pixel_size=self.dataset.metadata.get("pixel_size_yx_um") or self.dataset.metadata["pixel_size_um"],
                                   source_frames=state["source_frames"], outcomes=state["mode"] == "outcomes",
                                   population_names=[p["name"] for p in state["populations"]],
                                   provenance=provenance, **signals, **settings)
        state["contacts"]["stale"] = False
        expected = sorted([r for t in state["tracks"].values() for r in t["signature"]], key=lambda r: (r[1], r[0]))
        from .selected_masks import locked_review
        with locked_review(self, state):
            return self._commit(state, base_revision, reviewer, "detect_contacts", expected=expected)

    def review_contact(self, *, base_revision, reviewer, **changes):
        from .interactions import review
        state = self.state()
        if state["contacts"] is None or state["contacts"].get("stale"):
            raise ValueError("Detect contacts from the current approved tracks first")
        state["contacts"] = review(state["contacts"], reviewer=reviewer, **changes)
        expected = sorted([r for t in state["tracks"].values() for r in t["signature"]], key=lambda r: (r[1], r[0]))
        from .selected_masks import locked_review
        with locked_review(self, state):
            return self._commit(state, base_revision, reviewer, "interaction:" + changes.get("action", "contact"), changes.get("notes", ""), expected)

    def restore(self, revision, *, base_revision, reviewer, notes=""):
        if type(revision) is not int or revision < 0:
            raise ValueError("Choose a saved revision")
        with closing(sqlite3.connect(self.database)) as db:
            previous = self._read(db, revision)
        return self._commit(previous, base_revision, reviewer, "restore:" + str(revision), notes)

    def save_preset(self, name, value, *, kind, base_revision, reviewer):
        if kind not in ("execution_profiles", "assay_presets"):
            raise ValueError("Unknown preset category")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120 or not isinstance(value, dict):
            raise ValueError("Supply a preset name and settings")
        if kind == "execution_profiles":
            from .scheduler import validate_profile
            value = validate_profile(value)
        state = self.state()
        state[kind][name.strip()] = value
        return self._commit(state, base_revision, reviewer, "save:" + kind)

    def frame(self, frame, channel=0):
        self.dataset.check("image", frame)
        if type(channel) is not int or not 0 <= channel < self.dataset.metadata["shape"][1]:
            raise ValueError("Choose an image channel")
        state = self.state()
        raw = self.dataset.arrays["images"][frame, channel]
        labels = []
        if state.get("selected_review"):
            from .selected_masks import current_planes
            labels = current_planes(self, state, frame)
        else:
            for p in state["populations"]:
                tracked = state["tracks"].get(p["id"])
                if tracked:
                    labels.append(self._load(tracked["masks"])[frame])
                elif p["mask_layer"] is not None:
                    with self.masks.connect() as db:
                        row = self.masks.latest(db, "image", frame, p["mask_layer"])
                        labels.append(self.masks.plane(self.dataset.predictions("image", frame)[p["mask_layer"]], row))
                else:
                    labels.append(np.zeros(raw.shape, np.uint32))
        from .tracking import detections
        visible, unassigned = [], []
        for i, population in enumerate(("A", "B")):
            old = {n["label"]: n for n in state["tracks"].get(population, {}).get("nodes", []) if n["frame"] == frame}
            for measured in detections(np.asarray(labels[i])[None]):
                if measured["label"] in old:
                    visible.append(dict(old[measured["label"]], x=measured["x"], y=measured["y"], area=measured["area"]))
                else:
                    unassigned.append(dict(measured, population=population, frame=frame, track=None))
        step = max(1, (max(raw.shape) + 1023) // 1024)
        return dict(frame=frame, width=raw[::step, ::step].shape[1], height=raw[::step, ::step].shape[0], step=step,
                    raw=encoded(raw[::step, ::step], "<f8"), masks=[encoded(a[::step, ::step]) for a in labels],
                    nodes=visible, unassigned=unassigned, revision=state["revision"],
                    mask_source="selected_review" if state.get("selected_review") else "active_masks",
                    needs_review=any(t.get("stale") for t in state["tracks"].values()))

    def trace(self, population, track, channel):
        state = self.state()
        tracked = state["tracks"].get(population)
        if (not tracked or type(track) is not int or track < 1 or type(channel) is not int or
                not 0 <= channel < self.dataset.metadata["shape"][1]):
            raise ValueError("Choose an existing cell and raw image channel")
        if state.get("selected_review"):
            from .selected_masks import intensity_trace
            return intensity_trace(self, state, population, track, channel)
        masks = self._load(tracked["masks"])
        rows = []
        for node in tracked["nodes"]:
            if node["track"] != track:
                continue
            values = self.dataset.arrays["images"][node["frame"], channel][masks[node["frame"]] == node["label"]]
            rows.append(dict(frame=node["frame"], source_frame=state["source_frames"][node["frame"]],
                             time_s=self.dataset.metadata["timestamps_s"][node["frame"]],
                             mean_intensity=float(values.mean()) if values.size and np.isfinite(values).all() else None))
        return rows

    def export_scene(self, destination, *, frame=0, base_revision=None, view="oblique",
                     width=1600, height=1200, transparent=False, progress=None):
        """Save a PNG and an interactive HTML scene from approved 2D masks and tracks."""
        from .scene_export import export_scene
        return export_scene(self, destination, frame=frame, base_revision=base_revision,
                            view=view, width=width, height=height, transparent=transparent, progress=progress)

    def export(self, destination, *, reviewed_only=True, stage="interactions"):
        from .interactions import export_tables
        from .tracking import track_labels
        from .selected_masks import locked_review
        import shutil
        import tempfile

        state = self.state()
        if stage not in ("tracking", "interactions") or type(reviewed_only) is not bool:
            raise ValueError("Choose tracking or interactions and a boolean review filter")
        if (set(state["tracks"]) != {"A", "B"}
                or any(t["status"] != "approved" or t.get("stale") for t in state["tracks"].values())
                or stage == "interactions" and (state["contacts"] is None or state["contacts"].get("stale"))):
            raise ValueError("Current approved tracks are required; interaction exports also require current contact analysis")
        destination = Path(destination).expanduser().absolute()
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        expected = sorted([r for t in state["tracks"].values() for r in t["signature"]], key=lambda r: (r[1], r[0]))
        destination.parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix="." + destination.name + "-", dir=destination.parent))
        bundle = staging / "bundle"
        try:
            with locked_review(self, state) as selected, self.masks.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                if expected != self._signature(db, {r[1] for r in expected}):
                    raise Conflict("Masks changed before export. Review the current analysis first.")
                with closing(sqlite3.connect(self.database)) as revisions:
                    if self._read(revisions)["revision"] != state["revision"]:
                        raise Conflict("Analysis changed before export. Review the current revision first.")
                nodes = [n for t in state["tracks"].values() for n in t["nodes"]]
                if stage == "interactions":
                    export_tables(state["contacts"], bundle, nodes=nodes, reviewed_only=reviewed_only,
                                  provenance={"exported_analysis_revision": state["revision"]})
                else:
                    from .interactions import _write_csv
                    bundle.mkdir()
                    spacing = state["metadata"].get("pixel_size_yx_um") or ([state["metadata"]["pixel_size_um"]] * 2 if state["metadata"]["pixel_size_um"] else None)
                    records = [dict(n, cell_id=f'{n["population"]}:{n["track"]}', local_frame=n["frame"],
                                    frame=state["source_frames"][n["frame"]], coordinate_units="px",
                                    x_um=n["x"] * spacing[1] if spacing else None,
                                    y_um=n["y"] * spacing[0] if spacing else None) for n in nodes]
                    _write_csv(bundle / "tracks.csv", records, ("cell_id", "population", "frame", "local_frame", "label", "track", "parent", "time_s", "x", "y"))
                    lineage = {(n["cell_id"], n["population"], n.get("parent")) for n in records if n.get("parent") is not None}
                    atomic_json(bundle / "lineage.json", [dict(cell_id=c, population=p, parent=parent) for c, p, parent in sorted(lineage)])
                masks = np.stack([self._load(state["tracks"][key]["masks"]) for key in ("A", "B")], axis=1)
                labels = np.stack([track_labels(masks[:, i], state["tracks"][key]["nodes"])
                                   for i, key in enumerate(("A", "B"))], axis=1)
                spacing = state["metadata"].get("pixel_size_yx_um")
                if spacing is None and state["metadata"]["pixel_size_um"] is not None:
                    spacing = [state["metadata"]["pixel_size_um"]] * 2
                metadata = {"axes": "TCYX", "Channel": {"Name": [p["name"] for p in state["populations"]]}}
                if spacing:
                    metadata.update(PhysicalSizeY=spacing[0], PhysicalSizeX=spacing[1],
                                    PhysicalSizeYUnit="µm", PhysicalSizeXUnit="µm")
                times = state["metadata"]["timestamps_s"]
                if all(t is not None for t in times):
                    metadata["Plane"] = {"DeltaT": [t for t in times for _ in range(2)],
                                         "DeltaTUnit": ["s"] * (2*len(times))}
                for name, array in (("masks_corrected.tif", masks), ("track_labels.tif", labels)):
                    tifffile.imwrite(bundle / name, array, photometric="minisblack", ome=True, metadata=metadata)
                atomic_json(bundle / "analysis_history.json", [r for r in self.history() if r["id"] <= state["revision"]])
                atomic_json(bundle / "trajectory_correction_history.json",
                            self._trajectory_history(state["revision"], state["source_frames"]))
                rows = list(db.execute("SELECT id,video,frame,channel,original_hash,details FROM revisions ORDER BY id"))
                atomic_json(bundle / "mask_correction_history.json", self.masks.audit_payload(rows))
                if selected is not None:
                    selected_editor, selected_db = selected
                    selected_rows = list(selected_db.execute("SELECT id,video,frame,channel,original_hash,details FROM revisions ORDER BY id"))
                    atomic_json(bundle / "selected_mask_correction_history.json", selected_editor.audit_payload(selected_rows))
                atomic_json(bundle / "analysis_manifest.json", dict(schema_version=1, revision=state["revision"],
                            project_id=self.dataset.metadata["project_id"], dataset_identity=self.dataset.identity,
                            populations=state["populations"], route=state["route"], mode=state["mode"],
                            source_frames=state["source_frames"], timestamps_s=times,
                            pixel_size_um=state["metadata"]["pixel_size_um"], pixel_size_yx_um=spacing,
                            source=self.dataset.metadata["provenance"], z=state["z"], selected_review=state.get("selected_review"),
                            exported_utc=now(), reviewed_only=reviewed_only, stage=stage,
                            tracks={key: {k: v for k, v in track.items() if k != "nodes"} for key, track in state["tracks"].items()},
                            mask_signatures={key: value["signature"] for key, value in state["tracks"].items()},
                            files={p.name: sha256(p) for p in sorted(bundle.iterdir()) if p.is_file()}))
                if destination.exists() or destination.is_symlink():
                    raise FileExistsError(destination)
                bundle.rename(destination)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        return dict(directory=str(destination), revision=state["revision"])
