"""Deterministic checks of contact semantics, not biological accuracy estimates."""
from copy import deepcopy
import csv
import json

import numpy as np
import pytest

from cytotoxicvision.interactions import (cell_histories, detect, export_tables,
                                         pairwise_score, review, timing_score)


def nodes_for(masks):
    nodes = []
    for frame, populations in enumerate(masks):
        for population, labels in zip(('A', 'B'), populations):
            for label in np.unique(labels):
                if label:
                    y, x = np.mean(np.argwhere(labels == label), axis=0)
                    nodes.append(dict(population=population, frame=frame, label=int(label),
                                      track=int(label), x=float(x), y=float(y), parent=None))
    return nodes


def movie(contacts=(False, True, True, True, False, False, False, False)):
    masks = np.zeros((len(contacts), 2, 12, 14), np.uint32)
    masks[:, 0, 4, 4] = 7
    for frame, contact in enumerate(contacts):
        masks[frame, 1, 4, 5 if contact else 10] = 12
    return masks, nodes_for(masks)


def shared_movie():
    masks = np.zeros((15, 2, 36, 36), np.uint32)
    for frame in range(15):
        masks[frame, 0, 10, 10] = 7
        masks[frame, 0, 2, 2] = 2
        by, bx = (10, 11) if 2 <= frame <= 8 else (20, 20)
        masks[frame, 1, by, bx] = 12
        cy, cx = (11, 10) if 5 <= frame <= 11 else (25, 25)
        masks[frame, 1, cy, cx] = 3
        ay, ax = (by-1, bx) if 7 <= frame <= 10 else (30, 30)
        masks[frame, 0, ay, ax] = 9
    return masks, nodes_for(masks)


def confirmed(result):
    for event in result['episodes']:
        result = review(result, episode_id=event['id'], contact='confirmed', reviewer='Reviewer')
    return result


def table(path):
    with path.open(newline='', encoding='utf-8') as handle:
        return list(csv.DictReader(handle))


def test_shared_death_acceptance_and_reviewed_zero_contact_cell(tmp_path):
    masks, nodes = shared_movie()
    original = masks.copy()
    result = detect(masks, nodes, outcomes=True, times=list(range(15)), distance_threshold=1)
    assert [(e['track_a'], e['track_b'], e['start_frame'], e['end_frame']) for e in result['episodes']] == [
        (7, 12, 2, 8), (7, 3, 5, 11), (9, 12, 7, 10)]
    assert all(e['simultaneous_partners'] for e in result['episodes'])
    result = confirmed(result)
    result = review(result, action='death', reviewer='Reviewer', cell_b='B:12', frame=12,
                    evidence='Manual synthetic death annotation')
    for cell in ('A:7', 'A:9', 'A:2'):
        result = review(result, action='cell', cell_id=cell, reviewer='Reviewer')
    exported = export_tables(result, tmp_path/'reviewed')
    assert len(table(exported/'contacts.csv')) == 3
    assert len(table(exported/'deaths.csv')) == 1
    assert table(exported/'deaths.csv')[0]['attribution'] == 'unresolved'
    histories = {row['cell_id']: row for row in table(exported/'cell_history.csv')}
    assert histories['A:7']['observed_contacts'] == '2'
    assert histories['A:2']['observed_contacts'] == '0'
    assert histories['A:2']['zero_contact_confirmed'] == 'True'
    assert all(row['individually_attributed_kills'] == '0' for row in histories.values())
    manifest = json.loads((exported/'manifest.json').read_text())
    assert manifest['unique_observed_deaths'] == 1
    assert manifest['individually_attributed_kills'] == 0
    assert np.array_equal(masks, original)
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    with pytest.raises(FileExistsError):
        export_tables(result, exported)


