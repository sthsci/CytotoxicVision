"""Local mask review with immutable inputs and versioned corrections."""
from __future__ import annotations

import base64
import csv
from contextlib import contextmanager
import hashlib
import gzip
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
import json
import math
from io import StringIO
from pathlib import Path
import secrets
import re
import sqlite3
import threading
from urllib.parse import parse_qs, unquote_to_bytes, urlsplit
import uuid
import zlib

import numpy as np
import tifffile

from .common import Conflict, atomic_json, digest, lock, now, read_json, sha256
from .project import Dataset

ROOT = Path(__file__).parent


def encoded(array, dtype="<u4"):
    return base64.b64encode(np.asarray(array, dtype=dtype).tobytes()).decode("ascii")


def audit_csv(payload):
    fields = ["sequence", "revision", "video_id", "frame", "channel", "cell_type", "prediction_run", "prediction_origin",
              "prediction_host", "model", "plan_id", "original_mask_sha256", "saved_mask_sha256",
              "previous_mask_sha256", "reviewer", "timestamp_utc", "saved_at", "action", "description",
              "labels_before", "labels_after", "bbox_yx", "changed_pixels", "changed_pixels_since_previous_save",
              "changed_pixels_from_original", "undo_of", "redo_of", "status", "notes", "details", "objects"]
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    for action in payload["actions"]:
        row = {}
        for key in fields:
            value = action.get(key, "")
            if isinstance(value, (list, dict)):
                value = json.dumps(value, ensure_ascii=False)
            if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                value = "'" + value
            row[key] = value
        writer.writerow(row)
    return output.getvalue()


