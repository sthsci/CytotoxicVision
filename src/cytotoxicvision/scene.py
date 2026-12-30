"""PyVista scenes of measured XY masks, trajectories and contact evidence.

Cell footprints retain their pixel boundaries. The constant extrusion is a
presentation choice and never represents cell depth or three-dimensional shape.
VTK rendering belongs on a process's main thread; Studio invokes this module in
an isolated child process and adopts the completed bundle after revision checks.
"""
from collections import defaultdict
from html import escape
from html.parser import HTMLParser
from importlib.metadata import version
import json
from pathlib import Path
import sys
import threading

import numpy as np

from .common import atomic_json, sha256
from .tracking import detections, validate_nodes


COLOURS = {"A": "#2779b2", "B": "#ca7048"}
CONTACT_COLOURS = {"confirmed": "#967000", "unreviewed": "#7b8796", "uncertain": "#a768a4"}
DISCLAIMER = "2D masks with display-only thickness. Cell depth is not measured."


def _integer(value, name, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer from {low} to {high}")
    return value


def _text(value, default):
    value = default if value is None else value
    if not isinstance(value, str) or len(value) > 200 or any(ord(c) < 32 for c in value):
        raise ValueError("Scene names must be text without control characters, up to 200 characters")
    return value


def _prepare(state, masks, frame, view, width, height, transparent):
    if not isinstance(state, dict):
        raise ValueError("Supply a saved analysis state")
    masks = np.asanyarray(masks)
    if masks.ndim != 4 or masks.shape[1] != 2 or min(masks.shape) < 1 or masks.dtype.kind not in "ui":
        raise ValueError("Scene masks must be a nonempty TCYX integer array with populations A and B")
    if masks.dtype.kind == "i" and np.any(masks < 0) or np.max(masks) > np.iinfo(np.uint32).max:
        raise ValueError("Scene masks must contain unsigned 32-bit label values")
    _integer(frame, "frame", 0, len(masks) - 1)
    _integer(width, "width", 256, 4096)
    _integer(height, "height", 256, 4096)
    if width * height > 24_000_000:
        raise ValueError("Choose a scene image of at most 24 million pixels")
    if view not in ("top", "oblique") or type(transparent) is not bool:
        raise ValueError("Choose top or oblique view and an explicit transparent setting")
    metadata = state.get("metadata", {})
    spacing = metadata.get("pixel_size_yx_um")
    if spacing is None and metadata.get("pixel_size_um") is not None:
        spacing = [metadata["pixel_size_um"]] * 2
    units = "pixels" if spacing is None else "um"
    spacing = np.asarray([1., 1.] if spacing is None else spacing, dtype=float)
    if spacing.shape != (2,) or not np.isfinite(spacing).all() or min(spacing) <= 0:
        raise ValueError("Pixel spacing must contain two finite positive Y, X values")
    spacing = spacing.tolist()
    source_frames = state.get("source_frames", list(range(len(masks))))
    if (not isinstance(source_frames, list) or len(source_frames) != len(masks)
            or any(type(f) is not int or f < 0 for f in source_frames)
            or any(b <= a for a, b in zip(source_frames, source_frames[1:]))):
        raise ValueError("Source frame indices must be increasing and match the masks")
    times = metadata.get("timestamps_s")
    times = [None] * len(masks) if times is None else times
    if (not isinstance(times, list) or len(times) != len(masks)
            or any(t is not None and (isinstance(t, bool) or not isinstance(t, (int, float)) or not np.isfinite(t)) for t in times)):
        raise ValueError("Known acquisition times must be finite and match the masks")
    known = [t for t in times if t is not None]
    if any(b < a for a, b in zip(known, known[1:])):
        raise ValueError("Known acquisition times must not decrease")
    populations = state.get("populations", [])
    if len(populations) != 2 or [p.get("id") for p in populations] != ["A", "B"]:
        raise ValueError("Configure populations A and B before exporting a scene")
    names = {p["id"]: _text(p.get("name"), "Population " + p["id"]) for p in populations}
    tracks, current = state.get("tracks", {}), {}
    trails = []
    for channel, population in enumerate(("A", "B")):
        tracked = tracks.get(population, {})
        if tracked.get("stale") or tracked.get("status") != "approved":
            raise ValueError("Approve the current tracks for both populations before exporting a scene")
        nodes = validate_nodes(tracked.get("nodes", []), masks[:, channel])
        lookup = {(n["frame"], n["label"]): n for n in nodes}
        for measured in detections(masks[frame:frame + 1, channel]):
            node = lookup[frame, measured["label"]]
            if not np.allclose([node["x"], node["y"]], [measured["x"], measured["y"]], rtol=0, atol=1e-6):
                raise ValueError("Tracked centroids do not match the current mask geometry")
            cell_id = f"{population}:{node['track']}"
            current[cell_id] = dict(node, population=population, cell_id=cell_id, area_pixels=measured["area"])
        grouped = defaultdict(list)
        for node in nodes:
            if not 0 <= node["frame"] < len(masks) or not (0 <= node["x"] < masks.shape[3] and 0 <= node["y"] < masks.shape[2]):
                raise ValueError("A detection lies outside the selected movie")
            if node["frame"] <= frame:
                grouped[node["track"]].append(node)
        for track_id, group in sorted(grouped.items()):
            run = []
            for node in sorted(group, key=lambda n: n["frame"]):
                if run and source_frames[node["frame"]] != source_frames[run[-1]["frame"]] + 1:
                    if len(run) > 1:
                        trails.append(dict(cell_id=f"{population}:{track_id}", population=population, nodes=run))
                    run = []
                run.append(node)
            if len(run) > 1:
                trails.append(dict(cell_id=f"{population}:{track_id}", population=population, nodes=run))
    contacts = state.get("contacts")
    if contacts is not None and contacts.get("stale"):
        raise ValueError("Contact evidence is stale; update it before exporting a scene")
    links = []
    if contacts:
        evidence = {(row.get("cell_a"), row.get("cell_b")): row for row in contacts.get("measurements", []) if row.get("frame") == frame}
        for episode in contacts.get("episodes", []):
            status = episode.get("contact")
            pair = episode.get("cell_a"), episode.get("cell_b")
            if (status not in CONTACT_COLOURS or episode.get("needs_review") or any(cell not in current for cell in pair)
                    or not episode["start_frame"] <= frame <= episode["end_frame"]):
                continue
            measured = evidence.get(pair, {})
            manually_observed = status == "confirmed" and (episode.get("origin") == "manual" or episode.get("boundary_basis") == "manual")
            if status == "confirmed":
                if frame not in episode.get("observed_frames", []) and measured.get("contact_candidate") is not True and not manually_observed:
                    continue
            elif measured.get("contact_candidate") is not True:
                continue
            links.append(dict(id=episode["id"], cell_a=pair[0], cell_b=pair[1], contact=status,
                              basis="reviewed episode" if status == "confirmed" else "current detector evidence",
                              origin=episode.get("origin"), distance=measured.get("distance"),
                              distance_units=measured.get("distance_units")))
    return dict(masks=masks, spacing=spacing, units=units, source_frames=source_frames, times=times,
                names=names, current=current, trails=trails, links=links,
                name=_text(metadata.get("name"), "Microscopy field"))


def _mask_mesh(pv, plane, label, spacing, thickness):
    """Extract exact pixel-cell faces; thresholding retains every hole and edge."""
    ys, xs = np.nonzero(plane == label)
    y0, y1, x0, x1 = int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max())
    crop = plane[y0:y1 + 1, x0:x1 + 1] == label
    sy, sx = spacing
    grid = pv.ImageData(dimensions=(crop.shape[1] + 1, crop.shape[0] + 1, 2),
                        spacing=(sx, sy, thickness), origin=((x0 - .5) * sx, -(y1 + .5) * sy, 0))
    grid.cell_data["inside"] = crop[::-1].ravel().astype(np.uint8)
    mesh = grid.threshold(.5, scalars="inside").extract_surface(algorithm="dataset_surface")
    mesh.clear_data()
    return mesh


