import json
from pathlib import Path
import subprocess
import time

import pytest

from cytotoxicvision import candidate_workflow, scheduler, workflow_runs as workflow
from cytotoxicvision.analysis import AnalysisStore
from cytotoxicvision.common import Conflict, atomic_json
from cytotoxicvision.worker import run
from test_analysis import approve_plane
from test_candidate_workflow import experiment


def settings(candidates=1):
    layers = [dict(name=f'{p}-{i}', channel=c, method='threshold', params={'min_size': 2})
              for p,c in [('A',0),('B',1)] for i in range(candidates)]
    populations = [dict(name=f'Population {p}', mask_layer=c*candidates,
                       candidates=list(range(c*candidates, (c+1)*candidates))) for c,p in enumerate(('A','B'))]
    return layers, populations


def prepared(tmp_path, *, stop_after='interactions', movies=1):
    exp = experiment(tmp_path)
    for i in range(1, movies):
        (exp.root/f'field-{i}.ome.tif').write_bytes((exp.root/'field.ome.tif').read_bytes())
    exp.rescan()
    layers, populations = settings()
    plan = workflow.prepare(exp, exp.records, layers, populations, reviewer='Test operator',
                            tracking_options={'method':'nearest'}, stop_after=stop_after)
    return exp, plan


def wait_for(exp, name, predicate):
    until = time.monotonic() + 30
    while time.monotonic() < until:
        result = workflow.advance(exp, name)
        if predicate(result):
            return result
        assert result['state'] not in ('failed','stale','cancelled'), json.dumps(result, indent=2)
        time.sleep(.05)
    pytest.fail('Workflow did not reach the expected state: '+json.dumps(result))


def review_masks(exp, field):
    with AnalysisStore(exp.workspace/'segmentations'/field['project']) as store:
        for frame in store.dataset.frames['image']:
            for channel in range(2):
                approve_plane(store, frame, channel)
        return store.state()['revision']


def test_documented_task_counts_and_stopping_stages():
    records = [{'id':str(i)} for i in range(4)]
    layers, populations = settings()
    assert workflow.describe(records,layers,populations) == dict(movies=4,segmentation=8,tracking=8,interactions=4,total=20)
    layers, populations = settings(2)
    assert workflow.describe(records,layers,populations,route='combine') == dict(movies=4,segmentation=16,tracking=8,interactions=4,total=28)
    assert workflow.describe(records,layers,populations,stop_after='masks')['total'] == 16
    assert workflow.describe(records,layers,populations,stop_after='tracks')['total'] == 24
    populations[1]['candidates'] = [0,2]
    with pytest.raises(ValueError, match='separate'):
        workflow.describe(records,layers,populations)


def test_full_local_workflow_reopens_at_review_boundaries(tmp_path):
    exp, prepared_plan = prepared(tmp_path)
    name = prepared_plan['name']
    assert workflow.status(exp,name)['state'] == 'planned'
    plan = wait_for(exp,name,lambda p:p['state']=='awaiting_review')
    field = plan['fields'][0]
    assert field['review_pending'] == 'masks' and not field['jobs']
    with pytest.raises(ValueError,match='Review and save'):
        workflow.approve_and_continue(exp,name,field['id'],'masks',base_revision=field['revision'],reviewer='Reviewer')
    revision = review_masks(exp,field)
    workflow.approve_and_continue(exp,name,field['id'],'masks',base_revision=revision,reviewer='Reviewer')
    plan = wait_for(exp,name,lambda p:p['fields'][0].get('review_pending')=='tracks')
    field = plan['fields'][0]
    job = field['jobs']['tracking']['name']
    with AnalysisStore(exp.workspace/'segmentations'/field['project']) as store:
        assert all(t['status']=='unreviewed' for t in store.state()['tracks'].values())
    assert workflow.advance(exp,name)['fields'][0]['jobs']['tracking']['name'] == job
    with pytest.raises(Conflict,match='newer analysis revision'):
        workflow.approve_and_continue(exp,name,field['id'],'tracks',base_revision=0,reviewer='Reviewer')
    workflow.approve_and_continue(exp,name,field['id'],'tracks',base_revision=field['revision'],reviewer='Reviewer')
    final = wait_for(exp,name,lambda p:p['state']=='completed')
    assert final['fields'][0]['review_pending']=='interactions'
    with AnalysisStore(exp.workspace/'segmentations'/field['project']) as store:
        assert store.state()['contacts'] is not None
        assert sum(h['operation'].startswith('adopt_job:') for h in store.history()) == 2
    assert workflow.plans(exp)[0]['name']==name


