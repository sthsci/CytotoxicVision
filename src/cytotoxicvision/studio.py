"""Local experiment workspace shared by the browser and desktop clients."""
from __future__ import annotations

import atexit
from contextlib import closing
import hashlib
import json
from pathlib import Path
import secrets
import sqlite3
import threading
import webbrowser
from urllib.parse import quote, unquote, urlsplit

import numpy as np
import tifffile

from .common import atomic_json, read_json, sha256, digest
from .analysis import AnalysisStore
from .experiment import open_experiment
from .project import Dataset
from .preprocessing import OPERATIONS, OPERATION_GROUPS
from .review import ReviewRuns, ReviewStore, _local_server, _ReviewHandler, encoded
from .segmentation import SEGMENTERS, backend_info, objects, quality, segment
from .workflow import preview, run_batch


def _child(parent, name):
    if not isinstance(name, str) or not name.strip() or name in {".", ".."} or Path(name).name != name or "\\" in name:
        raise ValueError("Choose a single file or directory name")
    child = parent / name
    if child.is_symlink():
        raise ValueError("A workspace entry cannot be a symbolic link")
    return child


def _inside(root, name):
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("File is outside the selected workspace")
    return path


def _plane(image, labels=False, size=1024):
    step = max(1, (max(image.shape) + size - 1) // size)
    a = image[::step, ::step]
    if labels:
        return encoded(a)
    a = np.nan_to_num(a.astype(float))
    low, high = float(a.min()), float(a.max())
    pixels = (a-low) * (255 / (high-low)) if high > low else np.zeros_like(a)
    return dict(data=encoded(pixels, "u1"), width=a.shape[1], height=a.shape[0],
                low=low, high=high, histogram=np.histogram(pixels, bins=64, range=(0, 256))[0].tolist())


def _approved(project):
    db = project / "review" / "corrections.sqlite3"
    if not db.exists():
        return 0
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
        rows = conn.execute("SELECT details FROM revisions WHERE id IN "
                            "(SELECT max(id) FROM revisions GROUP BY video,frame,channel)")
        return sum(d["status"] in ("correct", "corrected") and
                   all(s == "correct" for s in d.get("objects", {}).values())
                   for d in (json.loads(row[0]) for row in rows))


def _entries(parent, marker):
    return [p for p in sorted(parent.glob("*")) if not p.is_symlink() and (p / marker).is_file()]


def _history(model):
    report = read_json(model / "history.json")
    path = Path(report["weights"])
    if not path.is_relative_to(model):
        path = model / "models" / path.name
    report["weights"] = str(_inside(model, path))
    return report


def _verified_model(dataset, name):
    history = _history(_child(_child(dataset, "models"), name))
    if (history["dataset_id"] != digest(read_json(dataset / "manifest.json"))
            or sha256(history["weights"]) != history["weights_sha256"]):
        raise ValueError("Model or dataset has changed since training")
    return history


class _Studio:
    def __init__(self, experiment, *, nk_demo=False):
        self.nk_demo = nk_demo
        self.exp = experiment
        self.workspace = experiment.workspace
        self.projects = _child(self.workspace, "segmentations")
        self.standalone = _child(self.workspace, "projects")
        self.training = _child(self.workspace, "training")
        self.recipes = _child(self.workspace, "recipes")
        self.editors = {}
        self.analyses = {}
        self.verified = {}
        self.job = {}
        self.cancel = threading.Event()
        self.lock = threading.Lock()

    def catalogue(self):
        runs = []
        for p in _entries(self.projects, "project.json"):
            m = read_json(p / "project.json")
            mask_inputs = [s["params"]["source"] for s in m["provenance"].get("layers", [])
                           if s.get("method") == "import"]
            runs.append(dict(name=p.name, created=m["created_utc"], layers=m["mask_names"],
                             mask_inputs=mask_inputs,
                             total=m["mask_shape"][0]*m["mask_shape"][1], approved=_approved(p),
                             **{k: m["provenance"].get(k) for k in ("source_id", "source_path", "groups", "model")}))
        datasets = []
        for p in _entries(self.training, "manifest.json"):
            models = [d.name for d in _entries(p / "models", "history.json")]
            reports = [d.name for d in _entries(p / "evaluation", "comparison.json")]
            datasets.append(dict(name=p.name, counts=read_json(p / "manifest.json")["counts"],
                                 models=models, reports=reports))
        return dict(nk_demo=self.nk_demo, root=str(self.exp.root), **self.exp.import_settings, workspace=str(self.workspace), records=self.exp.records,
                    operations=OPERATIONS, operation_groups=OPERATION_GROUPS,
                    methods=SEGMENTERS, backends=backend_info(), verified=list(self.verified.values()),
                    runs=sorted(runs, key=lambda r: r["created"], reverse=True), datasets=datasets,
                    projects=[p.name for p in _entries(self.standalone, "project.json")],
                    recipes=[p.stem for p in self.recipes.glob("*.json")])

    def analysis(self, name, folder="segmentations"):
        if folder not in ("segmentations", "projects"):
            raise ValueError("Choose a project in this workspace")
        key = (folder, name)
        if key not in self.analyses:
            self.analyses[key] = AnalysisStore(_child(_child(self.workspace, folder), name))
        return self.analyses[key]

    def record(self, key):
        for r in self.exp.records:
            if r["id"] == key:
                return r
        raise ValueError("Field missing from the catalogue. Rescan the experiment.")

    def _task(self, action, data):
        from .training import train_cellpose, training_dataset
        from .evaluation import evaluate

        def progress(event):
            if self.cancel.is_set():
                raise InterruptedError("Stopped at a safe boundary. Completed projects are preserved.")
            self.job["progress"] = event
            if "train_loss" in event:
                self.job["history"] = [*self.job["history"], event]

        if action == "analysis_export_scene":
            store = self.analysis(data["name"], data.get("folder", "segmentations"))
            arguments = {k: v for k, v in data.items() if k not in ("name", "folder", "destination")}
            destination = _child(_child(self.workspace, "exports"), data["destination"])
            result = store.export_scene(destination, **arguments, progress=progress)
            prefix = "/scene-export/" + quote(destination.name, safe="") + "/"
            return dict(result, image_url=prefix + "scene.png", scene_url=prefix + "scene.html",
                        manifest_url=prefix + "scene_manifest.json")
        if action in ("analysis_track", "analysis_detect", "analysis_selected_prepare"):
            store = self.analysis(data["name"], data.get("folder", "segmentations"))
            arguments = {k: v for k, v in data.items() if k not in ("name", "folder")}
            if action == "analysis_track":
                return store.run_tracking(**arguments, progress=progress)
            if action == "analysis_selected_prepare":
                return store.prepare_selected_tracking(**arguments, progress=progress)
            progress(dict(stage="Detecting contacts", completed=0, total=1))
            return store.detect_contacts(**arguments)
        if action == "nk":
            if not self.nk_demo:
                raise ValueError("Open the NK cell demo first.")
            from .nk import create_nk_demo
            create_nk_demo(self.exp.root, progress=progress)
            self.exp.rescan()
            return
        if action == "check_model":
            method = data["method"]
            if method not in SEGMENTERS:
                raise ValueError("Choose a built-in segmentation method")
            from .segmentation import check_model
            result = check_model(method, model=data.get("model"), device=data.get("device", "auto"))
            self.verified[result["signature"]] = result
            return result
        if action == "workflow_operate":
            from .workflow_runs import operate
            return operate(self.exp, data["name"], data["operation"])
        if action == "workflow_approve":
            from .workflow_runs import approve_and_continue
            return approve_and_continue(self.exp, **data)
        if action == "workflow_prepare":
            from .workflow_runs import prepare
            arguments = {k: v for k, v in data.items() if k not in ("ids", "layers", "populations")}
            return prepare(self.exp, [self.record(k) for k in data["ids"]], data["layers"], data["populations"], **arguments)
        if action == "candidate_prepare":
            from .candidate_workflow import prepare
            return prepare(self.exp, [self.record(k) for k in data["ids"]], data["layers"],
                           frames=data.get("frames"), z=data["z"], profile=data.get("profile"), progress=progress)
        if action in ("preview", "run", "thresholds"):
            params = dict(z=data["z"], frames=data.get("frames"), progress=progress)
            if action == "run":
                from .candidate_workflow import run as run_candidates, run_prepared
                if data.get("prepared"):
                    paths = run_prepared(self.exp, data["prepared"], progress=progress)
                else:
                    paths = run_candidates(self.exp, [self.record(k) for k in data["ids"]], data["layers"], profile=data.get("profile"), **params)
                return [p.name for p in paths]
            layer = data["layer"]
            a, b, masks = preview(self.exp, self.record(data["id"]), layer, frame=data["frame"],
                                  predict=action == "preview" and data["predict"], **params)
            if action == "thresholds":
                if layer["method"] != "threshold":
                    raise ValueError("Choose thresholding before comparing thresholds.")
                choices = ("otsu", "yen", "li", "isodata", "triangle", "mean")
                results = []
                for i, algorithm in enumerate(choices):
                    progress(dict(stage="Comparing thresholds", completed=i, total=len(choices)))
                    try:
                        options = dict(layer.get("params", {}), algorithm=algorithm)
                        labels = segment(b, method="threshold", **options)
                    except (ValueError, RuntimeError) as error:
                        results.append(dict(algorithm=algorithm, error=str(error)))
                    else:
                        results.append(dict(algorithm=algorithm, masks=_plane(labels, True, 320), **quality(labels)))
                return dict(image=_plane(b, size=320), results=results)
            out = dict(raw=_plane(a), processed=_plane(b), masks=_plane(masks, True))
            if data["predict"]:
                out.update(stats=quality(masks), objects=objects(masks, a) if masks.any() and backend_info()["watershed"]["available"] else [])
            return out
        dataset = _child(self.training, data["dataset"])
        if action == "curate":
            training_dataset([_child(self.projects, p) for p in data["projects"]], dataset,
                             mask_layer=data["layer"], group_by=data["group"], seed=data["seed"],
                             assignments=data.get("assignments"))
            return read_json(dataset / "manifest.json")["counts"]
        if action == "adopt":
            return _verified_model(dataset, data["model"])
        model = _child(_child(dataset, "models"), data["model"])
        if action == "train":
            result = train_cellpose(dataset, name=model.name, destination=model, progress=progress, **data["options"])
            return result
        if action == "evaluate":
            history = _verified_model(dataset, model.name)
            weights = history["weights"]
            target = _child(_child(dataset, "evaluation"), data["report"])
            target.parent.mkdir(exist_ok=True)
            report = evaluate(dataset, {"original": data["base"], "tuned": str(_inside(dataset, weights))},
                              target, device=data["device"], progress=progress, normalize=history["normalize"])
            return report["summary"]
        raise ValueError("Unknown job")

    def _worker(self, action, data):
        try:
            result = self._task(action, data)
            json.dumps(result, allow_nan=False)
            self.job["result"] = result
        except Exception as exc:
            self.job["error"] = str(exc) or type(exc).__name__
        finally:
            self.job["busy"] = False

    def request(self, action, data):
        with self.lock:
            if action == "status":
                return dict(self.job)
            if action == "cancel":
                self.cancel.set()
                return {}
            if self.job.get("busy"):
                raise ValueError("Wait for the current job to finish")
            if action in ("run", "preview", "thresholds", "curate", "train", "evaluate", "check_model", "adopt", "nk", "analysis_track", "analysis_detect", "analysis_selected_prepare", "analysis_export_scene", "candidate_prepare", "workflow_prepare", "workflow_approve") or (action == "workflow_operate" and data.get("operation") != "status"):
                self.cancel.clear()
                self.job = dict(busy=True, history=[], action=action)
                self.worker = threading.Thread(target=self._worker, args=(action, data), daemon=False)
                self.worker.start()
                return {}
            if action.startswith("workflow_"):
                from . import workflow_runs
                if action == "workflow_describe":
                    return workflow_runs.describe([self.record(k) for k in data["ids"]], data["layers"], data["populations"],
                                                  route=data.get("route", "review_first"), stop_after=data.get("stop_after", "interactions"))
                if action == "workflow_plans":
                    return workflow_runs.plans(self.exp)
                if action == "workflow_approve":
                    return workflow_runs.approve_and_continue(self.exp, **data)
                if action == "workflow_operate":
                    return workflow_runs.operate(self.exp, data["name"], data["operation"])
                raise ValueError("Unknown workflow request")
            if action == "execution_profiles":
                from .scheduler import save_profile, validate_profile
                if data.get("save"):
                    save_profile(self.workspace, data["name"], data["profile"])
                root = _child(self.workspace, "execution-profiles")
                import sys
                return dict(python=sys.executable, profiles={p.stem: validate_profile(read_json(p)) for p in root.glob("*.json") if not p.is_symlink()})
            if action == "candidate_jobs":
                from .candidate_workflow import plans
                return plans(self.exp)
            if action == "candidate_job":
                from .candidate_workflow import operate
                return operate(self.exp, data["name"], data["operation"])
            if action.startswith("analysis_"):
                store = self.analysis(data["name"], data.get("folder", "segmentations"))
                arguments = {k: v for k, v in data.items() if k not in ("name", "folder")}
                if action == "analysis_selected_editor":
                    result = store.create_selected_review(**arguments)
                    project = Path(result["directory"])
                    key = digest([store.dataset.identity, project.name])[:20]
                    if key not in self.editors:
                        self.editors[key] = ReviewRuns(ReviewStore(Dataset(project), project / "review"))
                    return dict(result, url=f"/editor/{key}/")
                if action == "analysis_suggestions":
                    from .tracking import endpoint_suggestions
                    state = store.state()
                    tracked = state["tracks"].get(arguments.pop("population"))
                    if not tracked or tracked.get("stale"):
                        raise ValueError("Use current reviewed masks before requesting endpoint suggestions")
                    return endpoint_suggestions(tracked["nodes"], masks=store._load(tracked["masks"]), **arguments)
                if action == "analysis_jobs":
                    from .analysis_jobs import jobs
                    return jobs(store)
                if action == "analysis_prepare_job":
                    from .analysis_jobs import prepare
                    return prepare(store, **arguments)
                if action == "analysis_job":
                    from .analysis_jobs import operate
                    return operate(store, **arguments)
                if action == "analysis_state":
                    from .tracking import backend_info
                    import sys
                    return dict(store.state(), history=store.history(), backends=backend_info(), worker_python=sys.executable)
                methods = {"analysis_configure": "configure", "analysis_approve_masks": "approve_masks",
                           "analysis_edit": "edit_track", "analysis_approve_tracks": "approve_tracks",
                           "analysis_review": "review_contact", "analysis_restore": "restore",
                           "analysis_frame": "frame", "analysis_trace": "trace", "analysis_preset": "save_preset",
                           "analysis_alternative": "replace_selected_contour", "analysis_selected_adopt": "adopt_selected_tracking"}
                if action in methods:
                    if action == "analysis_preset":
                        arguments["name"] = arguments.pop("preset")
                    return getattr(store, methods[action])(**arguments)
                if action == "analysis_export":
                    destination = _child(_child(self.workspace, "exports"), arguments.pop("destination"))
                    destination.parent.mkdir(exist_ok=True)
                    return store.export(destination, **arguments)
                raise ValueError("Unknown analysis request")
            if action == "catalogue":
                return self.catalogue()
            if action == "duplicates":
                return self.exp.duplicates()
            if action == "thumbnail":
                frame = self.exp.read(data["id"], frame=data.get("frame", 0))
                size = 384 if "frame" in data else 140
                if self.nk_demo and self.record(data["id"])["channels"] == ["Green excess", "Red"]:
                    step = max(1, (max(frame.shape[1:]) + size - 1) // size)
                    excess, red = frame[:, ::step, ::step]
                    green = np.minimum(red.astype(np.uint16) + excess, 255)
                    pixels = np.stack((red, green, red, np.full_like(red, 255)), axis=-1)
                    return dict(data=encoded(pixels, "u1"), width=red.shape[1], height=red.shape[0], rgba=True)
                return _plane(frame[0], size=size)
            if action == "rescan":
                self.exp.rescan(**data)
            elif action == "groups":
                self.exp.update_groups(data["id"], data["groups"])
            elif action in ("import_csv", "export_csv"):
                path = _child(self.workspace, data["name"])
                if path.suffix.lower() != ".csv":
                    raise ValueError("Use a .csv filename within the workspace")
                if action == "export_csv" and path.exists():
                    raise FileExistsError("Choose a new CSV name")
                getattr(self.exp, action)(path)
            elif action in ("save_recipe", "load_recipe"):
                self.recipes.mkdir(exist_ok=True)
                path = _child(self.recipes, data["name"] + ".json")
                if action == "load_recipe":
                    return read_json(path)
                if path.exists():
                    raise FileExistsError("Choose a new preset name")
                atomic_json(path, data["layers"])
            elif action in ("edit", "open_project", "qc"):
                folder = self.standalone if action == "open_project" else self.projects
                p = _child(folder, data["name"])
                if action == "qc":
                    return read_json(p / "quality.json")
                key = digest([folder.name, p.name])[:20]
                if key not in self.editors:
                    self.editors[key] = ReviewRuns(ReviewStore(Dataset(p), p / "review"))
                return dict(url=f"/editor/{key}/")
            elif action in ("history", "report", "compare", "manifest"):
                d = _child(self.training, data["dataset"])
                if action == "manifest":
                    return read_json(d / "manifest.json")
                if action == "history":
                    return _history(_child(d / "models", data["model"]))
                path = _child(d / "evaluation", data["report"])
                report = read_json(path / "comparison.json")
                if action == "report":
                    return report
                frame = report["frames"][data["index"]]
                pair = [r for r in report["frames"] if r["image"] == frame["image"]]
                def read(root, file):
                    return tifffile.imread(_inside(root, file))
                return dict(raw=_plane(read(d, frame["image"])), reference=_plane(read(d, frame["mask"]), True),
                            predictions={r["model"]: _plane(read(path, r["prediction"]), True) for r in pair},
                            errors={r["model"]: _plane(read(path, r["errors"]), True) for r in pair})
            else:
                raise ValueError("Unknown request")
            return {}

    def close(self):
        self.cancel.set()
        if hasattr(self, "worker"):
            self.worker.join()
        for store in self.analyses.values():
            store.close()
        for editor in self.editors.values():
            for dataset in editor.datasets.values():
                dataset.close()


class StudioSession:
    """Running local workspace. Use as a context manager or call close()."""

    def __init__(self, experiment, port, *, password=None, nk_demo=False):
        studio = self.studio = _Studio(experiment, nk_demo=nk_demo)
        token = secrets.token_urlsafe(32)

        class Handler(_ReviewHandler):
            allow_localhost = False

            def _select_editor(self):
                key, separator, tail = self.path.removeprefix("/editor/").partition("/")
                self.runs = studio.editors.get(key) if separator else None
                if self.runs is None:
                    self.send(404, {"error": "Open the project from Studio first."})
                    return False
                self.path = "/" + tail
                return True

            def get(self):
                if urlsplit(self.path).path.startswith("/scene-export/"):
                    try:
                        parts = urlsplit(self.path).path.removeprefix("/scene-export/").split("/")
                        if len(parts) != 2:
                            raise ValueError("Choose a saved scene export")
                        folder, name = map(unquote, parts)
                        if name not in ("scene.png", "scene.html", "scene_manifest.json"):
                            raise ValueError("Unknown scene file")
                        directory = _child(_child(studio.workspace, "exports"), folder)
                        path = _child(directory, name)
                        manifest = read_json(_child(directory, "scene_manifest.json"))
                        if (not isinstance(manifest, dict) or manifest.get("kind") != "pyvista_scene"
                                or not isinstance(manifest.get("files"), dict)):
                            raise ValueError("Choose a saved scene export")
                        body = path.read_bytes()
                        if name != "scene_manifest.json" and manifest["files"].get(name) != hashlib.sha256(body).hexdigest():
                            raise ValueError("Scene file changed after export")
                        if name != "scene.html":
                            return self.send(200, body, mime="image/png" if name == "scene.png" else "application/json; charset=utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "text/html; charset=utf-8")
                        self.send_header("Content-Length", str(len(body)))
                        self.send_header("Cache-Control", "no-store")
                        self.send_header("X-Content-Type-Options", "nosniff")
                        # Standalone VTK scripts run in an opaque origin without Studio API access.
                        self.send_header("Content-Security-Policy", "sandbox allow-scripts allow-downloads; default-src 'none'; script-src 'unsafe-inline' 'unsafe-eval' blob:; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; worker-src blob:; connect-src 'none'; frame-ancestors 'none'")
                        self.end_headers()
                        self.wfile.write(body)
                    except (ValueError, OSError, KeyError):
                        self.send(404, {"error": "Scene export is missing or changed"})
                    return
                if self.path.startswith("/editor/"):
                    if self._select_editor():
                        super().get()
                    return
                assets = {"/": ("studio.html", "text/html; charset=utf-8"), "/studio.css": ("studio.css", "text/css"),
                          "/operationHelp.js": ("operationHelp.js", "text/javascript"),
                          "/studio.js": ("studio.js", "text/javascript"),
                          "/workflow.js": ("workflow.js", "text/javascript"),
                          "/analysis.js": ("analysis.js", "text/javascript"), "/analysis.css": ("analysis.css", "text/css"), "/icon.png": ("../icon.png", "image/png")}
                if self.path not in assets:
                    return super().get()
                name, mime = assets[self.path]
                body = (Path(__file__).parent / "viewer" / name).read_bytes()
                if self.path == "/":
                    body = body.replace(b"__STUDIO_TOKEN__", token.encode())
                self.send(200, body, mime=mime)

            def post(self):
                if self.path.startswith("/editor/"):
                    if self._select_editor():
                        super().post()
                    return
                if self.headers.get("X-Studio-Token") != token:
                    return self.send(403, {})
                try:
                    size = int(self.headers["Content-Length"])
                    if not 0 < size <= 4 * 1024 * 1024:
                        raise ValueError("Expected a JSON object under 4 MiB")
                    data = json.loads(self.rfile.read(size))
                    if not isinstance(data, dict):
                        raise ValueError("Expected a JSON object")
                    self.send(200, studio.request(self.path.strip("/"), data))
                except Exception as exc:
                    self.send(400, {"error": str(exc) or type(exc).__name__})

        self.server = _local_server(Handler, port, password)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        atexit.register(self.close)

    def close(self):
        """Stop pending work and close any associated local editors."""
        if self.thread.is_alive():
            self.server.shutdown()
            self.server.server_close()
            self.thread.join()
            self.studio.close()
            atexit.unregister(self.close)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def launch_studio(root, *, workspace=None, port=0, open_browser=True, nk_demo=False):
    """Start a local experiment manager on a loopback port and return its session.

    Supply a raw folder or an open Experiment. Use workspace to keep analysis
    outside a read-only source tree. In a notebook keep the session alive.
    Use nk_demo=True only with a dedicated tutorial folder and a separate
    workspace. It enables the NK cell download control.
    """
    exp = root if hasattr(root, "records") else open_experiment(
        root, workspace=workspace, folder_levels=["dataset"] if nk_demo else None)
    session = StudioSession(exp, port, nk_demo=nk_demo)
    if open_browser:
        webbrowser.open(session.url)
    return session
