"""Test each manual trajectory operation through save/reopen in Chromium."""
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

import numpy as np
import tifffile

from cytotoxicvision import create_project, launch_studio
from cytotoxicvision.analysis import AnalysisStore
from cytotoxicvision.common import sha256
from cytotoxicvision.review import encoded

ROOT = Path(__file__).resolve().parents[1]


def fixture(raw, workspace, name, division=False):
    y, x = np.indices((96, 96))
    masks = np.zeros((8, 2, 96, 96), np.uint32)
    for frame in range(8):
        centres = [(20 + frame, 24), (58 + frame, 60)]
        if division:
            centres = [(32, 40)] if frame < 3 else [(27, 35), (39, 45)]
        for label, (cx, cy) in enumerate(centres, 1):
            masks[frame, 0][(x-cx)**2 + (y-cy)**2 < 4**2] = label
        masks[frame, 1][(x-75)**2 + (y-24)**2 < 4**2] = 1
    images = (masks > 0).astype(np.uint16) * 20000
    tifffile.imwrite(raw / (name + '.ome.tif'), images, photometric='minisblack', metadata={'axes': 'TCYX'})
    project = create_project(workspace / 'projects' / name, images, masks, axes='TCYX', mask_axes='TCYX',
                             channel_names=['Population A', 'Population B'], mask_names=['A', 'B'],
                             image_channels=[0, 1], timestamps_s=list(range(0, 16, 2)))
    with AnalysisStore(project) as store:
        for frame in range(8):
            for channel in range(2):
                current = store.masks.frame('image', frame, native=True)['channels'][channel]
                store.masks.save(dict(video='image', frame=frame, channel=channel, reviewer='Fixture reviewer',
                    status='correct', notes='Synthetic graph fixture', request_id=str(uuid4()),
                    original_hash=current['original_hash'], base_revision=current['revision'],
                    labels=encoded(masks[frame, channel]), objects={}, actions=[]))
        state = store.approve_masks(base_revision=0, reviewer='Fixture reviewer')
        # The named baseline makes graph identities deterministic for correction tests.
        state = store.run_tracking(base_revision=state['revision'], reviewer='Fixture reviewer', method='nearest',
                                   options={'max_distance': 15})
        if division:
            parent = next(n['track'] for n in state['tracks']['A']['nodes'] if n['frame'] == 0)
            state = store.edit_track(population='A', action='split', track=parent, frame=3,
                                     base_revision=state['revision'], reviewer='Fixture reviewer')
        store.approve_tracks(base_revision=state['revision'], reviewer='Fixture reviewer')
    return project


def main():
    artifacts = ROOT / 'test-artifacts' / 'track-edits'
    artifacts.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='cytotoxicvision-track-edits-') as folder:
        raw, workspace = Path(folder) / 'raw', Path(folder) / 'analysis'
        raw.mkdir()
        projects = [fixture(raw, workspace, 'trajectory-edits'), fixture(raw, workspace, 'division-edits', True)]
        hashes = {str(p / name): sha256(p / name) for p in projects for name in ('project.json', 'images.npy', 'masks.npy')}
        with launch_studio(raw, workspace=workspace, open_browser=False) as session:
            subprocess.run(['node', str(ROOT / 'tests/check_track_edits_browser.cjs'), session.url,
                            str(artifacts)], check=True, cwd=ROOT)
        report = json.loads((artifacts / 'track-edits-browser.json').read_text())
        assert {'split', 'join', 'swap', 'break', 'link', 'division', 'reject', 'reject_bayesian'} <= set(report['operations'])
        for project in projects:
            with AnalysisStore(project) as store:
                state = store.state()
                assert state['tracks']['A']['nodes'] == report['final_nodes'][project.name]
                assert np.array_equal(store._load(state['tracks']['A']['masks']), store.dataset.arrays['masks'][:, 0])
        assert hashes == {path: sha256(path) for path in hashes}
        report['disk_reopen_checks'] = 'Every saved node graph reopened identically; project, image and candidate mask hashes unchanged.'
        (artifacts / 'track-edits-browser.json').write_text(json.dumps(report, indent=2) + '\n')
    print('All manual trajectory operations passed through browser save/reopen, including real Bayesian suggestion rejection.')


if __name__ == '__main__':
    main()
