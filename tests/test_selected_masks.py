"""Saved selected-boundary review and constraint checks on generated masks."""
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest

from cytotoxicvision.analysis import AnalysisStore
from cytotoxicvision.common import Conflict, sha256
from cytotoxicvision.project import Dataset, create_project
from cytotoxicvision.review import ReviewStore, encoded
from cytotoxicvision.selected_masks import preserve_identities
from test_analysis_integration import prepared


def save(editor, labels, *, frame=1, channel=0, action='erase'):
    current = editor.frame('image', frame, native=True)['channels'][channel]
    return editor.save(dict(video='image', frame=frame, channel=channel, reviewer='R', status='corrected',
        notes='Synthetic selected-boundary edit', request_id=str(uuid4()), original_hash=current['original_hash'],
        base_revision=current['revision'], labels=encoded(labels), objects={}, actions=[{'action': action}]))


def opened(store):
    result = store.create_selected_review(base_revision=store.state()['revision'], reviewer='R')
    dataset = Dataset(result['directory'])
    return dataset, ReviewStore(dataset, dataset.run/'review')


def retrack(store, method='nearest'):
    return store.prepare_selected_tracking(base_revision=store.state()['revision'], reviewer='R', method=method,
                                           options={'max_distance': 10})


def test_corrected_selected_masks_preview_adopt_and_reopen(tmp_path):
    store, labels = prepared(tmp_path)
    project = store.project
    original = {name: sha256(project/name) for name in ('project.json', 'images.npy', 'masks.npy')}
    try:
        store.detect_contacts(base_revision=4, reviewer='R', options={'distance_threshold': .5})
        dataset, editor = opened(store)
        try:
            selected_path = dataset.run
            assert np.array_equal(dataset.arrays['masks'], labels)
            corrected = labels[1, 0].copy()
            corrected[4, 4] = 0
            save(editor, corrected)
            state = store.state()
            assert state['tracks']['A']['stale']
            assert not state['tracks']['B']['stale']
            assert state['contacts']['stale']
            old_file = state['tracks']['A']['masks']
            preview = retrack(store)
            pending = preview['selected_review']['pending']
            assert pending['comparison']['A']['changed_pixels'] == 1
            assert preview['tracks']['A']['masks'] == old_file
            assert store._load(old_file)[1, 4, 4] == 1
            assert store._load(pending['tracks']['A']['masks'])[1, 4, 4] == 0
            state = store.adopt_selected_tracking(base_revision=preview['revision'], reviewer='R')
            assert state['selected_review']['pending'] is None
            assert not state['tracks']['A']['stale']
            assert state['tracks']['A']['status'] == 'unreviewed'
            store.approve_tracks(base_revision=state['revision'], reviewer='R')
        finally:
            dataset.close()
    finally:
        store.close()
    with AnalysisStore(project) as reopened:
        state = reopened.state()
        assert state['tracks']['A']['status'] == 'approved'
        assert reopened._load(state['tracks']['A']['masks'])[1, 4, 4] == 0
        same = reopened.create_selected_review(base_revision=state['revision'], reviewer='R')
        assert Path(same['directory']) == selected_path
        assert same['revision'] == state['revision']
    assert original == {name: sha256(project/name) for name in original}


def test_saved_identity_split_survives_actual_btrack_rerun(tmp_path):
    pytest.importorskip('btrack')
    store, labels = prepared(tmp_path)
    try:
        state = store.edit_track(population='A', action='split', track=1, frame=4, base_revision=4, reviewer='R')
        prior = {(n['frame'], n['label']): n['track'] for n in state['tracks']['A']['nodes']}
        dataset, editor = opened(store)
        try:
            corrected = labels[1, 0].copy()
            corrected[4, 4] = 0
            save(editor, corrected)
            preview = retrack(store, 'btrack')
            candidate = preview['selected_review']['pending']['tracks']['A']
            assert candidate['method'] == 'btrack'
            assert candidate['version'] == '0.7.0' or candidate['version']
            assert candidate['review_constraints']['overridden_links'] > 0
            assert {(n['frame'], n['label']): n['track'] for n in candidate['nodes']} == prior
            assert np.array_equal(store._load(candidate['masks'])[1], corrected)
            adopted = store.adopt_selected_tracking(base_revision=preview['revision'], reviewer='R')
            assert {(n['frame'], n['label']): n['track'] for n in adopted['tracks']['A']['nodes']} == prior
        finally:
            dataset.close()
    finally:
        store.close()


