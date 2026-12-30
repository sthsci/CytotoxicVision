import json
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import numpy as np
import pytest

from cytotoxicvision.analysis import AnalysisStore
from cytotoxicvision.common import Conflict, sha256
from cytotoxicvision.project import create_project
from cytotoxicvision.review import encoded


def fixture(tmp_path):
    images = np.ones((4, 2, 16, 16), np.uint16)
    labels = np.zeros_like(images, dtype=np.uint32)
    labels[:, 0, 3:6, 3:6] = 1
    labels[:, 1, 3:6, 7:10] = 1
    return create_project(tmp_path / 'field', images, labels, axes='TCYX', mask_axes='TCYX',
                          mask_names=['Helpers', 'Responders'], pixel_size_yx_um=[2, 1],
                          timestamps_s=[0, 2, 7, 11], provenance={'source_frames': [1, 3, 6, 10]})


def approve_plane(store, frame, channel, labels=None):
    plane = store.masks.frame('image', frame, native=True)['channels'][channel]
    source = store.dataset.predictions('image', frame)[channel]
    labels = source if labels is None else labels
    return store.masks.save(dict(video='image', frame=frame, channel=channel, reviewer='Reviewer', status='corrected',
        notes='', request_id=str(uuid4()), original_hash=plane['original_hash'], base_revision=plane['revision'],
        labels=encoded(labels), objects={}, actions=[dict(action='paint')]))


def approve_all(store):
    for frame in range(4):
        for channel in range(2):
            approve_plane(store, frame, channel)


def test_old_project_unchanged_and_population_configuration(tmp_path):
    path = fixture(tmp_path)
    before = {name: sha256(path / name) for name in ['project.json', 'images.npy', 'masks.npy']}
    with AnalysisStore(path) as store:
        state = store.state()
        populations = state['populations']
        populations[0].update(name='T cells', fluorescence_channel=0)
        populations[1].update(name='Antigen-presenting cells', reporter_channel=None)
        saved = store.configure(populations, base_revision=0, reviewer='Reviewer')
        assert saved['revision'] == 1
        assert saved['mode'] == 'contacts'
        assert saved['metadata']['pixel_size_yx_um'] == [2, 1]
    with AnalysisStore(path) as store:
        assert store.state()['populations'] == populations
    assert before == {name: sha256(path / name) for name in before}


def test_approval_requires_saved_reviews_and_freezes_pixels(tmp_path):
    with AnalysisStore(fixture(tmp_path)) as store:
        with pytest.raises(ValueError, match='Review and save'):
            store.approve_masks(base_revision=0, reviewer='Reviewer')
        approve_all(store)
        state = store.approve_masks(base_revision=0, reviewer='Reviewer')
        frozen = state['approved_masks']['A']
        assert np.array_equal(store._load(frozen), store.dataset.arrays['masks'][:, 0])
        original_hash = frozen['sha256']
        approve_plane(store, 1, 0, np.zeros((16, 16), np.uint32))
        assert store.state()['approved_masks']['A']['stale']
        assert sha256(store.root / frozen['file']) == original_hash


def test_compare_and_swap_and_restore(tmp_path):
    path = fixture(tmp_path)
    with AnalysisStore(path) as store:
        populations = store.state()['populations']
        store.configure(populations, base_revision=0, reviewer='First')
        with pytest.raises(Conflict, match='newer analysis'):
            store.configure(populations, base_revision=0, reviewer='Second')
        populations[0]['name'] = 'Revised name'
        store.configure(populations, base_revision=1, reviewer='First')
        result = store.restore(1, base_revision=2, reviewer='First', notes='Undo rename')
        assert result['revision'] == 3
        assert result['populations'][0]['name'] == 'Helpers'
        assert store.history()[0]['operation'] == 'restore:1'
    with AnalysisStore(path) as store:
        assert store.state()['revision'] == 3


def test_concurrent_analysis_saves_have_one_winner(tmp_path):
    path = fixture(tmp_path)
    with AnalysisStore(path) as first, AnalysisStore(path) as second:
        def save(store):
            try:
                store.configure(store.state()['populations'], base_revision=0, reviewer='Reviewer')
                return True
            except Conflict:
                return False
        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(save, [first, second])) == [False, True]


def test_late_result_and_escaping_paths_are_rejected(tmp_path):
    path = fixture(tmp_path)
    with AnalysisStore(path) as store:
        approve_all(store)
        state = store.approve_masks(base_revision=0, reviewer='Reviewer')
        signature = state['approved_masks']['A']['signature']
        approve_plane(store, 0, 0)
        with pytest.raises(Conflict, match='Masks changed'):
            store._commit(state, 1, 'Worker', 'late_result', expected=signature)
        with pytest.raises(ValueError, match='array name'):
            store._load({'file': '../images.npy', 'sha256': ''})
        with pytest.raises(ValueError, match='separate candidate'):
            bad = store.state()['populations']
            bad[1]['candidates'] = [0]
            store.configure(bad, base_revision=1, reviewer='Reviewer')


def test_original_coordinates_and_raw_intensity_frame(tmp_path):
    with AnalysisStore(fixture(tmp_path)) as store:
        assert store.state()['source_frames'] == [1, 3, 6, 10]
        plane = store.frame(3, 1)
        assert plane['width'] == 16 and plane['height'] == 16
        assert plane['frame'] == 3
        with pytest.raises(ValueError):
            store.frame(-1)


def test_saved_execution_profile_rejects_credentials(tmp_path):
    with AnalysisStore(fixture(tmp_path)) as store:
        with pytest.raises(ValueError):
            store.save_preset('private', {'kind': 'ssh', 'password': 'not-a-real-secret'},
                              kind='execution_profiles', base_revision=0, reviewer='R')
        assert store.state()['revision'] == 0
