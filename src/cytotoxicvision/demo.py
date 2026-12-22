"""Deterministic synthetic images; no research data are distributed."""
import numpy as np
from .project import create_project


def create_demo(path, *, scratch=False):
    """Create a small three-frame, two-mask-layer example with one reference image."""
    y, x = np.mgrid[:128, :160]
    images = np.zeros((3, 3, 128, 160), dtype=np.uint16)
    masks = np.zeros((3, 2, 128, 160), dtype=np.uint32)
    for t in range(3):
        for c in range(2):
            for label, (cx, cy) in enumerate([(45 + c * 15 + t * 2, 40), (90 + t * 2, 80)], 1):
                distance = (x - cx)**2 + (y - cy)**2
                images[t, c] += (np.exp(-distance / 180) * 45000).astype(np.uint16)
                masks[t, c][distance < 11**2] = label
        images[t, 2] = (10000 + x * 100 + y * 80).astype(np.uint16)
    return create_project(path, images, None if scratch else masks, axes='TCYX', mask_axes='TCYX',
                          channel_names=['Signal A', 'Signal B', 'Reference'], mask_names=['Objects A', 'Objects B'],
                          image_channels=[0, 1], timestamps_s=[0, 60, 120], provenance={'model': 'Synthetic demonstration'})


def create_demo_experiment(path):
    """Write six synthetic two-channel OME-TIFF movies into a new folder.

    Returns the absolute source directory. All donors and conditions are
    fictitious. This example tests the workflow, not biological performance.
    """
    from pathlib import Path
    import tifffile

    root = Path(path).expanduser().absolute()
    root.mkdir(parents=True, exist_ok=False)
    rng = np.random.default_rng(42)
    y, x = np.mgrid[:256, :256]
    for donor in ("D01", "D02", "D03"):
        for condition in ("Control", "Treated"):
            folder = root / donor / condition
            folder.mkdir(parents=True)
            movie = rng.normal(800, 95, (4, 2, 256, 256))
            for c in range(2):
                for cx, cy, radius, dx, dy in rng.uniform(
                    [20, 20, 5, -2, -2], [236, 236, 11, 2, 2], (24, 5)
                ):
                    for t in range(len(movie)):
                        distance = ((x-cx-dx*t)**2 + (y-cy-dy*t)**2) / radius**2
                        movie[t,c] += 8200*np.exp(-distance**2/2)
            tifffile.imwrite(folder / "Field01.ome.tif", movie.astype(np.uint16), photometric="minisblack",
                             metadata={"axes": "TCYX", "Channel": {"Name": ["Blue", "Green"]},
                                       "TimeIncrement": 60, "TimeIncrementUnit": "s",
                                       "PhysicalSizeX": 0.5, "PhysicalSizeY": 0.5})
    return root