def _line(pv, points):
    points = np.asarray(points, dtype=float)
    mesh = pv.PolyData(points)
    mesh.lines = np.r_[len(points), np.arange(len(points))]
    return mesh


def _label(pv, plotter, text, centre, size, colour="#233b52", background=False):
    mesh = pv.Text3D(text, depth=0, height=size, center=centre)
    if background:
        plate = pv.Plane(center=np.asarray(centre) - [0, 0, size * .02], direction=(0, 0, 1),
                         i_size=mesh.bounds[1] - mesh.bounds[0] + size * .5, j_size=size * 1.5)
        plotter.add_mesh(plate, color="#ffffff", lighting=False, pickable=False)
    plotter.add_mesh(mesh, color=colour, lighting=False, pickable=False)


def _nice_scale(width):
    target = width / 5
    power = 10 ** np.floor(np.log10(target))
    return float(max(value * power for value in (1, 2, 5) if value * power <= target))


class _OfflineHTML(HTMLParser):
    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if value and (key == "src" or key == "href" and tag == "link"):
                if not value.startswith(("data:", "blob:", "#")):
                    raise ValueError("The interactive scene contains an external resource")


def _html(plotter, prepared, description, caption, destination):
    from trame_pyvista.jupyter import elegantly_launch
    elegantly_launch(host="127.0.0.1")
    page = plotter.trame.export_html(None).getvalue()
    if "OfflineLocalView.load" not in page or "<html" not in page.lower():
        raise RuntimeError("PyVista did not produce an offline interactive scene")
    _OfflineHTML().feed(page)
    legend = " ".join(f'<span style="color:{COLOURS[p]}">{p}: {escape(prepared["names"][p])}</span>' for p in ("A", "B"))
    visible_cells = sorted(prepared["current"])
    cells = ", ".join(visible_cells[:8]) or "No detections in this frame"
    if len(visible_cells) > 8:
        cells += f"; {len(visible_cells) - 8} more cells in the scene and metadata"
    links = prepared["links"]
    contacts = "; ".join(f'{link["cell_a"]} + {link["cell_b"]}: {link["contact"]}' for link in links[:3]) or "No displayed contact links"
    if len(links) > 3:
        contacts += f"; {len(links) - 3} more links in the scene and metadata"
    overlay = f'''<style>
html,body{{margin:0;height:100%;overflow:hidden;background:#f7f9fc}}
body{{display:grid;grid-template-rows:auto minmax(0,1fr) auto}}
#cv-scene-view{{grid-row:2;position:relative;min-height:0;min-width:0;overflow:hidden}}
#cv-scene-caption{{grid-row:1;padding:14px 22px 8px;max-height:24vh;overflow:auto;font:14px/1.45 system-ui,sans-serif;color:#18334b}}
#cv-scene-return{{float:right;color:#2779b2;margin-left:12px}}
#cv-scene-caption strong{{font-size:22px}} #cv-scene-caption span{{margin-right:20px}}
#cv-scene-footer{{grid-row:3;padding:8px 22px 14px;max-height:29vh;overflow:auto;font:13px/1.4 system-ui,sans-serif;color:#18334b;background:#fff}}
@media(max-width:600px), (max-height:560px){{#cv-scene-caption{{padding:8px 12px 6px;font-size:11px}}#cv-scene-caption strong{{font-size:16px}}#cv-scene-footer{{padding:6px 12px 8px;font-size:11px}}}}
</style>
<header id="cv-scene-caption"><button id="cv-scene-return" type="button" hidden>Return to Studio</button><strong>{escape(prepared['name'])}</strong><br>{escape(caption)}<br>{legend}</header>
<footer id="cv-scene-footer"><strong>{DISCLAIMER}</strong><br>{escape(description)}<br>Cells: {escape(cells)}<br>{escape(contacts)}<br>Drag to rotate; Shift-drag to pan; scroll to zoom. This snapshot runs offline.</footer>'''
    # The VTK viewer clears its container; captions remain outside its viewport.
    canvas = '<div id="cv-scene-view" class="content"></div>'
    navigation = """<script>
if (["http:", "https:"].includes(location.protocol) && location.pathname.startsWith("/scene-export/")) {
  const back = document.getElementById("cv-scene-return");
  back.hidden = false;
  back.onclick = () => history.length > 1 ? history.back() : window.close();
}
</script>"""
    # Keep standalone file:// exports offline too; the upstream bundle creates
    # optional favicon links dynamically after the static resource check.
    policy = ("default-src 'none'; script-src 'unsafe-inline' 'unsafe-eval' blob:; "
              "style-src 'unsafe-inline'; img-src data: blob:; font-src data:; "
              "worker-src blob:; connect-src 'none'")
    if "<head>" not in page:
        raise RuntimeError("PyVista did not produce the expected HTML document head")
    page = page.replace("<head>", '<head><meta http-equiv="Content-Security-Policy" content="' + escape(policy, quote=True) + '">', 1)
    page = page.replace("</body>", canvas + overlay + navigation + "</body>")
    (destination / "scene.html").write_text(page, encoding="utf-8")


