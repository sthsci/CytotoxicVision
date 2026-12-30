"""Create synthetic inputs for both tutorials; no experimental images or results."""
from pathlib import Path
import argparse
import json

import numpy as np
import tifffile


def create(path):
    root = Path(path).expanduser().absolute()
    root.mkdir(parents=True, exist_ok=False)
    (root / 'images').mkdir()
    y, x = np.mgrid[:64, :64]
    masks = np.zeros((15, 2, 64, 64), np.uint32)
    images = np.full((15, 3, 64, 64), 10, np.uint16)
    nodes = []
    for frame in range(15):
        by, bx = (20, 27) if 2 <= frame <= 8 else (44, 44)
        cy, cx = (27, 20) if 5 <= frame <= 11 else (50, 10)
        ay, ax = (by - 7, bx) if 7 <= frame <= 10 else (10, 50)
        positions = (((7, 20, 20), (2, 5, 5), (9, ay, ax)),
                     ((12, by, bx), (3, cy, cx)))
        for population, cells in enumerate(positions):
            for identity, yy, xx in cells:
                distance2 = (y - yy)**2 + (x - xx)**2
                core, halo = distance2 <= 9, distance2 <= 16
                assert not np.any(masks[frame, population][core])
                masks[frame, population][core] = identity
                images[frame, population][halo] = 210
                images[frame, population][core] = 1010
                nodes.append(dict(population='AB'[population], frame=frame,
                                  label=identity, track=identity, x=float(xx),
                                  y=float(yy), parent=None))
        if frame >= 12:
            images[frame, 2][masks[frame, 1] == 12] = 1010
    times = [60 * frame for frame in range(15)]
    metadata = dict(axes='TCYX', Channel={'Name': ['Population A', 'Population B', 'Synthetic reporter']},
                    PhysicalSizeX=.5, PhysicalSizeXUnit='µm', PhysicalSizeY=.5,
                    PhysicalSizeYUnit='µm', TimeIncrement=60, TimeIncrementUnit='s')
    tifffile.imwrite(root / 'images' / 'contacts.ome.tif', images,
                     photometric='minisblack', metadata=metadata)
    tifffile.imwrite(root / 'reference_masks.ome.tif', masks, photometric='minisblack',
                     metadata={**metadata, 'Channel': {'Name': ['Reference A', 'Reference B']}})
    expected = [(7, 12, 2, 8), (7, 3, 5, 11), (9, 12, 7, 10)]
    from cytotoxicvision.interactions import detect
    result = detect(masks, nodes, times=times, pixel_size=.5, distance_threshold=.5)
    assert [(e['track_a'], e['track_b'], e['start_frame'], e['end_frame'])
            for e in result['episodes']] == expected
    (root / 'reference.json').write_text(json.dumps(dict(
        synthetic=True, purpose='Workflow practice, not biological validation',
        source_frames=list(range(15)), timestamps_s=times, pixel_size_yx_um=[.5, .5],
        expected_contacts=expected, zero_contact_cell='A:2',
        illustrative_death={'cell_b': 'B:12', 'frame': 12, 'attribution': 'unresolved'},
        nodes=nodes), indent=2) + '\n', encoding='utf-8')
    return root


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', help='New directory; existing folders are refused')
    print(create(parser.parse_args().destination))