def test_only_explicit_attribution_counts_individual_kills():
    result = confirmed(detect(*shared_movie(), outcomes=True))
    result = review(result, action='death', cell_b='B:12', frame=12, evidence='Manual observation', reviewer='R')
    death = result['deaths'][0]['id']
    event = next(e for e in result['episodes'] if e['track_a'] == 7 and e['track_b'] == 12)
    result = review(result, action='outcome', episode_id=event['id'], outcome='lethal', death_id=death,
                    evidence='Reviewed death-associated contact', reviewer='R')
    assert result['deaths'][0]['attribution'] == 'unresolved'
    with pytest.raises(ValueError, match='reviewed lethal contact'):
        review(result, action='attribute', death_id=death, attribution='individual', contributors=['A:9'], evidence='Evidence', reviewer='R')
    result = review(result, action='attribute', death_id=death, attribution='individual', contributors=['A:7'],
                    evidence='Additional independent evidence resolves the contributor', reviewer='R')
    result = review(result, action='cell', cell_id='A:7', reviewer='R')
    history = next(h for h in cell_histories(result) if h['cell_id'] == 'A:7')
    assert history['individually_attributed_kills'] == 1
    before = deepcopy(result)
    updated = review(result, action='contact', episode_id=event['id'], contact='uncertain', reviewer='R')
    assert updated['deaths'][0]['attribution'] == 'unresolved'
    assert next(h for h in cell_histories(updated) if h['cell_id'] == 'A:7')['observed_contacts'] is None
    assert result == before


def test_shared_attribution_counts_one_death_and_no_individual_kill(tmp_path):
    result = confirmed(detect(*shared_movie(), outcomes=True))
    result = review(result, action='death', cell_b='B:12', frame=12, evidence='Observed death', reviewer='R')
    death = result['deaths'][0]['id']
    for event in [e for e in result['episodes'] if e['cell_b'] == 'B:12']:
        result = review(result, action='outcome', episode_id=event['id'], outcome='lethal', death_id=death,
                        evidence='Shared involvement remains plausible', reviewer='R')
    result = review(result, action='attribute', death_id=death, attribution='shared', contributors=['A:7', 'A:9'],
                    evidence='Reviewed evidence supports joint involvement', reviewer='R')
    path = export_tables(result, tmp_path/'shared')
    manifest = json.loads((path/'manifest.json').read_text())
    assert manifest['unique_observed_deaths'] == 1
    assert manifest['individually_attributed_kills'] == 0


def test_anisotropic_distance_and_unknown_units():
    masks = np.zeros((1, 2, 8, 8), np.uint32)
    masks[0, 0, 1, 1] = 1
    masks[0, 1, 3, 4] = 2
    result = detect(masks, nodes_for(masks), pixel_size=(2, 1), distance_threshold=5)
    row = result['measurements'][0]
    assert row['distance'] == 5
    assert row['distance_units'] == 'um'
    unknown = detect(masks, nodes_for(masks))
    assert unknown['measurements'][0]['distance'] == pytest.approx(np.sqrt(13))
    assert unknown['measurements'][0]['distance_units'] == 'px'
    assert result['episodes'][0]['observed_span_s'] is None


def test_timing_hand_calculation_rings_and_normalisation():
    target = np.zeros((7, 8), bool)
    target[3, 3] = True
    signal = np.zeros(target.shape)
    signal[3, 4], signal[3, 5], signal[3, 6] = 2, 4, 6
    assert timing_score(target, signal) == pytest.approx(2/12 + 4/12/2 + 6/12/3)
    assert timing_score(target, 5*signal) == pytest.approx(.5)
    assert timing_score(target, signal/12, normalisation='provided') == pytest.approx(.5)
    signal[4, 4] = 12  # sqrt(2) lies in the first ring.
    assert timing_score(target, signal) == pytest.approx(18/24)
    signal[3, 3] = 24  # The target interior is outside every k >= 1 ring.
    assert timing_score(target, signal) == pytest.approx(18/48)
    assert timing_score(target, np.zeros_like(signal)) is None
    with pytest.raises(ValueError, match='background=0'):
        timing_score(target, signal, normalisation='provided', background=2)