def test_deleted_regions_and_detections_are_not_reconstructed(tmp_path):
    store, labels = prepared(tmp_path)
    try:
        dataset, editor = opened(store)
        try:
            save(editor, np.zeros_like(labels[2, 0]), frame=2, action='delete_cell')
            preview = retrack(store)
            tracked = preview['selected_review']['pending']['tracks']['A']
            assert not store._load(tracked['masks'])[2].any()
            assert all(n['frame'] != 2 for n in tracked['nodes'])
            assert tracked['review_constraints']['removed_protected_detections'] == 1
            store.adopt_selected_tracking(base_revision=preview['revision'], reviewer='R')
            with pytest.raises(ValueError, match='selected-mask review'):
                store.run_tracking(base_revision=store.state()['revision'], reviewer='R', method='nearest')
        finally:
            dataset.close()
    finally:
        store.close()


def test_late_mask_save_invalidates_comparison_without_overwriting_active_result(tmp_path):
    store, labels = prepared(tmp_path)
    try:
        dataset, editor = opened(store)
        try:
            preview = retrack(store)
            old_file = preview['tracks']['A']['masks']
            changed = labels[1, 0].copy()
            changed[4, 4] = 0
            save(editor, changed)
            assert store.state()['selected_review']['pending']['stale']
            with pytest.raises(Conflict, match='changed after the comparison'):
                store.adopt_selected_tracking(base_revision=preview['revision'], reviewer='R')
            assert store.state()['tracks']['A']['masks'] == old_file
        finally:
            dataset.close()
    finally:
        store.close()


def candidate_project(tmp_path):
    masks = np.zeros((3, 6, 16, 16), np.uint32)
    masks[:, :3, 4:7, 4:7] = 1
    masks[:, :3, 4:7, 1:3] = 2
    masks[:, 1, 4:7, 3:7] = 1
    masks[:, 2, 4:7, 2:7] = 1
    masks[:, 3:, 10:13, 10:13] = 1
    images = np.stack([masks[:, 0] > 0, masks[:, 3] > 0], axis=1).astype(np.uint16)*100
    path = create_project(tmp_path/'candidates', images, masks, axes='TCYX', mask_axes='TCYX',
                          mask_names=['A original', 'A wider', 'A overlap', 'B original', 'B two', 'B three'],
                          image_channels=[0, 0, 0, 1, 1, 1])
    store = AnalysisStore(path)
    populations = store.state()['populations']
    populations[0].update(name='Population A', mask_layer=0, candidates=[0, 1, 2])
    populations[1].update(name='Population B', mask_layer=3, candidates=[3, 4, 5])
    store.configure(populations, base_revision=0, reviewer='R')
    for frame in range(3):
        for channel in (0, 3):
            save(store.masks, masks[frame, channel], frame=frame, channel=channel, action='paint')
    store.approve_masks(base_revision=1, reviewer='R')
    store.run_tracking(base_revision=2, reviewer='R', method='nearest')
    store.approve_tracks(base_revision=3, reviewer='R')
    return store, masks


def test_alternative_boundary_protects_other_cells_corrected_pixels_and_undo(tmp_path):
    store, masks = candidate_project(tmp_path)
    try:
        source_hash = sha256(store.project/'masks.npy')
        dataset, editor = opened(store)
        try:
            args = dict(population='A', frame=1, label=1, candidate_label=1, reviewer='R')
            with pytest.raises(Conflict, match='overlaps another'):
                store.replace_selected_contour(candidate_layer=2, base_revision=store.state()['revision'], **args)
            with pytest.raises(ValueError, match='same biological population'):
                store.replace_selected_contour(candidate_layer=3, base_revision=store.state()['revision'], **args)
            state = store.replace_selected_contour(candidate_layer=1, base_revision=store.state()['revision'], **args)
            with editor.connect() as db:
                original = editor.dataset.predictions('image', 1)[0].copy()
                wider = editor.plane(original, editor.latest(db, 'image', 1, 0))
            assert np.all(wider[4:7, 3] == 1)
            assert np.all(wider[4:7, 1:3] == 2)
            with pytest.raises(Conflict, match='corrected pixels'):
                store.replace_selected_contour(candidate_layer=0, base_revision=state['revision'], **args)
            save(editor, original.copy(), action='undo')
            deleted = original.copy()
            deleted[4, 4] = 0
            save(editor, deleted)
            with pytest.raises(Conflict, match='deleted region'):
                store.replace_selected_contour(candidate_layer=0, base_revision=state['revision'], **args)
            save(editor, original.copy(), action='undo')
            final = store.replace_selected_contour(candidate_layer=1, base_revision=state['revision'], **args)
            assert final['tracks']['A']['stale']
            assert len(editor.history('image', 1, 0)) == 5
            assert sha256(store.project/'masks.npy') == source_hash
        finally:
            dataset.close()
    finally:
        store.close()


