"""Exercise selected-boundary edits after actual joint Ultrack in Chromium."""
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
import tifffile

from cytotoxicvision import create_project, launch_studio
from cytotoxicvision.analysis import AnalysisStore
from cytotoxicvision.common import sha256

ROOT = Path(__file__).resolve().parents[1]


def main():
    worker = os.environ.get('CV_TEST_ULTRACK_PYTHON')
    if not worker:
        raise SystemExit('Set CV_TEST_ULTRACK_PYTHON to the installed isolated Ultrack interpreter')
    artifacts = ROOT / 'test-artifacts' / 'selected-boundaries'
    artifacts.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='cytotoxicvision-selected-browser-') as folder:
        raw = Path(folder) / 'raw'
        raw.mkdir()
        workspace = Path(folder) / 'analysis'
        y, x = np.indices((96, 96))
        masks = np.zeros((4, 4, 96, 96), np.uint32)
        for frame in range(4):
            for layer, (cx, cy, radius) in enumerate([
                    (32 + frame, 40, 7), (32 + frame, 40, 8),
                    (48 + frame, 40, 7), (48 + frame, 40, 8)]):
                masks[frame, layer][(x - cx)**2 + (y - cy)**2 < radius**2] = 1
        images = (np.stack([masks[:, 0], masks[:, 2]], axis=1) * 10000 + x * 10 + y).astype(np.uint16)
        tifffile.imwrite(raw / 'joint.ome.tif', images, photometric='minisblack', metadata={'axes': 'TCYX'})
        project = create_project(workspace / 'projects' / 'joint-field', images, masks,
                                 axes='TCYX', mask_axes='TCYX',
                                 mask_names=['A threshold', 'A watershed', 'B threshold', 'B watershed'],
                                 image_channels=[0, 0, 1, 1], channel_names=['Population A', 'Population B'],
                                 timestamps_s=[0, 2, 4, 6])
        original = {name: sha256(project / name) for name in ('project.json', 'images.npy', 'masks.npy')}
        with launch_studio(raw, workspace=workspace, open_browser=False) as session:
            subprocess.run(['node', str(ROOT / 'tests/check_combined_browser.cjs'), session.url,
                            worker, str(artifacts)], check=True, cwd=ROOT)
            with AnalysisStore(project) as store:
                state = store.state()
                initial = {key: store._load(t['masks']).copy() for key, t in state['tracks'].items()}
                assert all(t['method'] == 'ultrack' for t in state['tracks'].values())
                assert state['contacts'] is not None and not state['contacts']['stale']
            subprocess.run(['node', str(ROOT / 'tests/check_selected_browser.cjs'), session.url,
                            str(artifacts)], check=True, cwd=ROOT)
        report = json.loads((artifacts / 'selected-browser.json').read_text())
        with AnalysisStore(project) as store:
            state = store.state()
            assert state['route'] == 'combine'
            assert state['contacts']['stale']
            assert all(t['method'] == 'btrack' and t['geometry_preserved'] for t in state['tracks'].values())
            assert all(t['status'] == 'approved' and not t['stale'] for t in state['tracks'].values())
            a = store._load(state['tracks']['A']['masks'])
            assert np.array_equal(a[1], np.array(report['corrected_frame_1'], np.uint32).reshape(96, 96))
            assert not a[2].any()
            assert np.array_equal(a[[0, 3]], initial['A'][[0, 3]])
            assert np.array_equal(store._load(state['tracks']['B']['masks']), initial['B'])
            prior = {(n['frame'], n['label']): n['track'] for n in report['accepted_nodes']['A']}
            assert {(n['frame'], n['label']): n['track'] for n in state['tracks']['A']['nodes']} == {
                key: track for key, track in prior.items() if key[0] != 2}
            assert state['tracks']['A']['review_constraints']['removed_protected_detections'] == 1
            assert state['tracks']['A']['review_constraints']['overridden_links'] > 0
            assert state['selected_review']['pending'] is None
            assert np.array_equal(store.dataset.arrays['images'], images)
            assert np.array_equal(store.dataset.arrays['masks'], masks)
        assert original == {name: sha256(project / name) for name in original}
        report['disk_reopen_checks'] = 'Corrected/deleted pixels, accepted identities and source hashes preserved; contacts stale.'
        (artifacts / 'selected-browser.json').write_text(json.dumps(report, indent=2) + '\n')
    print('Selected-boundary browser checks passed after actual Ultrack: redraw, delete, raw trace, btrack comparison, adoption, identities and stale contacts.')


if __name__ == '__main__':
    main()
