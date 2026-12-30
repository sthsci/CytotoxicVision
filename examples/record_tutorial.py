"""Record the real Cellpose workflow on generated pixels, with unshortened waits."""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import json
import subprocess
import time
import numpy as np
import tifffile
from cytotoxicvision import launch_studio
from cytotoxicvision.analysis import AnalysisStore
from cytotoxicvision.common import sha256


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='New recording directory')
    parser.add_argument('--device', default='cpu', choices=['cpu','mps','cuda'])
    args=parser.parse_args()
    output=args.output.absolute();output.mkdir(parents=True,exist_ok=False)
    script=Path(__file__).with_suffix('.cjs')
    started=time.monotonic()
    with TemporaryDirectory(prefix='cytotoxicvision-tutorial-',dir=Path('/tmp').resolve()) as temporary:
        folder=Path(temporary);raw=folder/'Synthetic images';raw.mkdir()
        workspace=folder/'Tutorial results'
        y,x=np.mgrid[:128,:128]
        images=np.zeros((2,2,128,128),np.uint16)
        for t in range(2):
            for c in range(2):
                image=sum(np.exp(-((y-cy)**2+(x-cx-c*15-t)**2)/(2*r*r))
                          for cy,cx,r in [(40,35,6.5),(82,71,8),(35,90,5)])
                images[t,c]=(image*40000).clip(0,65535).astype('uint16')
        tifffile.imwrite(raw/'Two populations.ome.tif',images,photometric='minisblack',metadata={
            'axes':'TCYX','Channel':{'Name':['Population A','Population B']},
            'TimeIncrement':60,'PhysicalSizeY':.5,'PhysicalSizeX':.5})
        with launch_studio(raw,workspace=workspace,open_browser=False) as studio:
            subprocess.run(['node',str(script),studio.url,str(output),args.device],check=True,cwd=script.parents[1])
        project=next((workspace/'segmentations').iterdir())
        with AnalysisStore(project) as analysis:
            state=analysis.state()
            assert all(track['status']=='approved' for track in state['tracks'].values())
            assert any(event['contact']=='confirmed' for event in state['contacts']['episodes'])
            proof=dict(synthetic=True,device=args.device,wall_seconds=time.monotonic()-started,
                       analysis_revision=state['revision'],model_provenance=analysis.dataset.metadata['provenance']['candidates'],
                       exported_files={p.name:sha256(p) for p in (workspace/'exports'/'tutorial-reviewed-results').iterdir()})
            # Public recording metadata contains no source paths or model cache locations.
            for candidate in proof['model_provenance']:
                for checkpoint in candidate.get('model_provenance',{}).get('checkpoint_files',[]):
                    checkpoint.pop('path',None)
            (output/'verification.json').write_text(json.dumps(proof,indent=2)+'\n')
    print('Verified real Cellpose inference, manual correction, tracking and contact export:',output)


if __name__=='__main__':
    main()
