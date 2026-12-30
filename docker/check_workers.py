"""Offline checks of actual tracking backends and the saved headless protocol."""
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from cytotoxicvision import scheduler
from cytotoxicvision.tracking import backend_info, track, validate_nodes
from cytotoxicvision.worker import run

masks = np.zeros((5, 24, 24), np.uint32)
for frame in range(5):
    masks[frame, 2:5, 2 + frame:5 + frame] = 11
    masks[frame, 14:17, 14 - frame:17 - frame] = 19
metadata = dict(source_id="synthetic", population="A", frames=list(range(5)), pixel_size=[.4, .6], z=0)
assert all(backend_info()[method]["available"] for method in ("btrack", "trackpy", "trackmate", "ultrack"))

with TemporaryDirectory() as temporary:
    root = Path(temporary)
    for method in ("btrack", "trackpy", "trackmate", "ultrack"):
        result = track(masks, method, max_distance=5, output_dir=root / method)
        assert np.array_equal(result["masks"], masks), method
        validate_nodes(result["nodes"], masks)
        assert len(result["nodes"]) == 10, method
        print(f"Verified {method}: supplied geometry preserved, ten detections linked.", flush=True)
    alternate = masks.copy()
    alternate[:, 2:6, 2:7] = 11
    joint = track([masks, alternate], "ultrack", max_distance=5, preserve_masks=False,
                  candidate_metadata=[metadata, metadata], output_dir=root / "joint")
    assert joint["candidates"]["unique_count"] == 2
    validate_nodes(joint["nodes"], joint["masks"])
    np.save(root / "images.npy", (masks > 0).astype(np.float32))
    scheduler.prepare_task(root / "task", "segmentation", {"images": root / "images.npy"},
                           options={"method": "threshold", "params": {"min_size": 1}})
    completion = run(root / "task")
    assert run(root / "task") == completion
    assert completion["state"] == "completed"
    print("Verified distinct Ultrack candidates and restartable headless segmentation.", flush=True)