def render_scene(state, masks, destination, *, frame=0, view="oblique", width=1600, height=1200, transparent=False):
    """Write a PNG, offline interactive HTML and a companion VTK geometry bundle.

    ``masks`` has TCYX axes, with populations A and B along C. XY positions use
    the saved calibration or pixels; scene Y is the negative source row. Trails
    stop at the selected frame and are broken at unobserved acquisition frames.
    The output directory must be new or empty. Optional rendering imports occur
    only here, so analysis and headless workers do not require VTK.
    """
    if threading.current_thread() is not threading.main_thread():
        raise RuntimeError("Run the scene renderer in a child process on its main thread")
    prepared = _prepare(state, masks, frame, view, width, height, transparent)
    destination = Path(destination)
    if destination.is_symlink() or destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
        raise FileExistsError("Choose a new or empty scene destination")
    try:
        import pyvista as pv
        import trame_pyvista  # noqa: F401
    except ImportError as exc:
        raise ImportError("Install cytotoxicvision[visualization] for PyVista PNG and interactive scene export") from exc
    destination.mkdir(parents=True, exist_ok=True)
    sy, sx = prepared["spacing"]
    movie_height, movie_width = masks.shape[-2:]
    extent_x, extent_y = movie_width * sx, movie_height * sy
    extent = max(extent_x, extent_y)
    thickness = max(min(sx, sy) * .6, extent * .008)
    lift = thickness * 1.07
    centre = ((movie_width - 1) * sx / 2, -(movie_height - 1) * sy / 2, thickness / 2)
    text_size = extent * .019
    def position(node, z=lift):
        return [node["x"] * sx, -node["y"] * sy, z]
    source_frame = prepared["source_frames"][frame]
    time = prepared["times"][frame]
    caption = f"Source frame {source_frame} | Local frame {frame} | " + ("Time unavailable" if time is None else f"Time {time:g} s") + f" | Revision {state.get('revision', 0)}"
    description = f"XY in {prepared['units']}; source rows increase downwards. Trails end at this frame and break at missing observations."
    plotter = pv.Plotter(off_screen=True, window_size=[width, height])
    bundle = pv.MultiBlock()
    cells = []
    try:
        plotter.set_background("#f7f9fc")
        plotter.enable_parallel_projection()
        plotter.enable_anti_aliasing("ssaa")
        for cell_id, node in sorted(prepared["current"].items()):
            population = node["population"]
            mesh = _mask_mesh(pv, masks[frame, "AB".index(population)], node["label"], prepared["spacing"], thickness)
            mesh.field_data["cell_id"] = np.array([cell_id])
            mesh.field_data["population"] = np.array([population])
            mesh.field_data["label"] = np.array([node["label"]], np.uint32)
            mesh.field_data["source_frame"] = np.array([source_frame], np.int64)
            mesh.field_data["geometry_note"] = np.array([DISCLAIMER])
            bundle[cell_id.replace(":", "_")] = mesh
            plotter.add_mesh(mesh, color=COLOURS[population], smooth_shading=False, ambient=.35, diffuse=.65, specular=.12)
            label_position = [node["x"] * sx, mesh.bounds[3] + text_size, thickness * 1.15]
            _label(pv, plotter, cell_id, label_position, text_size, background=True)
            cells.append(dict(cell_id=cell_id, population=population, label=node["label"], track=node["track"],
                              centroid_pixels=[node["x"], node["y"]], centroid_xy=position(node)[:2],
                              area_pixels=node["area_pixels"], bounds_xy=list(mesh.bounds[:4])))
        trail_records = []
        for i, trail in enumerate(prepared["trails"]):
            points = [position(node, thickness * 1.03) for node in trail["nodes"]]
            mesh = _line(pv, points)
            mesh.field_data["cell_id"] = np.array([trail["cell_id"]])
            bundle[f"trail_{i}"] = mesh
            plotter.add_mesh(mesh, color=COLOURS[trail["population"]], line_width=3, opacity=.65, lighting=False)
            trail_records.append(dict(cell_id=trail["cell_id"], frames=[n["frame"] for n in trail["nodes"]],
                                      source_frames=[prepared["source_frames"][n["frame"]] for n in trail["nodes"]]))
        for i, link in enumerate(prepared["links"]):
            a, b = (np.asarray(position(prepared["current"][cell], thickness * 1.3)) for cell in (link["cell_a"], link["cell_b"]))
            mesh = _line(pv, [a, b])
            mesh.field_data["episode_id"] = np.array([link["id"]])
            mesh.field_data["contact_status"] = np.array([link["contact"]])
            bundle[f"contact_{i}"] = mesh
            colour = CONTACT_COLOURS[link["contact"]]
            if link["contact"] == "confirmed":
                plotter.add_mesh(mesh, color=colour, line_width=5, lighting=False)
            else:
                for start in np.arange(0, 1, .16):
                    plotter.add_mesh(_line(pv, [a + start * (b - a), a + min(start + .09, 1) * (b - a)]), color=colour, line_width=4, lighting=False)
            status = "proposal" if link["contact"] == "unreviewed" else link["contact"]
            _label(pv, plotter, status, (a + b) / 2 + [0, text_size, thickness * .2], text_size * .7, colour, background=True)
        left, right = -.5 * sx, (movie_width - .5) * sx
        bottom, top = -(movie_height - .5) * sy, .5 * sy
        border = _line(pv, [[left, bottom, 0], [right, bottom, 0], [right, top, 0], [left, top, 0], [left, bottom, 0]])
        plotter.add_mesh(border, color="#b4c3d2", line_width=1.5, lighting=False)
        scale = _nice_scale(extent_x)
        anchor = np.array([left + extent_x * .06, bottom - extent_y * .06, 0])
        plotter.add_mesh(_line(pv, [anchor, anchor + [scale, 0, 0]]), color="#233b52", line_width=4, lighting=False)
        for offset in (0, scale):
            plotter.add_mesh(_line(pv, [anchor + [offset, -extent_y * .008, 0], anchor + [offset, extent_y * .008, 0]]), color="#233b52", line_width=2, lighting=False)
        _label(pv, plotter, f"{scale:g} {prepared['units']}", anchor + [scale / 2, -text_size * 1.25, 0], text_size * .7)
        margin = max(8, round(width * .026))
        font = max(6, int(width / 110))
        title_font = max(8, int(width / 67))
        y_text = height - margin - title_font * 2
        title_limit = max(16, int((width - 2 * margin) / (title_font * 1.25)))
        title = prepared["name"] if len(prepared["name"]) <= title_limit else prepared["name"][:title_limit - 3] + "..."
        plotter.add_text(title, position=(margin, y_text), font_size=title_font, color="#18334b")
        y_text -= font * 2.7
        display_caption = caption if width >= 800 else f"Source {source_frame} / Local {frame} / " + ("time unavailable" if time is None else f"{time:g} s")
        plotter.add_text(display_caption, position=(margin, y_text), font_size=font, color="#40566a")
        name_limit = max(16, int((width - 2 * margin) / (font * 1.25)))
        for population in ("A", "B"):
            y_text -= font * 2.5
            name = f"{population}: {prepared['names'][population]}"
            name = name if len(name) <= name_limit else name[:name_limit - 3] + "..."
            plotter.add_text(name, position=(margin, y_text), font_size=font, color=COLOURS[population])
        footer = DISCLAIMER + "\n" + description if width >= 800 else f"2D display-only thickness.\nXY in {prepared['units']}; depth not measured."
        plotter.add_text(footer, position=(margin, max(8, round(height * .025))), font_size=max(6, int(width / 133)), color="#40566a")
        if view == "top":
            plotter.camera_position = [(centre[0], centre[1], extent * 2), centre, (0, 1, 0)]
        else:
            plotter.camera_position = [(centre[0] + extent * .45, centre[1] - extent * .75, extent * 1.65), centre, (0, 1, 0)]
        plotter.reset_camera()
        plotter.camera.zoom(1.05)
        plotter.screenshot(destination / "scene.png", transparent_background=transparent, return_img=False)
        _html(plotter, prepared, description, caption, destination)
        if bundle.n_blocks:
            bundle.field_data["geometry_note"] = np.array([DISCLAIMER])
            bundle.save(destination / "scene.vtm")
        result = dict(schema_version=1, renderer="PyVista", revision=state.get("revision"), frame=frame,
                      source_frame=source_frame, time_s=time, source_z=state.get("z"), view=view,
                      width=width, height=height, transparent_png=transparent, title=prepared["name"],
                      coordinate_units=prepared["units"], pixel_size_yx=prepared["spacing"],
                      coordinate_system="X = source column * X spacing; Y = -source row * Y spacing",
                      geometry_note=DISCLAIMER, display_thickness=thickness, depth_is_measured=False,
                      scale_bar_length=scale, trail_scope="past and current observations, split at acquisition gaps",
                      populations=[dict(id=p, name=prepared["names"][p], colour=COLOURS[p]) for p in ("A", "B")],
                      cells=cells, trails=trail_records, contacts=prepared["links"],
                      interactive=dict(self_contained=True, network_required=False, controls="Drag to rotate; Shift-drag to pan; scroll to zoom"),
                      versions={name: version(name) for name in ("pyvista", "vtk", "trame", "trame-pyvista", "trame-vtk")})
        result["files"] = [dict(path=path.relative_to(destination).as_posix(), bytes=path.stat().st_size, sha256=sha256(path))
                           for path in sorted(destination.rglob("*")) if path.is_file()]
        atomic_json(destination / "render_metadata.json", result)
        return result
    finally:
        plotter.close()


