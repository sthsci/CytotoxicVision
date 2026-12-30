"""Run outside editable installs to check the wheel's public APIs and resources."""
from importlib import resources
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
import importlib.metadata
import sys
import numpy as np
import cytotoxicvision as cv
from cytotoxicvision.analysis import AnalysisStore
from cytotoxicvision.review import encoded
from cytotoxicvision.worker import run, completion

assert '/src/cytotoxicvision/' not in cv.__file__.replace('\\','/'), 'Use a fresh wheel installation'
assert cv.__version__ == importlib.metadata.version('cytotoxicvision') == '3.0.0'
for asset in ('studio.html','studio.js','analysis.js','workflow.js','analysis.css','index.html','app.js'):
    assert resources.files('cytotoxicvision').joinpath('viewer',asset).is_file(), asset
assert resources.files('cytotoxicvision').joinpath('napari.yaml').is_file()
assert callable(AnalysisStore.export_scene)
assert 'visualization' in importlib.metadata.metadata('cytotoxicvision').get_all('Provides-Extra')
for module in ('scene.py', 'scene_export.py'):
    assert resources.files('cytotoxicvision').joinpath(module).is_file()
assert 'sceneExport' in resources.files('cytotoxicvision').joinpath('viewer', 'studio.html').read_text(encoding='utf-8')
with TemporaryDirectory(prefix='cv-wheel-check-') as temporary:
    root=Path(temporary).resolve()
    raw=np.zeros((3,2,32,32),np.uint16);raw[:,0,8:14,8:14]=100;raw[:,1,8:14,14:20]=100
    masks=(raw>0).astype('uint32')
    project=cv.create_project(root/'field',raw,masks,axes='TCYX',mask_axes='TCYX',mask_names=['A','B'],timestamps_s=[0,None,9])
    with AnalysisStore(project) as store:
        for frame in range(3):
            for channel in range(2):
                plane=store.masks.frame('image',frame,native=True)['channels'][channel]
                store.masks.save(dict(video='image',frame=frame,channel=channel,reviewer='Distribution check',status='correct',
                    request_id=str(uuid4()),base_revision=plane['revision'],original_hash=plane['original_hash'],labels=encoded(masks[frame,channel]),actions=[]))
        store.approve_masks(base_revision=0,reviewer='Distribution check')
        store.run_tracking(method='nearest',base_revision=1,reviewer='Distribution check')
        store.approve_tracks(base_revision=2,reviewer='Distribution check')
        state=store.detect_contacts(base_revision=3,reviewer='Distribution check')
        assert state['contacts']['times_s']==[0,None,9]
        assert len(state['contacts']['episodes'])==1
        store.export(root/'tracks',stage='tracking')
        assert (root/'tracks'/'tracks.csv').is_file()
    image=root/'input.npy';np.save(image,raw[:,0],allow_pickle=False)
    cv.prepare_task(root/'task','segmentation',{'images':image},options={'method':'threshold','params':{'min_size':2}})
    run(root/'task');assert completion(root/'task')['files']['masks']
print('Installed 3.0.0 wheel: UI resources, public API, partial times, tracking/contact export and worker execution passed.')
