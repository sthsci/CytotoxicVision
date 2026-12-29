from pathlib import Path

import numpy as np
import pytest
import tifffile
from cytotoxicvision import open_experiment
from cytotoxicvision.candidate_workflow import prepare, run_prepared, collect, plans
from cytotoxicvision.project import Dataset
from cytotoxicvision.common import sha256


def experiment(tmp_path):
    raw=tmp_path/'raw';raw.mkdir()
    y,x=np.indices((32,32))
    movie=np.stack([np.stack([((y-10-t)**2+(x-10)**2<16)*100,((y-20)**2+(x-20+t)**2<16)*100]) for t in range(3)]).astype('uint16')
    tifffile.imwrite(raw/'field.ome.tif',movie,photometric='minisblack',metadata={'axes':'TCYX','PhysicalSizeX':.4,'PhysicalSizeY':.7,'TimeIncrement':2})
    return open_experiment(raw,workspace=tmp_path/'analysis')


def test_candidates_keep_alignment_raw_values_and_preprocessing(tmp_path):
    exp=experiment(tmp_path)
    original=sha256(exp.root/'field.ome.tif')
    layers=[dict(name='A threshold',channel=0,method='threshold',params={'min_size':2},steps=[{'name':'normalize','params':{}}]),
            dict(name='A watershed',channel=0,method='watershed',params={'min_size':2,'min_distance':3}),
            dict(name='B threshold',channel=1,method='threshold',params={'min_size':2})]
    plan=prepare(exp,exp.records,layers,frames=[0,2],profile={'kind':'local','max_concurrent':2})
    assert plan['task_count']==3
    paths=run_prepared(exp,plan['name'])
    assert len(paths)==1
    ds=Dataset(paths[0])
    try:
        assert ds.metadata['provenance']['source_frames']==[0,2]
        assert ds.metadata['pixel_size_yx_um']==[.7,.4]
        assert ds.arrays['masks'].shape==(2,3,32,32)
        assert ds.metadata['image_channels']==[0,2,1]
        assert np.array_equal(ds.arrays['images'][:,0],ds.arrays['images'][:,2])
        assert ds.arrays['processed'][:,0].max()<=1
        assert ds.arrays['images'][:,0].max()==100
    finally:
        ds.close()
    assert collect(exp,plan['name'])['projects']==[paths[0].name]
    assert len(plans(exp))==1 and plans(exp)[0]['state']=='completed'
    assert sha256(exp.root/'field.ome.tif')==original


def test_task_count_and_invalid_population_candidates(tmp_path):
    exp=experiment(tmp_path)
    with pytest.raises(ValueError,match='distinct non-empty'):
        prepare(exp,exp.records,[{'name':'A'},{'name':'A'}])
    with pytest.raises(ValueError,match='increasing'):
        prepare(exp,exp.records,[{'name':'A'}],frames=[2,0])
    plan=prepare(exp,exp.records,[{'name':f'{p}-{i}','channel':c,'method':'threshold'} for p,c in [('A',0),('B',1)] for i in range(2)])
    assert plan['task_count']==4


def test_collect_recovers_after_project_committed_before_plan_update(tmp_path, monkeypatch):
    import cytotoxicvision.candidate_workflow as workflow
    exp=experiment(tmp_path)
    plan=prepare(exp,exp.records,[{'name':'A','channel':0,'method':'threshold'}])
    paths=run_prepared(exp,plan['name'])
    root, record=workflow._plan(exp,plan['name'])
    record['fields'][0]['project']=None
    workflow.atomic_json(root/'plan.json',record)
    (paths[0]/'quality.json').unlink()
    def no_recompute(*args, **kwargs):
        raise AssertionError('Recovery must reuse the verified completed project')
    monkeypatch.setattr(workflow,'create_project',no_recompute)
    assert collect(exp,plan['name'])['projects']==[paths[0].name]
    assert (paths[0]/'quality.json').is_file()


def test_four_movies_two_populations_two_candidates_create_sixteen_tasks(tmp_path):
    exp=experiment(tmp_path)
    for i in range(3):
        (exp.root/f'field-{i+2}.ome.tif').write_bytes((exp.root/'field.ome.tif').read_bytes())
    exp.rescan()
    layers=[dict(name=f'{p}-{i}',channel=c,method='threshold') for p,c in [('A',0),('B',1)] for i in range(2)]
    plan=prepare(exp,exp.records,layers)
    assert plan['task_count']==16


def test_bad_field_does_not_block_independent_completed_movie(tmp_path):
    from cytotoxicvision import candidate_workflow
    from cytotoxicvision.common import atomic_json, read_json
    from cytotoxicvision.worker import run
    exp = experiment(tmp_path)
    (exp.root / 'second.ome.tif').write_bytes((exp.root / 'field.ome.tif').read_bytes())
    exp.rescan()
    plan = prepare(exp, exp.records, [dict(name='A', channel=0, method='threshold')])
    root, record = candidate_workflow._plan(exp, plan['name'])
    for task in record['tasks']:
        run(task)
    # A worker returns a malformed mask while retaining a correct file checksum.
    task = Path(record['fields'][0]['tasks'][0])
    done = read_json(task / 'completion.json')
    path = task / done['files']['masks']['path']
    np.save(path, np.ones((3, 32, 32), float))
    done['files']['masks']['sha256'] = sha256(path)
    atomic_json(task / 'completion.json', done)
    result = collect(exp, plan['name'])
    assert len(result['projects']) == 1
    assert len(result['errors']) == 1
    assert result['errors'][0]['state'] == 'failed'
    _, saved = candidate_workflow._plan(exp, plan['name'])
    assert saved['fields'][0]['project'] is None
    assert saved['fields'][0]['error']
    assert saved['fields'][1]['project'] == result['projects'][0]


def test_saved_candidate_job_cannot_reference_another_job(tmp_path):
    from cytotoxicvision import candidate_workflow
    from cytotoxicvision.common import atomic_json
    exp = experiment(tmp_path)
    layers = [dict(name='A', channel=0, method='threshold')]
    first, second = (prepare(exp, exp.records, layers) for _ in range(2))
    root, record = candidate_workflow._plan(exp, first['name'])
    _, other = candidate_workflow._plan(exp, second['name'])
    record['tasks'] = other['tasks']
    atomic_json(root / 'plan.json', record)
    with pytest.raises(ValueError, match='inside its job'):
        candidate_workflow.operate(exp, first['name'], 'preview')
