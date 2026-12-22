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
