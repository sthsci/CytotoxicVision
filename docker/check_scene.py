"""Render a synthetic reviewed scene offline, without a display or model weights."""
from html.parser import HTMLParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image
import pyvista as pv

from cytotoxicvision.common import sha256
from cytotoxicvision.scene import render_scene
from cytotoxicvision.tracking import detections


class AssetParser(HTMLParser):
    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        for name in ("src", "href"):
            if name in values:
                assert not values[name].startswith(("http:", "https:", "//")), (tag, values[name])


def main():
    masks = np.zeros((3, 2, 52, 76), dtype=np.uint32)
    for frame in range(3):
        masks[frame, 0, 12:27, 10 + frame:25 + frame] = 1
        masks[frame, 1, 17:32, 30 + frame:44 + frame] = 1
    original = masks.copy()
    tracks = {population: dict(status="approved", stale=False,
              nodes=[dict(node, track=1, population=population)
                     for node in detections(masks[:, channel])])
              for channel, population in enumerate(("A", "B"))}
    state = dict(revision=5, source_frames=[0, 1, 3],
                 populations=[dict(id="A", name="Synthetic A"), dict(id="B", name="Synthetic B")],
                 metadata=dict(name="Synthetic renderer check", pixel_size_yx_um=[.8, .5], timestamps_s=[0., 2., 6.]),
                 tracks=tracks, contacts=dict(stale=False,
                     measurements=[dict(frame=2, cell_a="A:1", cell_b="B:1", contact_candidate=True)],
                     episodes=[dict(id="proposal", cell_a="A:1", cell_b="B:1", start_frame=2, end_frame=2,
                                    contact="unreviewed", observed_frames=[2])]))
    with TemporaryDirectory(prefix="cv-scene-check-") as temporary:
        destination = Path(temporary) / "scene"
        result = render_scene(state, masks, destination, frame=2, width=800, height=600)
        image = np.asarray(Image.open(destination / "scene.png"))
        assert image.shape[:2] == (600, 800) and image[:, :, :3].std() > 10
        page = (destination / "scene.html").read_text(encoding="utf-8")
        AssetParser().feed(page)
        assert "OfflineLocalView.load" in page and "display-only thickness" in page
        assert result["source_frame"] == 3 and result["time_s"] == 6
        assert result["coordinate_units"] == "um" and result["depth_is_measured"] is False
        assert result["contacts"][0]["contact"] == "unreviewed"
        assert all(row["source_frames"] == [0, 1] for row in result["trails"])
        assert result["interactive"]["self_contained"] and not result["interactive"]["network_required"]
        for record in result["files"]:
            assert sha256(destination / record["path"]) == record["sha256"]
        geometry = pv.read(destination / "scene.vtm")
        assert geometry["A_1"].volume > 0 and geometry["B_1"].volume > 0
        assert np.array_equal(masks, original)
        print(json.dumps(dict(check="actual offline PyVista PNG and interactive HTML", versions=result["versions"],
                              png_shape=list(image.shape), cells=len(result["cells"]),
                              contacts=len(result["contacts"]), files=len(result["files"]))))


if __name__ == "__main__":
    main()
