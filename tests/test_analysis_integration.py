"""Saved workspace checks with a real tracker and deterministic synthetic pixels."""
import json
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest
import tifffile

from cytotoxicvision.analysis import AnalysisStore
from cytotoxicvision.common import Conflict, sha256
from cytotoxicvision.project import create_project
from cytotoxicvision.review import encoded


def prepared(tmp_path, tracker='nearest', mode='contacts'):
    labels = np.zeros((8, 2, 16, 16), np.uint32)
    labels[:, 0, 4:7, 4:7] = 1
    for frame in range(8):
        start = 7 if 1 <= frame <= 3 else 10
        labels[frame, 1, 4:7, start:start+3] = 1
    images = np.zeros((8, 3, 16, 16), np.uint16)
    images[:, :2] = labels*100
    images[:, 2] = np.where(labels[:, 1] > 0, 42, 2)
    path = create_project(tmp_path/'field', images, labels, axes='TCYX', mask_axes='TCYX',
                          channel_names=['Contact signal', 'Population B', 'Reporter'],
                          mask_names=['T cells', 'Presenting cells'], image_channels=[0, 1],
                          pixel_size_yx_um=[.7, .4], timestamps_s=[0, 2, 4, 8, 11, 17, 20, 29],
                          provenance={'source_frames': list(range(10, 18)), 'z': 'max'})
    store = AnalysisStore(path)
    populations = store.state()['populations']
    populations[0]['fluorescence_channel'] = 0
    populations[1]['reporter_channel'] = 2
    store.configure(populations, mode=mode, base_revision=0, reviewer='R')
    for frame in range(8):
        for channel in range(2):
            current = store.masks.frame('image', frame, native=True)['channels'][channel]
            store.masks.save(dict(video='image', frame=frame, channel=channel, reviewer='R', status='correct',
                notes='Synthetic fixture reviewed', request_id=str(uuid4()), original_hash=current['original_hash'],
                base_revision=current['revision'], labels=encoded(labels[frame, channel]), objects={}, actions=[]))
    store.approve_masks(base_revision=1, reviewer='R')
    store.run_tracking(method=tracker, base_revision=2, reviewer='R', options={'max_distance': 10})
    store.approve_tracks(base_revision=3, reviewer='R')
    return store, labels


@pytest.mark.parametrize('tracker', ['nearest', 'btrack'])
def test_tracking_review_contact_export_and_reopen(tmp_path, tracker):
    if tracker == 'btrack':
        pytest.importorskip('btrack')
    store, labels = prepared(tmp_path, tracker)
    path = store.project
    original = {name: sha256(path/name) for name in ('project.json', 'images.npy', 'masks.npy')}
    try:
        state = store.detect_contacts(base_revision=4, reviewer='R', options={'distance_threshold': .5})
        assert state['contacts']['settings']['population_names'] == ['T cells', 'Presenting cells']
        assert state['contacts']['provenance']['input_analysis_revision'] == 4
        assert state['contacts']['provenance']['tracks']['A']['method'] == tracker
        assert np.array_equal(store._load(state['tracks']['A']['masks']), labels[:, 0])
        assert np.array_equal(store._load(state['tracks']['B']['masks']), labels[:, 1])
        assert len(state['contacts']['episodes']) == 1
        event = state['contacts']['episodes'][0]
        assert (event['start_frame'], event['end_frame']) == (1, 3)
        assert (event['source_start_frame'], event['source_end_frame']) == (11, 13)
        assert event['observed_span_s'] == 6
        state = store.review_contact(base_revision=5, reviewer='R', episode_id=event['id'], contact='confirmed')
        state = store.review_contact(base_revision=6, reviewer='R', action='cell', cell_id=event['cell_a'])
        saved_revision = state['revision']
    finally:
        store.close()
    with AnalysisStore(path) as reopened:
        assert reopened.state()['revision'] == saved_revision
        assert reopened.state()['contacts']['episodes'][0]['contact'] == 'confirmed'
        result = reopened.export(tmp_path/'export')
        assert result['revision'] == saved_revision
    exported = tmp_path/'export'
    assert np.array_equal(tifffile.imread(exported/'masks_corrected.tif'), labels)
    assert len(json.loads((exported/'correction_history.json').read_text())) == 2
    assert json.loads((exported/'mask_correction_history.json').read_text())['saved_revisions'] == 16
    for name in ('manifest.json', 'analysis_manifest.json'):
        manifest = json.loads((exported/name).read_text())
        assert all(sha256(exported/file) == checksum for file, checksum in manifest['files'].items())
    metadata = json.loads((exported/'analysis_manifest.json').read_text())
    assert metadata['pixel_size_yx_um'] == [.7, .4]
    assert metadata['source_frames'] == list(range(10, 18))
    assert metadata['z'] == 'max'
    with tifffile.TiffFile(exported/'masks_corrected.tif') as tif:
        assert 'PhysicalSizeX="0.4"' in tif.ome_metadata
        assert 'PhysicalSizeY="0.7"' in tif.ome_metadata
        assert 'DeltaT="29"' in tif.ome_metadata or 'DeltaT="29.0"' in tif.ome_metadata
    assert original == {name: sha256(path/name) for name in original}