@pytest.mark.parametrize('stop_after',['masks','tracks'])
def test_stop_after_never_submits_later_stage(tmp_path,stop_after):
    exp, p = prepared(tmp_path,stop_after=stop_after)
    plan = wait_for(exp,p['name'],lambda p:p['state'] in ('completed','awaiting_review'))
    if stop_after=='tracks':
        field = plan['fields'][0]
        revision = review_masks(exp,field)
        workflow.approve_and_continue(exp,p['name'],field['id'],'masks',base_revision=revision,reviewer='Reviewer')
        plan=wait_for(exp,p['name'],lambda p:p['state']=='completed')
    assert plan['fields'][0]['review_pending']==stop_after
    assert 'interactions' not in plan['fields'][0]['jobs']


def test_completed_movie_advances_while_sibling_candidates_wait(tmp_path,monkeypatch):
    exp,p = prepared(tmp_path,movies=2)
    candidate_root, candidates = candidate_workflow._plan(exp,p['candidate_job'])
    for task in candidates['fields'][0]['tasks']:
        run(task)
    original = scheduler._run
    def defer_launch(profile,command,**kwargs):
        if '--launch-batch' in command:
            return subprocess.CompletedProcess(command,0,json.dumps({'state':'submitted'}),'')
        return original(profile,command,**kwargs)
    monkeypatch.setattr(scheduler,'_run',defer_launch)
    plan=workflow.advance(exp,p['name'])
    assert plan['fields'][0]['state']=='awaiting_review'
    assert plan['fields'][1]['project'] is None
    field=plan['fields'][0]
    revision=review_masks(exp,field)
    plan=workflow.approve_and_continue(exp,p['name'],field['id'],'masks',base_revision=revision,reviewer='Reviewer')
    job=plan['fields'][0]['jobs']['tracking']['name']
    with AnalysisStore(exp.workspace/'segmentations'/field['project']) as store:
        folder=store.root/'jobs'/job
        record=json.loads((folder/'analysis-job.json').read_text())
        for task in record['tasks']:
            run(task)
    plan=workflow.advance(exp,p['name'])
    assert plan['fields'][0]['review_pending']=='tracks'
    assert plan['fields'][1]['project'] is None


def test_adoption_recovery_and_newer_revision_protection(tmp_path,monkeypatch):
    exp,p = prepared(tmp_path)
    plan=wait_for(exp,p['name'],lambda p:p['state']=='awaiting_review')
    field=plan['fields'][0]
    revision=review_masks(exp,field)
    workflow.approve_and_continue(exp,p['name'],field['id'],'masks',base_revision=revision,reviewer='Reviewer')
    plan=wait_for(exp,p['name'],lambda p:p['fields'][0].get('review_pending')=='tracks')
    field=plan['fields'][0]
    job=field['jobs']['tracking']['name']
    with AnalysisStore(exp.workspace/'segmentations'/field['project']) as store:
        record=store.root/'jobs'/job/'analysis-job.json'
        payload=json.loads(record.read_text());payload.pop('adopted_revision')
        atomic_json(record,payload)
        before=store.state()['revision']
    root,plan=workflow._plan(exp,p['name'])
    plan['fields'][0]['jobs']['tracking'].pop('adopted_revision')
    atomic_json(root/'plan.json',plan)
    assert workflow.advance(exp,p['name'])['fields'][0]['revision']==before
    with AnalysisStore(exp.workspace/'segmentations'/field['project']) as store:
        assert json.loads(record.read_text())['adopted_revision']==before
        approve_plane(store,0,0)
    result=workflow.advance(exp,p['name'])
    assert result['fields'][0]['review_pending']=='masks'
    assert result['fields'][0]['jobs']['tracking']['name']==job


def test_cancel_before_submission_preserves_plan_and_explicit_retry(tmp_path):
    exp,p=prepared(tmp_path,stop_after='masks')
    assert workflow.operate(exp,p['name'],'cancel')['state']=='cancelled'
    assert workflow.advance(exp,p['name'])['state']=='cancelled'
    workflow.operate(exp,p['name'],'retry')
    assert wait_for(exp,p['name'],lambda p:p['state']=='completed')['state']=='completed'


def test_newer_analysis_revision_blocks_automatic_adoption(tmp_path,monkeypatch):
    exp,p=prepared(tmp_path)
    plan=wait_for(exp,p['name'],lambda p:p['state']=='awaiting_review')
    field=plan['fields'][0]
    revision=review_masks(exp,field)
    original=scheduler._run
    def defer(profile,command,**kwargs):
        if '--launch-batch' in command:
            return subprocess.CompletedProcess(command,0,json.dumps({'state':'submitted'}),'')
        return original(profile,command,**kwargs)
    monkeypatch.setattr(scheduler,'_run',defer)
    plan=workflow.approve_and_continue(exp,p['name'],field['id'],'masks',base_revision=revision,reviewer='Reviewer')
    job=plan['fields'][0]['jobs']['tracking']['name']
    with AnalysisStore(exp.workspace/'segmentations'/field['project']) as store:
        record=json.loads((store.root/'jobs'/job/'analysis-job.json').read_text())
        for task in record['tasks']:
            run(task)
        store.save_preset('changed',{},kind='assay_presets',base_revision=store.state()['revision'],reviewer='Reviewer')
    result=workflow.advance(exp,p['name'])
    assert result['state']=='stale'
    assert 'older analysis revision' in result['fields'][0]['error']
    with AnalysisStore(exp.workspace/'segmentations'/field['project']) as store:
        assert not store.state()['tracks']


