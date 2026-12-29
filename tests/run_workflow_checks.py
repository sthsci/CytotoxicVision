"""Exercise independently advancing movies through actual Studio review gates."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import numpy as np
import tifffile
from cytotoxicvision import launch_studio, open_experiment
from cytotoxicvision.workflow_runs import plans

ROOT=Path(__file__).resolve().parents[1]


def main():
    with TemporaryDirectory(prefix='cv-workflow-browser-') as temporary:
        root=Path(temporary);raw=root/'raw';raw.mkdir();workspace=root/'analysis'
        y,x=np.mgrid[:64,:64]
        movie=np.zeros((2,2,64,64),np.uint16)
        for t in range(2):
            for c in range(2):
                movie[t,c]=(((y-30)**2+(x-24-12*c-t)**2)<36)*10000
        for index in range(2):
            tifffile.imwrite(raw/f'field-{index+1}.ome.tif',movie,photometric='minisblack',
                             metadata={'axes':'TCYX','TimeIncrement':3,'Channel':{'Name':['A','B']}})
        with launch_studio(raw,workspace=workspace,open_browser=False) as studio:
            subprocess.run(['node',str(ROOT/'tests/check_workflow_browser.cjs'),studio.url,str(ROOT/'test-artifacts')],check=True,cwd=ROOT)
        saved=plans(open_experiment(raw,workspace=workspace))[0]
        assert saved['counts']==dict(movies=2,segmentation=4,tracking=4,interactions=2,total=10)
        assert saved['fields'][0]['review_pending']=='interactions'
        assert saved['fields'][1]['review_pending']=='masks'
        assert not saved['fields'][1]['jobs']
        print('Complete-workflow browser check passed: first movie reached contacts while second waited for mask review.')


if __name__=='__main__':main()