def test_failed_tiff_export_leaves_no_partial_destination(tmp_path, monkeypatch):
    store, _ = prepared(tmp_path)
    try:
        store.detect_contacts(base_revision=4, reviewer='R', options={'distance_threshold': .5})
        def fail(*args, **kwargs):
            raise OSError('Simulated full output device')
        monkeypatch.setattr('cytotoxicvision.analysis.tifffile.imwrite', fail)
        with pytest.raises(OSError, match='Simulated full'):
            store.export(tmp_path/'incomplete')
        assert not (tmp_path/'incomplete').exists()
        assert not list(tmp_path.glob('.incomplete-*'))
    finally:
        store.close()


def test_timing_nanowell_confirmation_and_raw_reporter(tmp_path):
    store, _ = prepared(tmp_path, mode='outcomes')
    try:
        with pytest.raises(ValueError, match='nanowell'):
            store.detect_contacts(base_revision=4, reviewer='R', options={'method': 'timing'})
        state = store.detect_contacts(base_revision=4, reviewer='R', options={'method': 'timing', 'nanowell_full_frame': True})
        assert state['contacts']['provenance']['nanowell_full_frame_confirmed'] is True
        assert state['contacts']['target_measurements'][0]['reporter_mean'] == 42
        assert state['contacts']['target_measurements'][0]['reporter_signal'] == 40
        assert state['contacts']['deaths'] == []
        with pytest.raises(ValueError, match='saved workspace'):
            store.detect_contacts(base_revision=state['revision'], reviewer='R', options={'times': list(range(8))})
    finally:
        store.close()


def test_stale_mask_blocks_export_and_retains_saved_contact(tmp_path):
    store, labels = prepared(tmp_path)
    try:
        state = store.detect_contacts(base_revision=4, reviewer='R', options={'distance_threshold': .5})
        event_id = state['contacts']['episodes'][0]['id']
        current = store.masks.frame('image', 1, native=True)['channels'][0]
        corrected = labels[1, 0].copy()
        corrected[4, 4] = 0
        store.masks.save(dict(video='image', frame=1, channel=0, reviewer='R', status='corrected',
            notes='Change after contact analysis', request_id=str(uuid4()), original_hash=current['original_hash'],
            base_revision=current['revision'], labels=encoded(corrected), objects={}, actions=[{'action': 'erase'}]))
        with pytest.raises(ValueError, match='Current approved tracks'):
            store.export(tmp_path/'stale')
        assert not (tmp_path/'stale').exists()
        assert store.state()['contacts']['episodes'][0]['id'] == event_id
        assert store.state()['contacts']['stale']
    finally:
        store.close()