def test_pairwise_hand_calculation_and_missing_signal():
    source = np.zeros((5, 7), bool)
    source[2, 3] = source[2, 5] = True
    target = np.zeros_like(source)
    target[2, 2] = True
    signal = np.full(source.shape, 2.)
    signal[2, 3], signal[2, 5] = 6, 8
    assert pairwise_score(source, target, signal, radius=2, weight_scale=1, background=2) == pytest.approx(.2)
    assert pairwise_score(source, target, np.zeros(source.shape)) is None
    signal[2, 3] = np.nan
    assert pairwise_score(source, target, signal) is None


def test_timing_requires_nanowell_and_does_not_assign_pooled_signal():
    masks, nodes = movie((True, True, True))
    signal = (masks[:, 0] > 0).astype(float)
    with pytest.raises(ValueError, match='nanowell'):
        detect(masks, nodes, fluorescence=signal, method='timing')
    result = detect(masks, nodes, fluorescence=signal, method='timing', nanowell_mask=np.ones(masks.shape[-2:], bool))
    assert len(result['episodes']) == 1
    masks[:, 0, 9, 9] = 8
    result = detect(masks, nodes_for(masks), fluorescence=signal, method='timing', nanowell_mask=np.ones(masks.shape[-2:], bool))
    assert result['episodes'] == []
    assert all(r['timing_score'] is not None for r in result['measurements'])
    assert all(r['contact_candidate'] is None for r in result['measurements'])
    assert all('pooled_signal_cannot_identify_partner' in r['flags'] for r in result['measurements'])


def test_persistence_irregular_times_and_missing_acquisition_frames():
    masks, nodes = movie((True, True, True))
    result = detect(masks, nodes, times=[2, 5, 17], source_frames=[10, 12, 13])
    assert len(result['episodes']) == 2
    assert all('below_minimum_persistence' in e['flags'] for e in result['episodes'])
    result = detect(masks, nodes, times=[2, 5, 17], source_frames=[10, 12, 13], gap_policy='bridge_missing', max_gap=1)
    assert len(result['episodes']) == 1
    event = result['episodes'][0]
    assert event['observed_span_s'] == 15
    assert event['continuous_duration_s'] is None
    assert event['source_start_frame'] == 10
    assert 'missing_observations_within_interval' in event['flags']
    assert 'incomplete_offset_boundary' in event['flags']


def test_missing_detections_are_unknown_and_observed_separations_split():
    masks, _ = movie((True, True, True))
    masks[1, 0] = 0
    result = detect(masks, nodes_for(masks), gap_policy='bridge_missing', max_gap=1)
    assert len(result['episodes']) == 1
    assert result['episodes'][0]['observed_samples'] == 2
    assert 'missing_observations_within_interval' in result['episodes'][0]['flags']
    masks, nodes = movie((True, False, True))
    result = detect(masks, nodes, gap_policy='bridge_missing', max_gap=1)
    assert len(result['episodes']) == 2


def test_nonlethal_requires_explicit_sufficient_observed_follow_up():
    result = confirmed(detect(*movie(), outcomes=True, follow_up_frames=3))
    event = result['episodes'][0]['id']
    kwargs = dict(action='outcome', episode_id=event, outcome='non-lethal', reviewer='R', evidence='Observed survival')
    with pytest.raises(ValueError, match='explicit reviewed observation'):
        review(result, follow_up_end_frame=6, **kwargs)
    with pytest.raises(ValueError, match='Insufficient follow-up'):
        review(result, follow_up_end_frame=5, follow_up_observed=True, **kwargs)
    reviewed = review(result, follow_up_end_frame=6, follow_up_observed=True, **kwargs)
    assert reviewed['episodes'][0]['outcome'] == 'non-lethal'
    death = review(result, action='death', cell_b='B:12', frame=5, evidence='Manual observation', reviewer='R')
    with pytest.raises(ValueError, match='conflicts'):
        review(death, follow_up_end_frame=6, follow_up_observed=True, **kwargs)


