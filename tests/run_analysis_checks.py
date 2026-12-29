"""Exercise saved trajectories and contact decisions through the real browser UI."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

import numpy as np
import tifffile

from cytotoxicvision import create_project, launch_studio
from cytotoxicvision.analysis import AnalysisStore
from cytotoxicvision.review import encoded

ROOT = Path(__file__).resolve().parents[1]


def fixture(root, workspace):
    root.mkdir()
    y, x = np.indices((128, 160))
    masks = np.zeros((8, 2, 128, 160), np.uint32)
    raw = np.zeros((8, 3, 128, 160), np.uint16)
    for frame in range(8):
        masks[frame, 0][(x-45-frame)**2 + (y-60)**2 <= 10**2] = 1
        bx = 66+frame
        masks[frame, 1][(x-bx)**2 + (y-60)**2 <= 10**2] = 1
        raw[frame, :2] = masks[frame]*30000
        raw[frame, 2] = masks[frame, 1]*(1000 if frame<5 else 24000)+500
    tifffile.imwrite(root/'synthetic.ome.tif', raw, photometric='minisblack', metadata={'axes':'TCYX'})
    project = workspace/'projects'/'synthetic-field'
    create_project(project, raw, masks, axes='TCYX', mask_axes='TCYX',
                   channel_names=['Population A', 'Population B', 'Reporter'], mask_names=['Helpers', 'Responders'],
                   image_channels=[0,1], timestamps_s=[0,2,4,8,11,17,20,29], pixel_size_yx_um=[.7,.4])
    with AnalysisStore(project) as store:
        for frame in range(8):
            for channel in range(2):
                row=store.masks.frame('image',frame,native=True)['channels'][channel]
                store.masks.save(dict(video='image',frame=frame,channel=channel,reviewer='Fixture reviewer',
                    status='correct',notes='Synthetic input boundary review',request_id=str(uuid4()),base_revision=0,
                    original_hash=row['original_hash'],labels=encoded(masks[frame,channel]),objects={},actions=[]))
    return project


def main():
    artifacts=ROOT/'test-artifacts'
    artifacts.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix='cytotoxicvision-analysis-') as directory:
        root=Path(directory)/'raw'
        workspace=Path(directory)/'workspace'
        project=fixture(root,workspace)
        with launch_studio(root,workspace=workspace,open_browser=False) as session:
            subprocess.run(['node',str(ROOT/'tests/check_analysis_browser.cjs'),session.url,str(artifacts)],check=True,cwd=ROOT)
        with AnalysisStore(project) as store:
            result=store.state()['contacts']
            assert len(result['episodes'])==1
            assert result['episodes'][0]['contact']=='confirmed'
            assert result['episodes'][0]['outcome']=='lethal'
            assert len(result['deaths'])==1 and result['deaths'][0]['attribution']=='unresolved'
        assert (workspace/'exports'/'reviewed-results-01'/'contacts.csv').is_file()
        print('Analysis browser review, restore, outcomes, export and reopen passed.')


if __name__=='__main__':
    main()
