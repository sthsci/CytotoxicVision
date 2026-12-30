"""Render and interact with a reviewed PyVista export through Studio."""
from pathlib import Path
import json
import subprocess
import tempfile

from cytotoxicvision.experiment import open_experiment
from cytotoxicvision.studio import StudioSession
from cytotoxicvision.analysis import AnalysisStore
from run_analysis_checks import fixture

ROOT = Path(__file__).resolve().parents[1]


def main():
    artifacts = ROOT / "test-artifacts" / "scene-browser"
    artifacts.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cytotoxicvision-scene-") as directory:
        root = Path(directory) / "raw"
        workspace = Path(directory) / "workspace"
        project = fixture(root, workspace)
        with AnalysisStore(project) as store:
            store.approve_masks(base_revision=0, reviewer="Synthetic fixture")
            store.run_tracking(method="nearest", base_revision=1, reviewer="Synthetic fixture", options={"max_distance": 10})
            store.approve_tracks(base_revision=2, reviewer="Synthetic fixture")
            state = store.detect_contacts(base_revision=3, reviewer="Synthetic fixture", options={"distance_threshold": .5})
            for event in state["contacts"]["episodes"]:
                state = store.review_contact(base_revision=state["revision"], reviewer="Synthetic fixture",
                                             episode_id=event["id"], contact="confirmed")
        password = "synthetic-scene-server-test-only"
        with StudioSession(open_experiment(root, workspace=workspace), 0, password=password) as session:
            url = session.url + "/login/" + password
            subprocess.run(["node", str(ROOT / "tests/check_scene_browser.cjs"), url, str(artifacts)], check=True, cwd=ROOT)
        output = workspace / "exports" / "scene-01"
        manifest = json.loads((output / "scene_manifest.json").read_text())
        assert manifest["local_frame"] == 3
        assert manifest["pixel_size_yx_um"] == [.7, .4]
        assert manifest["revision"] == state["revision"]
        for name in ("scene.png", "scene.html", "scene_manifest.json", "render_metadata.json"):
            (artifacts / name).write_bytes((output / name).read_bytes())
        print("Studio PNG export, authenticated viewer, standalone offline HTML, rotation, return navigation and mobile layout passed.")


if __name__ == "__main__":
    main()