def test_movie_end_and_missing_followup_cannot_be_nonlethal():
    result = confirmed(detect(*movie((False, True, True, True)), outcomes=True))
    with pytest.raises(ValueError, match='observed follow-up'):
        review(result, action='outcome', episode_id=result['episodes'][0]['id'], outcome='non-lethal', reviewer='R',
               evidence='No basis', follow_up_end_frame=3, follow_up_observed=True)
    masks, _ = movie()
    masks[5, 1] = 0
    result = confirmed(detect(masks, nodes_for(masks), outcomes=True))
    with pytest.raises(ValueError, match='Missing target detections'):
        review(result, action='outcome', episode_id=result['episodes'][0]['id'], outcome='non-lethal', reviewer='R',
               evidence='Later cell reappeared', follow_up_end_frame=7, follow_up_observed=True)


def test_reporter_is_measurement_and_proposal_not_death():
    masks, nodes = movie()
    signal = np.where(masks[:, 1] > 0, 42, 2).astype(float)
    result = detect(masks, nodes, reporter=signal, reporter_threshold=20, outcomes=True)
    assert result['deaths'] == []
    assert len(result['death_proposals']) == 1
    assert result['target_measurements'][0]['reporter_mean'] == 42
    assert result['target_measurements'][0]['reporter_signal'] == 40
    result = review(result, action='death', cell_b='B:12', frame=2, basis='reporter-supported',
                    evidence='Reviewer inspected cell-associated reporter', reviewer='R')
    assert len(result['deaths']) == 1
    updated = review(result, action='death', cell_b='B:12', frame=3, evidence='Revised observation time', reviewer='R')
    assert len(updated['deaths']) == 1
    assert updated['deaths'][0]['id'] == result['deaths'][0]['id']


def test_contacts_only_disallows_outcomes_and_unreviewed_cells_are_not_zero(tmp_path):
    result = detect(*movie((False, False)))
    assert cell_histories(result)[0]['observed_contacts'] is None
    assert not cell_histories(result)[0]['zero_contact_confirmed']
    with pytest.raises(ValueError, match='Enable Contacts and outcomes'):
        review(result, action='death', cell_b='B:12', frame=1, reviewer='R', evidence='Observation')
    path = export_tables(result, tmp_path/'diagnostic', reviewed_only=False)
    assert not (path/'outcomes.csv').exists()
    assert not (path/'deaths.csv').exists()
    assert table(path/'cell_history.csv')[0]['observed_contacts'] == ''


def test_manual_contact_adjustment_partner_and_json_roundtrip():
    masks, nodes = movie((False, False, False, False))
    masks[:, 1, 9, 9] = 3
    result = detect(masks, nodes_for(masks))
    added = review(result, action='add_contact', cell_a='A:7', cell_b='B:12', start_frame=1, end_frame=2,
                   reviewer='R', notes='Manually observed contact despite threshold')
    event = added['episodes'][0]
    assert event['origin'] == 'manual'
    assert result['episodes'] == []
    adjusted = review(added, action='contact', episode_id=event['id'], cell_b='B:3', end_frame=3, reviewer='R')
    assert adjusted['episodes'][0]['cell_b'] == 'B:3'
    assert adjusted['history'][-1]['previous']['cell_b'] == 'B:12'
    reopened = json.loads(json.dumps(adjusted, allow_nan=False))
    assert reopened == adjusted
    with pytest.raises(ValueError, match='cannot overlap'):
        review(adjusted, action='add_contact', cell_a='A:7', cell_b='B:3', start_frame=2, end_frame=3, reviewer='R')


