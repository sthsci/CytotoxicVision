import time
import numpy as np
import pytest
from cytotoxicvision.analysis import AnalysisStore
from cytotoxicvision.analysis_jobs import prepare, operate, jobs
from cytotoxicvision.common import Conflict
from test_analysis import fixture, approve_all


def finish(store, name):
    operate(store, name, 'submit')
    for _ in range(100):
        state = operate(store, name, 'status')
        if state['state'] in ('completed', 'failed', 'cancelled'):
            assert state['state'] == 'completed', state
            return state
        time.sleep(.05)
    raise AssertionError('Synthetic local worker did not finish')


def test_local_stage_job_reopens_compares_and_adopts(tmp_path):
    path = fixture(tmp_path)
    with AnalysisStore(path) as store:
        approve_all(store)
        initial = store.approve_masks(base_revision=0, reviewer='Reviewer')
        plan = prepare(store, 'tracking', {'kind': 'local'}, options={'method': 'nearest'})
        assert plan['task_count'] == 2
        finish(store, plan['name'])
    with AnalysisStore(path) as store:
        assert jobs(store)[0]['state'] == 'completed'
        comparison = operate(store, plan['name'], 'collect')
        assert len(comparison['results']) == 2
        assert store.state()['revision'] == initial['revision']
        saved = operate(store, plan['name'], 'adopt', reviewer='Reviewer')
        assert set(saved['tracks']) == {'A', 'B'}
        for p in ('A', 'B'):
            assert np.array_equal(store._load(saved['tracks'][p]['masks']), store._load(initial['approved_masks'][p]))
        assert saved['tracks']['A']['status'] == 'unreviewed'
        assert jobs(store)[0]['adopted_revision'] == saved['revision']


def test_job_cannot_overwrite_newer_review(tmp_path):
    with AnalysisStore(fixture(tmp_path)) as store:
        approve_all(store)
        store.approve_masks(base_revision=0, reviewer='Reviewer')
        plan = prepare(store, 'tracking', {'kind': 'local'}, options={'method': 'nearest'})
        finish(store, plan['name'])
        store.save_preset('new', {}, kind='assay_presets', base_revision=1, reviewer='Reviewer')
        with pytest.raises(Conflict, match='older analysis revision'):
            operate(store, plan['name'], 'adopt', reviewer='Reviewer')
        assert not store.state()['tracks']


def test_job_preparation_requires_current_approvals(tmp_path):
    with AnalysisStore(fixture(tmp_path)) as store:
        with pytest.raises(ValueError, match='Approve current masks'):
            prepare(store, 'tracking', {'kind': 'local'})
        with pytest.raises(ValueError, match='Approve both'):
            prepare(store, 'interactions', {'kind': 'local'})
        with pytest.raises(ValueError, match='saved job'):
            operate(store, '../escape', 'status')