def test_joint_population_releases_before_other_population_candidates(tmp_path,monkeypatch):
    exp=experiment(tmp_path)
    layers,populations=settings(2)
    monkeypatch.setattr(scheduler,'check_profile',lambda *a,**k:{'checks':[]})
    p=workflow.prepare(exp,exp.records,layers,populations,route='combine',reviewer='Operator')
    _,candidates=candidate_workflow._plan(exp,p['candidate_job'])
    for task in candidates['fields'][0]['tasks'][:2]:
        run(task)
    launches=[]
    original=scheduler._run
    def deferred(profile,command,**kwargs):
        if '--launch-batch' in command:
            launches.append(command)
            return subprocess.CompletedProcess(command,0,json.dumps({'state':'submitted'}),'')
        if '--preflight' in command:
            from cytotoxicvision import __version__
            return subprocess.CompletedProcess(command,0,json.dumps({'schema_version':1,'application_version':__version__}),'')
        return original(profile,command,**kwargs)
    monkeypatch.setattr(scheduler,'_run',deferred)
    result=workflow.advance(exp,p['name'])
    field=result['fields'][0]
    assert field['project'] is None
    assert set(field['jobs']['tracking']['populations'])=={'A'}
    identity=field['jobs']['tracking']['name']
    before=len(launches)
    workflow.advance(exp,p['name'])
    assert len(launches)==before
    for task in candidates['fields'][0]['tasks'][2:]:
        run(task)
    result=workflow.advance(exp,p['name'])
    assert set(result['fields'][0]['jobs']['tracking']['populations'])=={'A','B'}
    assert result['fields'][0]['jobs']['tracking']['name']==identity
    assert result['fields'][0]['project'] is not None
    assert len(launches)==before+1


def test_real_joint_population_workers_with_selected_interpreter(tmp_path):
    import os
    interpreter=os.environ.get('CV_ULTRACK_PYTHON')
    if not interpreter:
        pytest.skip('Set CV_ULTRACK_PYTHON to an installed Ultrack0.7 worker for real joint integration')
    exp=experiment(tmp_path)
    layers,populations=settings(2)
    p=workflow.prepare(exp,exp.records,layers,populations,route='combine',reviewer='Operator',stop_after='tracks',
        profiles={'tracking':{'kind':'local','python':interpreter}},tracking_options={'min_area':2,'max_area':512})
    result=wait_for(exp,p['name'],lambda p:p['state']=='completed')
    field=result['fields'][0]
    assert field['review_pending']=='tracks'
    assert set(field['jobs']['tracking']['populations'])=={'A','B'}
    with AnalysisStore(exp.workspace/'segmentations'/field['project']) as store:
        state=store.state()
        assert set(state['tracks'])=={'A','B'}
        assert all(t['status']=='unreviewed' and t['method']=='ultrack' for t in state['tracks'].values())


def test_missing_later_worker_blocks_preparation_before_segmentation(tmp_path,monkeypatch):
    exp=experiment(tmp_path)
    layers,populations=settings()
    calls=[]
    def check(profile,requirements,**kwargs):
        calls.append(requirements[0]['stage'])
        if requirements[0]['stage']=='tracking':
            raise RuntimeError('Ultrack worker is unavailable')
        return {'checks':[]}
    def forbidden(*args,**kwargs):
        pytest.fail('Unavailable later backend must prevent candidate preparation and submission')
    monkeypatch.setattr(scheduler,'check_profile',check)
    monkeypatch.setattr(candidate_workflow,'prepare',forbidden)
    monkeypatch.setattr(scheduler,'submit',forbidden)
    with pytest.raises(RuntimeError,match='Ultrack'):
        workflow.prepare(exp,exp.records,layers,populations,reviewer='Operator')
    assert calls==['segmentation','tracking']


def test_later_worker_is_rechecked_before_launch_and_stop_after_limits_checks(tmp_path,monkeypatch):
    exp,p=prepared(tmp_path)
    def check(profile,requirements,**kwargs):
        if requirements[0]['stage']=='interactions':
            raise RuntimeError('Interaction worker changed after preview')
        return {'checks':[]}
    def forbidden(*args,**kwargs):
        pytest.fail('Segmentation must not launch after a later worker fails readiness')
    monkeypatch.setattr(scheduler,'check_profile',check)
    monkeypatch.setattr(scheduler,'submit',forbidden)
    result=workflow.advance(exp,p['name'])
    assert result['state']=='failed' and 'Interaction worker' in result['fields'][0]['error']
    layers,populations=settings()
    stopped=workflow.prepare(exp,exp.records,layers,populations,reviewer='Operator',stop_after='masks')
    assert stopped['counts']['tracking']==0