class ReviewStore:
    def __init__(self, dataset, output):
        self.dataset, self.output = dataset, Path(output).resolve()
        self.output.mkdir(parents=True, exist_ok=True)
        self.database = self.output / "corrections.sqlite3"
        self.export_lock = threading.Lock()
        self.audit_lock = threading.Lock()
        self.preference_lock = threading.Lock()
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS revisions (
                    id INTEGER PRIMARY KEY, request_id TEXT UNIQUE NOT NULL, request_hash TEXT NOT NULL,
                    video TEXT NOT NULL, frame INTEGER NOT NULL, channel INTEGER NOT NULL,
                    original_hash TEXT NOT NULL, mask BLOB NOT NULL, details TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS frame_revisions ON revisions(video,frame,channel,id);
            """)
            previous = db.execute("SELECT value FROM metadata WHERE key='dataset'").fetchone()
            if previous and previous[0] != dataset.identity:
                raise Conflict("This corrections folder belongs to a different project")
            db.execute("INSERT OR IGNORE INTO metadata VALUES ('dataset', ?)", (dataset.identity,))
        self.write_audit()

    def frame_version(self, video, frame, native=False, brightfield=False):
        signature = self.dataset.frame_signature(video, frame)
        with self.connect() as db:
            revision = db.execute("SELECT MAX(id) FROM revisions WHERE video=? AND frame=?", (video, frame)).fetchone()[0]
        return '"' + digest((self.dataset.identity, signature, revision, "native-v1" if native else "display8", brightfield)) + '"'

    def preferences(self):
        path = self.output / "display_preferences.json"
        data = read_json(path) if path.exists() else {"schema_version": 1, "dataset_id": self.dataset.identity, "videos": {}}
        if data.get("schema_version") != 1 or data.get("dataset_id") != self.dataset.identity or not isinstance(data.get("videos"), dict):
            raise Conflict("Display preferences belong to another batch or an unsupported format")
        return data

    def save_preference(self, body):
        video, channel, source, value = body["video"], body["channel"], body["source"], body["value"]
        if video not in self.dataset.by_id or type(channel) is not int or channel not in range(len(self.dataset.display_layers)):
            raise ValueError("Unknown display channel or video")
        if not isinstance(value, dict):
            raise ValueError("Display settings must be an object")
        def number(key, low, high):
            n = value.get(key)
            if type(n) not in (int, float) or not math.isfinite(n) or not low <= n <= high:
                raise ValueError(f"Invalid display setting: {key}")
        if source == "layer":
            if channel >= self.dataset.mask_count:
                if set(value) != {"mode", "imageOpacity"} or value["mode"] not in ("image", "hidden"):
                    raise ValueError("This is an image-only reference layer")
                number("imageOpacity", 0, 1)
            else:
                if set(value) != {"mode", "style", "color", "contourOpacity", "fillOpacity"}:
                    raise ValueError("Incomplete mask display settings")
                if value["mode"] not in ("both", "image", "masks", "hidden") or value["style"] not in ("contours", "filled", "both"):
                    raise ValueError("Unknown mask display mode")
                if not isinstance(value["color"], str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value["color"]):
                    raise ValueError("Invalid mask colour")
                number("contourOpacity", 0, 1)
                number("fillOpacity", 0, 1)
        else:
            if source not in ("raw", "normalized"):
                raise ValueError("Unknown image source for this display channel")
            if set(value) != {"low", "high", "brightness", "contrast"}:
                raise ValueError("Incomplete intensity settings")
            minimum, maximum = self.dataset.metadata["domains"][source]
            number("low", minimum, maximum); number("high", minimum, maximum)
            number("brightness", -.5, .5); number("contrast", .1, 5)
            if value["high"] <= value["low"]:
                raise ValueError("Low intensity must be smaller than high intensity")
        with self.preference_lock, lock(self.output / ".display_preferences.lock", blocking=True):
            data = self.preferences()
            data["videos"].setdefault(video, {}).setdefault(str(channel), {})[source] = value
            data["updated_utc"] = now()
            atomic_json(self.output / "display_preferences.json", data)
        return {"saved": True}

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.database, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def latest(self, db, video, frame, channel):
        return db.execute("SELECT * FROM revisions WHERE video=? AND frame=? AND channel=? ORDER BY id DESC LIMIT 1",
                          (video, frame, channel)).fetchone()

    def plane(self, original, row):
        if row is None:
            return original.copy()
        if row["original_hash"] != hashlib.sha256(original.astype("<u4").tobytes()).hexdigest():
            raise Conflict("Starting masks changed since this correction was saved")
        return np.frombuffer(zlib.decompress(row["mask"]), dtype="<u4").reshape(original.shape).copy()

    def frame(self, video, frame, native=False, brightfield=False):
        original = self.dataset.predictions(video, frame)
        raw, normalized, has_raw = self.dataset.images(video, frame, native=native)
        channels = []
        with self.connect() as db:
            for c in range(self.dataset.mask_count):
                row = self.latest(db, video, frame, c)
                plane = self.plane(original[c], row)
                review = json.loads(row["details"]) if row else {}
                channels.append({"labels": None if native and np.array_equal(plane, original[c]) else encoded(plane),
                                 "original": encoded(original[c]),
                                 "revision": row["id"] if row else 0,
                                 "original_hash": hashlib.sha256(original[c].astype("<u4").tobytes()).hexdigest(),
                                 "review": {"status": review.get("status", "unreviewed"), "objects": review.get("objects", {}),
                                            "notes": review.get("notes", "")}})
        def bounds(images, domain):
            values = []
            for image in images:
                finite = image[np.isfinite(image)]
                values.append(np.percentile(finite, [1, 99.9]).tolist() if finite.size else domain)
            return values
        domains = self.dataset.metadata['domains']
        return {"video": video, "frame": frame, "height": original.shape[1], "width": original.shape[2],
                "channels": channels, "display_count": len(self.dataset.display_layers),
                "raw": encoded(raw, '<f8'), "normalized": encoded(normalized, '<f8') if 'processed' in self.dataset.arrays else None,
                "raw_available": True, "processed_available": 'processed' in self.dataset.arrays,
                "image_encoding": {"raw": 'f8', "normalized": 'f8'},
                "display_bounds": {"raw": bounds(raw, domains['raw']), "normalized": bounds(normalized, domains['normalized'])},
                "intensity_domain": domains, "intensity_units": {"raw": "Source intensity", "normalized": "Processed intensity"}}

    def save(self, body):
        result = self._save(body)
        try:
            self.write_audit()
        except OSError as exc:
            result = {**result, "log_warning": f"The edit is saved in SQLite, but the CSV/JSON log needs refreshing: {exc}"}
        return result

    def _save(self, body):
        video, frame, channel = body["video"], body["frame"], body["channel"]
        self.dataset.check(video, frame, channel)
        if not isinstance(body.get("reviewer"), str) or not 1 <= len(body["reviewer"].strip()) <= 120:
            raise ValueError("Enter your name before saving")
        if body["status"] not in ("unreviewed", "correct", "needs_correction", "corrected"):
            raise ValueError("Invalid review status")
        if not isinstance(body.get("notes", ""), str) or len(body.get("notes", "")) > 10000:
            raise ValueError("Notes must be text (maximum 10,000 characters)")
        if type(body["base_revision"]) is not int or body["base_revision"] < 0:
            raise ValueError("Invalid base revision")
        request_id = str(uuid.UUID(body["request_id"]))
        if not isinstance(body.get("actions"), list) or len(body["actions"]) > 10000:
            raise ValueError("An action journal is required")
        allowed = {"paint", "brush", "erase", "draw_contour", "replace_contour", "split", "merge",
                   "delete_cell", "reset_frame", "undo", "redo", "restore_backup"}
        if any(not isinstance(a, dict) or a.get("action") not in allowed for a in body["actions"]):
            raise ValueError("Unknown editing action in the journal")
        json.dumps(body["actions"], allow_nan=False)
        original = self.dataset.predictions(video, frame)[channel]
        original_hash = hashlib.sha256(original.astype("<u4").tobytes()).hexdigest()
        if body["original_hash"] != original_hash:
            raise Conflict("The starting segmentation changed; reopen this frame")
        payload = base64.b64decode(body["labels"], validate=True)
        if len(payload) != original.size * 4:
            raise ValueError("Edited mask dimensions do not match the frame")
        labels = np.frombuffer(payload, dtype="<u4").reshape(original.shape)
        objects = body.get("objects", {})
        if not isinstance(objects, dict):
            raise ValueError("Invalid object reviews")
        existing = set(np.unique(labels).tolist()) - {0}
        if any(not k.isdecimal() or int(k) not in existing or v not in ("correct", "incorrect", "uncertain") for k, v in objects.items()):
            raise ValueError("Object reviews must refer to labels present in the saved mask")
        request_hash = digest(body)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute("SELECT id,request_hash FROM revisions WHERE request_id=?", (request_id,)).fetchone()
            if prior:
                if prior["request_hash"] != request_hash:
                    raise Conflict("A save identifier was reused for different changes")
                return {"revision": prior["id"], "saved": True}
            latest = self.latest(db, video, frame, channel)
            if body["base_revision"] != (latest["id"] if latest else 0):
                raise Conflict("This frame/channel was saved in another tab. Reload before editing further.")
            previous = self.plane(original, latest)
            changed = int(np.count_nonzero(previous != labels))
            if changed and not body["actions"]:
                raise ValueError("Mask changes require an editing action journal")
            details = {"reviewer": body["reviewer"].strip(), "timestamp_utc": now(), "status": body["status"],
                       "notes": body.get("notes", ""), "objects": objects, "actions": body["actions"],
                       "changed_pixels": changed, "previous_revision": body["base_revision"],
                       "changed_pixels_from_original": int(np.count_nonzero(original != labels)),
                       "saved_mask_sha256": hashlib.sha256(payload).hexdigest(),
                       "previous_mask_sha256": hashlib.sha256(previous.astype("<u4").tobytes()).hexdigest(),
                       "prediction_source": self.dataset.provenance}
            cursor = db.execute("INSERT INTO revisions(request_id,request_hash,video,frame,channel,original_hash,mask,details) VALUES (?,?,?,?,?,?,?,?)",
                (request_id, request_hash, video, frame, channel, original_hash, zlib.compress(payload, 3), json.dumps(details)))
            return {"revision": cursor.lastrowid, "saved": True}

    def history(self, video, frame, channel):
        self.dataset.check(video, frame, channel)
        with self.connect() as db:
            return [{"revision": row["id"], **json.loads(row["details"])} for row in db.execute(
                "SELECT id,details FROM revisions WHERE video=? AND frame=? AND channel=? ORDER BY id DESC", (video, frame, channel))]

    def audit_payload(self, rows):
        actions = []
        for row in rows:
            details = json.loads(row["details"])
            source = details.get("prediction_source", self.dataset.provenance)
            journal = details.get("actions") or [{"action": "review" if not details.get("changed_pixels") else "legacy_save",
                                                  "description": "Saved frame/channel review"}]
            for action in journal:
                actions.append({**action, "sequence": len(actions) + 1, "revision": row["id"],
                    "video_id": row["video"], "frame": row["frame"], "channel": row["channel"],
                    "cell_type": self.dataset.channels[row["channel"]], "prediction_origin": source["label"],
                    "prediction_host": source.get("host"), "prediction_run": source.get("run", self.dataset.run.name),
                    "model": source["model"], "plan_id": self.dataset.identity,
                    "original_mask_sha256": row["original_hash"], "saved_mask_sha256": details.get("saved_mask_sha256"),
                    "previous_mask_sha256": details.get("previous_mask_sha256"), "reviewer": details.get("reviewer"),
                    "saved_at": details.get("timestamp_utc"), "status": details.get("status"), "notes": details.get("notes", ""),
                    "objects": details.get("objects", {}), "changed_pixels_since_previous_save": details.get("changed_pixels"),
                    "changed_pixels_from_original": details.get("changed_pixels_from_original")})
        return {"prediction_source": self.dataset.provenance, "actions": actions, "saved_revisions": len(rows),
                "mask_hash_encoding": "SHA-256 of little-endian uint32 Y,X label pixels, not TIFF file bytes",
                "semantics": "Saved editing actions only. Pixel differences from starting masks are measured at each save; unsaved or discarded previews are excluded."}

    def audit(self, video=None):
        if video is not None and video not in self.dataset.by_id:
            raise ValueError("Unknown video")
        with self.connect() as db:
            query = "SELECT id,video,frame,channel,original_hash,details FROM revisions" + (" WHERE video=?" if video is not None else "") + " ORDER BY id"
            rows = list(db.execute(query, (video,) if video is not None else ()))
            return self.audit_payload(rows)

    def write_audit(self):
        # Logs are derived from the committed SQLite journal and recover on reopening.
        with self.audit_lock, lock(self.output / ".audit.lock", blocking=True):
            payload = self.audit()
            atomic_json(self.output / "correction_log.json", payload)
            temporary = self.output / "correction_log.csv.partial"
            temporary.write_text(audit_csv(payload))
            temporary.replace(self.output / "correction_log.csv")

    def export(self, video_id):
        if video_id not in self.dataset.by_id:
            raise ValueError("Unknown video")
        video = self.dataset.by_id[video_id]
        frames = self.dataset.frames[video_id]
        if not frames:
            raise ValueError("No frames to export")
        with self.export_lock, self.connect() as db:
            db.execute("BEGIN")
            rows = [dict(row) for row in db.execute("SELECT * FROM revisions WHERE video=? ORDER BY id", (video_id,))]
            latest = {(r["frame"], r["channel"]): r for r in rows}
            export_id = uuid.uuid4().hex[:12]
            stage = self.output / "exports" / (export_id + ".partial")
            final = self.output / "exports" / export_id
            stage.mkdir(parents=True)
            expected = []

            def planes():
                for t in frames:
                    masks = self.dataset.predictions(video_id, t)
                    for c in range(self.dataset.mask_count):
                        plane = self.plane(masks[c], latest.get((t, c))).astype(np.uint32)
                        expected.append(hashlib.sha256(plane.astype("<u4").tobytes()).hexdigest())
                        yield plane

            shape = (len(frames), self.dataset.mask_count, video["sizes"]["Y"], video["sizes"]["X"])
            tifffile.imwrite(stage / "masks_corrected.tif", data=planes(), shape=shape, dtype=np.uint32,
                             photometric="minisblack", compression="zlib", bigtiff=True, metadata={"axes": "TCYX"})
            with tifffile.TiffFile(stage / "masks_corrected.tif") as saved:
                if len(saved.pages) != len(expected):
                    raise RuntimeError("Export has the wrong number of planes")
                for page, checksum in zip(saved.pages, expected):
                    if hashlib.sha256(page.asarray().astype("<u4").tobytes()).hexdigest() != checksum:
                        raise RuntimeError("Export pixel verification failed")
            manifest = {"dataset_id": self.dataset.identity, "video_id": video_id, "created_utc": now(),
                        "prediction_source": self.dataset.provenance,
                        "axes": "TCYX", "shape": list(shape), "dtype": "uint32", "channels": self.dataset.channels,
                        "source_frame_indices": frames, "elapsed_s": [video["elapsed_s"][t] for t in frames],
                        "pixel_size_um": video["pixel_size_um"], "all_source_frames": frames == list(range(video["stored_frame_count"])),
                        "mask_sha256": sha256(stage / "masks_corrected.tif"),
                        "semantics": "Full replacement masks, including intentional zero-valued deletions; labels are frame-local, not track IDs.",
                        "saved_revisions": [{"frame": t, "channel": c, "revision": row["id"], "original_hash": row["original_hash"]} for (t, c), row in latest.items()]}
            atomic_json(stage / "manifest.json", manifest)
            atomic_json(stage / "edit_history.json", [{k: v for k, v in row.items() if k not in ("mask", "request_hash")} for row in rows])
            audit = self.audit_payload(rows)
            atomic_json(stage / "correction_log.json", audit)
            (stage / "correction_log.csv").write_text(audit_csv(audit))
            stage.rename(final)
            return {"export_id": export_id, "directory": str(final), "mask": str(final / "masks_corrected.tif"), "manifest": str(final / "manifest.json"),
                    "frames": len(frames), "all_source_frames": manifest["all_source_frames"]}


class ReviewRuns:
    """Resolve explicit batch IDs; never change a process-wide active batch."""
    def __init__(self, store, discover=False, output_root=None):
        self.token = secrets.token_urlsafe(32)
        self.default = digest([str(store.dataset.run), store.dataset.identity])[:20]
        self.datasets = {self.default: store.dataset}
        self.stores = {self.default: store}
        self.root = store.dataset.run.parent if discover else None
        self.output_root = Path(output_root) if output_root else None
        self.guard = threading.Lock()

    def catalog(self):
        errors = []
        with self.guard:
            paths = sorted(self.root.iterdir()) if self.root else [d.run for d in self.datasets.values()]
            local = {}
            for path in paths:
                if path.is_symlink() or not path.is_dir() or not any((path / name).is_file() for name in ("project.json",)):
                    continue
                try:
                    dataset = next((d for d in self.datasets.values() if d.run == path.resolve()), None) or Dataset(path)
                    if not any(dataset.frames.values()):
                        continue
                    key = digest([str(dataset.run), dataset.identity])[:20]
                    local[key] = dataset
                    if key in self.stores:
                        self.stores[key].dataset = dataset
                except (ValueError, KeyError, OSError) as exc:
                    errors.append({"name": path.name, "reason": str(exc)})
            self.datasets = local
            self.stores = {key: store for key, store in self.stores.items() if key in local}
            if self.default not in local:
                self.default = next(iter(local), None)
            batches = []
            for key, dataset in self.datasets.items():
                frames = sum(len(t) for t in dataset.frames.values())
                batches.append({"id": key, "name": dataset.run.name, "prediction_source": dataset.provenance,
                                "available": bool(frames), "available_frames": frames,
                                "videos": sum(bool(t) for t in dataset.frames.values()),
                                "expected_frames": sum(len(v.get("frames", v.get("sample_frames", []))) for v in dataset.videos)})
            return {"default_run": self.default, "runs": sorted(batches, key=lambda b: (b["id"] != self.default, b["name"])), "unavailable": errors}

    def get(self, key=None):
        key = self.default if key is None else key
        with self.guard:
            if key not in self.datasets or not self.datasets[key].run.is_dir() or not any(self.datasets[key].frames.values()):
                raise ValueError("Unknown batch or no local masks available for this batch")
            if key not in self.stores:
                dataset = self.datasets[key]
                output = self.output_root / key if self.output_root else dataset.run / "review"
                self.stores[key] = ReviewStore(dataset, output)
            return key, self.stores[key]


def _local_server(handler, port, password=None):
    address = "127.0.0.1"
    if password is not None:
        if len(password) < 16:
            raise ValueError("CV_PASSWORD must have at least 16 characters.")
        address = "0.0.0.0"
    server = ThreadingHTTPServer((address, port), handler)
    server.password = password
    server.session_token = secrets.token_urlsafe(32)
    return server


class _ReviewHandler(BaseHTTPRequestHandler):
    runs = None
    allow_localhost = True

    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("Referrer-Policy", "no-referrer")
        super().end_headers()

    def _allowed(self):
        port = self.server.server_port
        password = self.server.password
        host = self.headers.get("Host", "")
        hosts = {f"127.0.0.1:{port}"}
        if self.allow_localhost or password is not None:
            hosts.add(f"localhost:{port}")
        peer = ip_address(self.client_address[0])
        if (not (peer.is_loopback or (password is not None and peer.is_private))
                or host not in hosts or len(self.headers.get_all("Host", [])) != 1
                or len(self.headers.get_all("Origin", [])) > 1
                or self.headers.get("Origin") not in (None, "http://" + host)):
            self.send(403, {"error": "Local access only"})
            return False
        if password is None:
            return True
        key = f"cv_session_{port}"
        if self.command == "GET":
            if self.path == "/healthz":
                self.send(200, {"ok": True})
                return False
            if self.path.startswith("/login/"):
                supplied = unquote_to_bytes(self.path.removeprefix("/login/"))
                if not secrets.compare_digest(supplied, password.encode()):
                    self.send(403, {"error": "Invalid local sign-in link"})
                    return False
                self.send_response(303)
                self.send_header("Location", "/")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Set-Cookie", f"{key}={self.server.session_token}; Path=/; HttpOnly; SameSite=Strict")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return False
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except CookieError:
            pass
        if key in cookie and secrets.compare_digest(cookie[key].value.encode(), self.server.session_token.encode()):
            return True
        expected = b"Basic " + base64.b64encode(("cv:" + password).encode())
        if secrets.compare_digest(self.headers.get("Authorization", "").encode(), expected):
            return True
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="CytotoxicVision", charset="UTF-8"')
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()
        return False

    def do_GET(self):
        if self._allowed():
            self.get()

    def do_POST(self):
        if self._allowed():
            self.post()

    def send(self, status, data, mime="application/json", etag=None, filename=None):
        body = json.dumps(data, allow_nan=False).encode() if mime == "application/json" else data
        compressed = len(body) > 1024 and "gzip" in self.headers.get("Accept-Encoding", "")
        if compressed:
            body = gzip.compress(body, compresslevel=1, mtime=0)
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Vary", "Accept-Encoding")
        if compressed:
            self.send_header("Content-Encoding", "gzip")
        if etag:
            self.send_header("ETag", etag)
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def get(self):
        parsed, query = urlsplit(self.path), parse_qs(urlsplit(self.path).query)
        try:
            assets = {"/": ("index.html", "text/html; charset=utf-8"), "/app.js": ("app.js", "text/javascript"),
                      "/editor.js": ("editor.js", "text/javascript"), "/cache.js": ("cache.js", "text/javascript"),
                      "/display.js": ("display.js", "text/javascript"),
                      "/icon.png": ("../icon.png", "image/png"), "/style.css": ("style.css", "text/css")}
            if parsed.path in assets:
                name, mime = assets[parsed.path]
                return self.send(200, (ROOT / "viewer" / name).read_bytes(), mime)
            if self.runs is None:
                return self.send(404, {"error": "Not found"})
            if parsed.path == "/api/runs":
                return self.send(200, self.runs.catalog())
            run_id, selected = self.runs.get(query.get("run", [None])[0])
            if parsed.path == "/api/catalog":
                return self.send(200, {**selected.dataset.catalog(), "token": self.runs.token, "run_id": run_id,
                                       "review_directory": str(selected.output)})
            if parsed.path == "/api/preferences":
                return self.send(200, selected.preferences())
            if parsed.path == "/api/frame":
                video, frame = query["video"][0], int(query["frame"][0])
                native = query.get("native") == ["1"]
                brightfield = query.get("bf") == ["1"]
                etag = selected.frame_version(video, frame, native=native, brightfield=brightfield)
                if self.headers.get("If-None-Match") == etag:
                    self.send_response(304)
                    self.send_header("ETag", etag)
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    return
                data = selected.frame(video, frame, native=native, brightfield=brightfield)
                return self.send(200, data, etag=etag if etag == selected.frame_version(video, frame, native=native, brightfield=brightfield) else None)
            if parsed.path == "/api/correction-log":
                payload = selected.audit(query.get("video", [None])[0])
                if query.get("format") == ["csv"]:
                    return self.send(200, audit_csv(payload).encode(), "text/csv; charset=utf-8", filename="correction_log.csv")
                return self.send(200, payload, filename="correction_log.json" if query.get("download") == ["1"] else None)
            if parsed.path == "/api/history":
                return self.send(200, selected.history(query["video"][0], int(query["frame"][0]), int(query["channel"][0])))
            if parsed.path == "/api/export-file":
                export_id, name = query["id"][0], query["file"][0]
                if len(export_id) != 12 or any(c not in "0123456789abcdef" for c in export_id):
                    raise ValueError("Unknown export")
                if name not in ("masks_corrected.tif", "manifest.json", "edit_history.json", "correction_log.json", "correction_log.csv"):
                    raise ValueError("Unknown export file")
                path = selected.output / "exports" / export_id / name
                with path.open("rb") as handle:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Length", str(path.stat().st_size))
                    self.send_header("Content-Disposition", f'attachment; filename="{name}"')
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()
                    for block in iter(lambda: handle.read(1024 * 1024), b""):
                        self.wfile.write(block)
                return
            return self.send(404, {"error": "Not found"})
        except Conflict as exc:
            self.send(409, {"error": str(exc)})
        except (ValueError, KeyError, OSError) as exc:
            self.send(400, {"error": str(exc)})

    def post(self):
        if self.headers.get("X-Review-Token") != self.runs.token:
            return self.send(403, {"error": "Open the editor locally before saving"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 128 * 1024 * 1024 or not self.headers.get("Content-Type", "").startswith("application/json"):
                raise ValueError("Expected a JSON request smaller than 128 MiB")
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object")
            _, selected = self.runs.get(body.get("run"))
            if self.path == "/api/preferences":
                return self.send(200, selected.save_preference(body))
            if self.path == "/api/save":
                return self.send(200, selected.save(body))
            if self.path == "/api/export":
                return self.send(200, selected.export(body["video"]))
            self.send(404, {"error": "Not found"})
        except Conflict as exc:
            self.send(409, {"error": str(exc)})
        except (ValueError, KeyError, OSError, TypeError, sqlite3.Error) as exc:
            self.send(400, {"error": str(exc)})


def make_server(store, port=0, runs=None, *, password=None):
    class Handler(_ReviewHandler):
        pass

    Handler.runs = runs or ReviewRuns(store)
    return _local_server(Handler, port, password)
