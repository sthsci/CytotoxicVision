"""Exercise actual joint Ultrack inference through Studio's worker controls."""
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
import tifffile

from cytotoxicvision import create_project, launch_studio
from cytotoxicvision.analysis import AnalysisStore

ROOT = Path(__file__).resolve().parents[1]


def main():
    worker=os.environ.get('CV_TEST_ULTRACK_PYTHON')
    if not worker:
        raise SystemExit('Set CV_TEST_ULTRACK_PYTHON to an installed Ultrack worker interpreter')
    with TemporaryDirectory(prefix='cytotoxicvision-joint-') as folder:
        root=Path(folder)/'raw';root.mkdir()
        workspace=Path(folder)/'analysis'
        y,x=np.indices((96,96));masks=np.zeros((4,4,96,96),np.uint32)
        for frame in range(4):
            for layer,(cx,cy,r) in enumerate([(32+frame,40,7),(32+frame,40,8),(48+frame,40,7),(48+frame,40,8)]):
                masks[frame,layer][(x-cx)**2+(y-cy)**2<r*r]=1
        images=np.stack([masks[:,0],masks[:,2]],axis=1).astype('uint16')*10000
        tifffile.imwrite(root/'joint.ome.tif',images,photometric='minisblack',metadata={'axes':'TCYX'})
        project=create_project(workspace/'projects'/'joint-field',images,masks,axes='TCYX',mask_axes='TCYX',
                mask_names=['A threshold','A watershed','B threshold','B watershed'],image_channels=[0,0,1,1],
                channel_names=['Population A','Population B'],timestamps_s=[0,2,4,6])
        with launch_studio(root,workspace=workspace,open_browser=False) as session:
            subprocess.run(['node',str(ROOT/'tests/check_combined_browser.cjs'),session.url,worker,str(ROOT/'test-artifacts')],check=True,cwd=ROOT)
        with AnalysisStore(project) as store:
            state=store.state()
            assert state['route']=='combine'
            assert set(state['tracks'])=={'A','B'}
            assert all(t['method']=='ultrack' for t in state['tracks'].values())
            assert state['contacts'] is not None
            assert np.array_equal(store.dataset.arrays['masks'],masks)
        print('Actual Ultrack joint route, worker collection, review approval and contacts passed in Chromium.')


if __name__=='__main__':
    main()