def main(argv=None):
    """Render one validated local request; never load pickled numerical data."""
    arguments = sys.argv[1:] if argv is None else argv
    if len(arguments) != 1:
        raise ValueError("Use python -m cytotoxicvision.scene request.json")
    request_path = Path(arguments[0])
    if request_path.is_symlink() or request_path.stat().st_size > 64 * 1024 * 1024:
        raise ValueError("Choose a regular scene request JSON of at most 64 MB")
    request = json.loads(request_path.read_text(encoding="utf-8"))
    allowed = {"state", "masks", "destination", "frame", "view", "width", "height", "transparent"}
    if not isinstance(request, dict) or set(request) - allowed or not {"state", "masks", "destination"} <= request.keys():
        raise ValueError("Scene requests need state, masks, destination and supported rendering settings")
    path, destination = Path(request["masks"]), Path(request["destination"])
    if not path.is_absolute() or path.is_symlink() or path.suffix != ".npy" or not destination.is_absolute():
        raise ValueError("Use absolute paths to a regular masks.npy and scene destination")
    masks = np.load(path, allow_pickle=False, mmap_mode="r")
    result = render_scene(request["state"], masks, destination, **{key: value for key, value in request.items() if key not in {"state", "masks", "destination"}})
    print(json.dumps({"files": [item["path"] for item in result["files"]], "frame": result["frame"]}))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError, ImportError, RuntimeError) as exc:
        print(f"Scene export failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