def test_review_completion_invalidation_and_spreadsheet_safety(tmp_path):
    result = detect(*movie())
    with pytest.raises(ValueError, match='every proposed contact'):
        review(result, action='cell', cell_id='A:7', reviewer='R')
    result = review(result, episode_id=result['episodes'][0]['id'], contact='confirmed', reviewer='=FORMULA()', notes='@danger')
    result = review(result, action='cell', cell_id='A:7', reviewer='R')
    path = export_tables(result, tmp_path/'csv')
    row = table(path/'contacts.csv')[0]
    assert row['reviewer'] == "'=FORMULA()"
    assert row['notes'] == "'@danger"
    stale = review(result, action='invalidate', cell_ids=['A:7'], reason='Mask edited', reviewer='R')
    assert stale['episodes'][0]['contact'] == 'needs_review'
    assert cell_histories(stale)[0]['observed_contacts'] is None
    assert result['episodes'][0]['contact'] == 'confirmed'


@pytest.mark.parametrize('kwargs', [
    {'distance_threshold': float('nan')}, {'minimum_samples': True}, {'candidate_radius': -1},
    {'fluorescence_threshold': 2}, {'pixel_size': [0, 1]}, {'source_frames': [0, 0]},
    {'times': [1, 0]}, {'method': 'unknown'}, {'follow_up_frames': 0}, {'gap_policy': 'invent'},
])
def test_invalid_settings_are_rejected(kwargs):
    with pytest.raises(ValueError):
        detect(*movie((True, True)), **kwargs)


def test_missing_or_duplicate_tracking_detection_rejected():
    masks, nodes = movie((True, True))
    with pytest.raises(ValueError, match='Every mask'):
        detect(masks, nodes[:-1])
    with pytest.raises(ValueError, match='once per frame'):
        detect(masks, nodes + [nodes[0]])
    with pytest.raises(ValueError, match='raw fluorescence'):
        detect(masks, nodes, method='pairwise')


def test_missing_signal_and_missing_background_remain_none():
    masks, nodes = movie((True,))
    result = detect(masks, nodes, fluorescence=np.zeros((1, 12, 14)), method='combined')
    assert result['measurements'][0]['fluorescence_score'] is None
    assert result['measurements'][0]['contact_candidate'] is True
    assert 'missing_fluorescence_signal' in result['episodes'][0]['flags']
    masks = np.ones((1, 2, 4, 4), np.uint32)
    result = detect(masks, nodes_for(masks), fluorescence=np.ones((1, 4, 4)), method='pairwise')
    assert result['measurements'][0]['fluorescence_background'] is None
    assert result['measurements'][0]['contact_candidate'] is None
    assert result['episodes'] == []


def test_signal_revision_changes_identity_and_diagnostic_keeps_noncontacts(tmp_path):
    masks, nodes = movie((False, False))
    signal = np.zeros((2, 12, 14))
    original = detect(masks, nodes, fluorescence=signal, outcomes=True)
    signal[:, 4, 4] = 1
    changed = detect(masks, nodes, fluorescence=signal, outcomes=True)
    assert original['id'] != changed['id']
    assert original['input_hashes']['fluorescence'] != changed['input_hashes']['fluorescence']
    path = export_tables(changed, tmp_path/'diagnostic', reviewed_only=False)
    assert len(table(path/'measurements.csv')) == 2
    uncertain = review(changed, action='death', cell_b='B:12', frame=1, status='uncertain',
                       evidence='Observation remains ambiguous', reviewer='R')
    path = export_tables(uncertain, tmp_path/'uncertain', reviewed_only=False)
    assert len(table(path/'deaths.csv')) == 1
    assert json.loads((path/'manifest.json').read_text())['unique_observed_deaths'] == 0


def test_follow_up_flags_describe_available_observations():
    enough = detect(*movie(), outcomes=True)
    event = enough['episodes'][0]
    assert event['available_follow_up_frames'] == 4
    assert 'insufficient_follow_up' not in event['flags']
    censored = detect(*movie((False, True, True, True)), outcomes=True)
    assert 'insufficient_follow_up' in censored['episodes'][0]['flags']


def test_equal_timestamps_remain_observed_without_invented_elapsed_time():
    result = detect(*movie((True, True)), times=[2, 2])
    assert result['episodes'][0]['observed_span_s'] == 0
    assert result['times_s'] == [2., 2.]