def test_export_approved_tracks_before_contact_analysis(tmp_path):
    import csv
    store, labels = prepared(tmp_path)
    try:
        assert store.state()['contacts'] is None
        result = store.export(tmp_path/'tracks-only', stage='tracking')
        folder = Path(result['directory'])
        rows = list(csv.DictReader((folder/'tracks.csv').open()))
        assert len(rows) == 16
        assert rows[0]['frame'] == '10' and rows[0]['local_frame'] == '0'
        assert float(rows[0]['x_um']) == float(rows[0]['x']) * .4
        assert not (folder/'contacts.csv').exists()
        assert np.array_equal(tifffile.imread(folder/'masks_corrected.tif'), labels)
        manifest = json.loads((folder/'analysis_manifest.json').read_text())
        assert manifest['stage'] == 'tracking'
        assert manifest['tracks']['A']['status'] == 'approved'
        assert all(sha256(folder/file) == checksum for file, checksum in manifest['files'].items())
    finally:
        store.close()


def test_export_refuses_newer_identity_revision_even_with_same_masks(tmp_path, monkeypatch):
    store, _ = prepared(tmp_path)
    try:
        old = store.state()
        with AnalysisStore(store.project) as other:
            node = old['tracks']['A']['nodes'][0]
            other.edit_track(population='A', action='split', track=node['track'], frame=3,
                             base_revision=old['revision'], reviewer='Other reviewer')
        monkeypatch.setattr(store, 'state', lambda: old)
        with pytest.raises(Conflict, match='Analysis changed before export'):
            store.export(tmp_path / 'old-tracks', stage='tracking')
        assert not (tmp_path / 'old-tracks').exists()
    finally:
        store.close()


def test_exported_trajectory_changes_replay_split_join_and_restore(tmp_path):
    store, _ = prepared(tmp_path)
    try:
        original = store.state()
        track = original['tracks']['A']['nodes'][0]['track']
        split = store.edit_track(population='A', action='split', track=track, frame=3,
                                 base_revision=4, reviewer='First reviewer', notes='Inspect crossing')
        fragment = next(n['track'] for n in split['tracks']['A']['nodes'] if n['frame'] == 3)
        joined = store.edit_track(population='A', action='join', track=track, frame=3, other=fragment,
                                  base_revision=5, reviewer='Second reviewer', notes='Continuous identity')
        store.restore(4, base_revision=joined['revision'], reviewer='Third reviewer', notes='Return to baseline')
        current = store.approve_tracks(base_revision=7, reviewer='Third reviewer')
        folder = Path(store.export(tmp_path/'trajectory-audit', stage='tracking')['directory'])
        audit = json.loads((folder/'trajectory_correction_history.json').read_text())
        assert audit['source_frames'] == list(range(10, 18))
        assert audit['exported_analysis_revision'] == current['revision']
        assert [e['operation'] for e in audit['events']] == ['track', 'track:split', 'track:join', 'restore:4']
        split_event = audit['events'][1]
        assert split_event['reviewer'] == 'First reviewer'
        assert split_event['notes'] == 'Inspect crossing'
        assert split_event['source_identity'] == store.dataset.identity
        assert split_event['changes'][0]['source_frame'] == 13
        assert split_event['changes'][0]['local_frame'] == 3
        assert split_event['changes'][0]['old']['track'] == track
        assert split_event['changes'][0]['new']['track'] == fragment
        replayed = {}
        for event in audit['events']:
            for change in event['changes']:
                key = (change['population'], change['local_frame'], change['label'])
                assert replayed.get(key) == change['old']
                if change['new'] is None:
                    replayed.pop(key)
                else:
                    replayed[key] = change['new']
        expected = {(key, node['frame'], node['label']):
                    {k: v for k, v in node.items() if k not in ('population', 'frame', 'label', 'source_frame')}
                    for key, tracked in current['tracks'].items() for node in tracked['nodes']}
        assert replayed == expected
        manifest = json.loads((folder/'analysis_manifest.json').read_text())
        assert manifest['files']['trajectory_correction_history.json'] == sha256(folder/'trajectory_correction_history.json')
    finally:
        store.close()
