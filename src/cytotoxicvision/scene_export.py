"""Export a reviewed scene without changing the project or its analysis revision."""
from contextlib import closing, contextmanager
from pathlib import Path
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile

import numpy as np

from .common import Conflict, atomic_json, now, sha256
from .selected_masks import locked_review


@contextmanager
def _current(store, state):
    expected = sorted([r for t in state["tracks"].values() for r in t["signature"]],
                      key=lambda r: (r[1], r[0]))
    with locked_review(store, state), store.masks.connect() as masks:
        masks.execute("BEGIN IMMEDIATE")
        if expected != store._signature(masks, {r[1] for r in expected}):
            raise Conflict("Masks changed during scene export. Review the current masks first.")
        with closing(sqlite3.connect(store.database, timeout=15)) as revisions:
            revisions.execute("BEGIN IMMEDIATE")
            if store._read(revisions)["revision"] != state["revision"]:
                raise Conflict("Analysis changed during scene export. Reload the current revision.")
            yield


def _render(request):
    # VTK runs on a child process main thread, including when Studio uses a worker thread.
    try:
        result = subprocess.run([sys.executable, "-m", "cytotoxicvision.scene", str(request)],
                                capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Scene rendering exceeded five minutes; try a smaller image.") from exc
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()[-3000:]
        raise RuntimeError("Scene rendering failed. " + detail)


def export_scene(store, destination, *, frame=0, base_revision=None, view="oblique",
                 width=1600, height=1200, transparent=False, progress=None):
    state = store.state()
    if base_revision is not None and (type(base_revision) is not int or base_revision != state["revision"]):
        raise Conflict("Analysis changed. Reload before exporting this scene.")
    if (set(state["tracks"]) != {"A", "B"} or
            any(t["status"] != "approved" or t.get("stale") for t in state["tracks"].values())):
        raise ValueError("Approve current tracks for both populations before exporting a scene")
    if state["contacts"] is not None and state["contacts"].get("stale"):
        raise ValueError("Contact analysis changed. Rerun and review it before exporting a scene")
    if type(frame) is not int or not 0 <= frame < state["metadata"]["shape"][0]:
        raise ValueError("Choose an existing local frame")
    if view not in ("top", "oblique") or type(transparent) is not bool:
        raise ValueError("Choose top or oblique view and a boolean transparency setting")
    if any(type(v) is not int or not 256 <= v <= 4096 for v in (width, height)):
        raise ValueError("Image width and height must be integers from 256 to 4096 pixels")
    destination = Path(destination).expanduser().absolute()
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix="." + destination.name + "-", dir=destination.parent))
    bundle = staging / "bundle"
    try:
        with _current(store, state):
            frozen = [store._load(state["tracks"][key]["masks"]) for key in ("A", "B")]
            shape = (frozen[0].shape[0], 2, *frozen[0].shape[1:])
            masks = np.lib.format.open_memmap(staging / "masks.npy", mode="w+", shape=shape,
                                             dtype=np.result_type(*(a.dtype for a in frozen)))
            try:
                for population, source in enumerate(frozen):
                    masks[:, population] = source
                masks.flush()
            finally:
                masks._mmap.close()
                for source in frozen:
                    source._mmap.close()
            atomic_json(staging / "request.json", dict(state=state, masks=str(staging / "masks.npy"),
                        destination=str(bundle), frame=frame, view=view, width=width, height=height,
                        transparent=transparent))
        if progress:
            progress(dict(stage="Rendering PNG and interactive scene", completed=0, total=1))
        _render(staging / "request.json")
        if progress:
            progress(dict(stage="Checking scene export", completed=0, total=1))
        for name in ("scene.png", "scene.html", "render_metadata.json"):
            path = bundle / name
            if not path.is_file() or path.is_symlink() or not path.stat().st_size:
                raise RuntimeError("Scene renderer did not produce " + name)
        with (bundle / "scene.png").open("rb") as image:
            if image.read(8) != b"\x89PNG\r\n\x1a\n":
                raise RuntimeError("Scene renderer returned an invalid PNG")
        renderer = json.loads((bundle / "render_metadata.json").read_text(encoding="utf-8"))
        if not isinstance(renderer, dict):
            raise RuntimeError("Scene renderer returned invalid metadata")
        files = {}
        for path in sorted(bundle.rglob("*")):
            if path.is_symlink():
                raise RuntimeError("Scene outputs cannot contain symbolic links")
            if path.is_file():
                files[path.relative_to(bundle).as_posix()] = sha256(path)
        atomic_json(bundle / "scene_manifest.json", dict(schema_version=1, kind="pyvista_scene",
                    revision=state["revision"], project_id=store.dataset.metadata["project_id"],
                    dataset_identity=store.dataset.identity, exported_utc=now(),
                    local_frame=frame, source_frame=state["source_frames"][frame],
                    source_frames=state["source_frames"], timestamps_s=state["metadata"]["timestamps_s"],
                    pixel_size_yx_um=state["metadata"].get("pixel_size_yx_um"),
                    pixel_size_um=state["metadata"]["pixel_size_um"],
                    source=store.dataset.metadata["provenance"], z=state["z"],
                    populations=state["populations"], mask_signatures={k: t["signature"] for k, t in state["tracks"].items()},
                    selected_review=state.get("selected_review"),
                    display=dict(view=view, width=width, height=height, transparent=transparent),
                    geometry="2D masks with display extrusion only; no measured Z geometry",
                    renderer=renderer, files=files))
        if progress:
            progress(dict(stage="Saving scene export", completed=1, total=1))
        with _current(store, state):
            if destination.exists() or destination.is_symlink():
                raise FileExistsError(destination)
            bundle.rename(destination)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return dict(directory=str(destination), revision=state["revision"],
                image=str(destination / "scene.png"), scene=str(destination / "scene.html"),
                manifest=str(destination / "scene_manifest.json"))