def test_accepted_lineage_conflict_is_rejected():
    old = [dict(frame=0, label=1, track=1, parent=None, x=0., y=0.),
           dict(frame=1, label=1, track=2, parent=1, x=1., y=0.),
           dict(frame=1, label=2, track=3, parent=1, x=2., y=0.)]
    proposed = [dict(n, parent=None) for n in old[1:]]
    with pytest.raises(Conflict, match='accepted division'):
        preserve_identities(proposed, old, old)


def test_new_detections_stay_separate_from_accepted_trajectory():
    old = [dict(frame=f, label=1, track=7, parent=None, x=float(f), y=0.) for f in (0, 2)]
    proposed = [dict(frame=f, label=1, track=1, parent=None, x=float(f), y=0.) for f in (0, 1, 2)]
    result, report = preserve_identities(proposed, old, old)
    assert result[0]['track'] == result[2]['track'] == 7
    assert result[1]['track'] != 7
    assert report['protected_detections'] == 2


def test_viewer_and_raw_trace_use_saved_selected_geometry(tmp_path):
    import base64
    store, labels = prepared(tmp_path)
    try:
        dataset, editor = opened(store)
        try:
            before = store.trace('A', 1, 2)
            assert before[1]['mean_intensity'] == 2
            corrected = labels[1, 0].copy()
            corrected[4, 7] = 1
            corrected[0, 0] = 2
            save(editor, corrected, action='paint')
            frame = store.frame(1, 2)
            displayed = np.frombuffer(base64.b64decode(frame['masks'][0]), dtype='<u4').reshape(16, 16)
            assert np.array_equal(displayed, corrected)
            assert frame['needs_review']
            assert frame['mask_source'] == 'selected_review'
            node = next(n for n in frame['nodes'] if n['population'] == 'A')
            assert node['x'] == pytest.approx(5.2)
            assert [(n['population'], n['label'], n['track']) for n in frame['unassigned']] == [('A', 2, None)]
            trace = store.trace('A', 1, 2)
            assert trace[1]['mean_intensity'] == 6
            assert trace[1]['needs_review']
            save(editor, np.zeros_like(corrected), action='delete_cell')
            assert store.trace('A', 1, 2)[1]['mean_intensity'] is None
        finally:
            dataset.close()
    finally:
        store.close()


def test_late_selected_mask_edit_rejects_contact_result(tmp_path, monkeypatch):
    from cytotoxicvision import interactions
    store, labels = prepared(tmp_path)
    try:
        dataset, editor = opened(store)
        try:
            revision = store.state()['revision']
            original_detect = interactions.detect
            def delayed(*args, **kwargs):
                result = original_detect(*args, **kwargs)
                corrected = labels[1, 0].copy()
                corrected[4, 4] = 0
                save(editor, corrected)
                return result
            monkeypatch.setattr(interactions, 'detect', delayed)
            with pytest.raises(Conflict, match='Selected masks changed'):
                store.detect_contacts(base_revision=revision, reviewer='R', options={'distance_threshold': .5})
            assert store.state()['revision'] == revision
            assert store.state()['contacts'] is None
        finally:
            dataset.close()
    finally:
        store.close()


def test_selected_history_and_masks_survive_atomic_export(tmp_path):
    import json
    import tifffile
    store, labels = prepared(tmp_path)
    try:
        dataset, editor = opened(store)
        try:
            corrected = labels[1, 0].copy()
            corrected[4, 4] = 0
            save(editor, corrected)
            retrack(store)
            state = store.adopt_selected_tracking(base_revision=store.state()['revision'], reviewer='R')
            state = store.approve_tracks(base_revision=state['revision'], reviewer='R')
            store.detect_contacts(base_revision=state['revision'], reviewer='R', options={'distance_threshold': .5})
            exported = Path(store.export(tmp_path/'selected-export', reviewed_only=False)['directory'])
            assert np.array_equal(tifffile.imread(exported/'masks_corrected.tif')[1, 0], corrected)
            assert json.loads((exported/'selected_mask_correction_history.json').read_text())['saved_revisions'] == 1
            for name in ('manifest.json', 'analysis_manifest.json'):
                manifest = json.loads((exported/name).read_text())
                assert all(sha256(exported/key) == value for key, value in manifest['files'].items())
        finally:
            dataset.close()
    finally:
        store.close()
