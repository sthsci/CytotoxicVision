"""Pair-specific apparent 2D contacts, explicit observations and reviewed exports."""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
import csv
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

import numpy as np

from .common import atomic_json, digest, now, sha256

METHODS = ("distance", "pairwise", "combined", "timing")
CONTACT_STATES = ("unreviewed", "confirmed", "rejected", "uncertain", "needs_review")
OUTCOMES = ("unreviewed", "lethal", "non-lethal", "unresolved")
TIMING_REFERENCE = "https://doi.org/10.1093/bioinformatics/btv355"


def _number(value, name, *, minimum=0, positive=False):
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, float, np.number)) or not np.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    if value < minimum or (positive and value == minimum):
        raise ValueError(f"{name} must be {'greater than' if positive else 'at least'} {minimum}")
    return float(value)


def _integer(value, name, *, minimum=0):
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, np.integer)) or value < minimum:
        raise ValueError(f"{name} must be an integer of at least {minimum}")
    return int(value)


def _cell(population, track):
    if population not in ("A", "B"):
        raise ValueError("Population must be A or B")
    return f"{population}:{_integer(track, 'track', minimum=1)}"


def _spacing(value):
    if value is None:
        return (1., 1.), "px"
    if isinstance(value, (int, float, np.number)):
        value = (value, value)
    if not isinstance(value, (list, tuple, np.ndarray)) or len(value) != 2:
        raise ValueError("pixel_size must be a positive scalar or (Y, X) spacing in micrometres")
    return tuple(_number(v, 'pixel_size', positive=True) for v in value), "um"


def _background(image, outside, rule):
    if rule == "median":
        values = image[outside & np.isfinite(image)]
        return float(np.median(values)) if values.size else None
    return _number(rule, "background", minimum=-float("inf"))


def timing_score(target, fluorescence, *, nanowell_mask=None, normalisation="total", background=0.):
    """Evaluate TIMING equation 6 on pixel-distance rings k <= D < k+1.

    ``total`` divides nonnegative, background-corrected fluorescence by its
    total within the supplied well. The paper does not specify the normalising
    denominator in section 2.6; this explicit convention is recorded separately.
    ``provided`` accepts already normalised, nonnegative fluorescence unchanged.
    The score is pooled over a well and cannot identify an individual effector.
    """
    from scipy.ndimage import distance_transform_edt

    target, image = np.asarray(target, dtype=bool), np.asarray(fluorescence, dtype=float)
    if target.ndim != 2 or target.shape != image.shape or not target.any():
        raise ValueError("TIMING needs a nonempty YX target mask and aligned fluorescence")
    well = np.ones(target.shape, bool) if nanowell_mask is None else np.asarray(nanowell_mask)
    if well.shape != target.shape or well.dtype.kind != 'b' or not well.any() or np.any(target & ~well):
        raise ValueError("The boolean nanowell mask must contain the complete target")
    if not np.isfinite(image[well]).all():
        return None
    if normalisation == "total":
        background = _number(background, "background", minimum=-float("inf"))
        signal = np.maximum(image - background, 0.)
        total = float(signal[well].sum())
        if not np.isfinite(total) or total <= 0:
            return None
        signal = signal / total
    elif normalisation == "provided":
        if background != 0 or np.any(image[well] < 0):
            raise ValueError("Provided TIMING signal must be nonnegative with background=0")
        signal = image
    else:
        raise ValueError("Choose TIMING normalisation 'total' or 'provided'")
    rings = np.floor(distance_transform_edt(~target)).astype(np.int64)
    selected = well & (rings >= 1)
    return float(np.sum(signal[selected] / rings[selected]))


def pairwise_score(source, target, fluorescence, *, pixel_size=None, radius=8., weight_scale=1.6, background=0.):
    """Return the [0, 1] truncated inverse-distance adaptation, or None for no signal."""
    from scipy.ndimage import distance_transform_edt

    source, target = np.asarray(source, bool), np.asarray(target, bool)
    image = np.asarray(fluorescence, float)
    if source.ndim != 2 or source.shape != target.shape or source.shape != image.shape or not source.any() or not target.any():
        raise ValueError("Pairwise scoring needs two nonempty YX masks and aligned fluorescence")
    spacing, _ = _spacing(pixel_size)
    radius = _number(radius, "radius", positive=True)
    weight_scale = _number(weight_scale, "weight_scale", positive=True)
    background = _number(background, "background", minimum=-float("inf"))
    values = image[source]
    if not np.isfinite(values).all():
        return None
    signal = np.maximum(values - background, 0.)
    total = float(signal.sum())
    if not np.isfinite(total) or total <= 0:
        return None
    distances = distance_transform_edt(~target, sampling=spacing)[source]
    weights = np.where(distances <= radius, 1 / (1 + distances / weight_scale), 0.)
    return float(np.dot(signal, weights) / total)


def _inputs(masks, nodes, times, source_frames, pixel_size):
    masks = np.asarray(masks)
    if masks.ndim != 4 or masks.shape[1] != 2 or min(masks.shape) < 1 or masks.dtype.kind not in 'bui':
        raise ValueError("masks must be nonempty T2YX integer instance labels")
    if masks.min() < 0 or masks.max() > np.iinfo(np.uint32).max:
        raise ValueError("Mask labels must fit unsigned 32-bit integers")
    count = len(masks)
    frames = list(range(count)) if source_frames is None else list(source_frames)
    if len(frames) != count or any(type(f) is not int or f < 0 for f in frames) or frames != sorted(set(frames)):
        raise ValueError("source_frames must contain one distinct increasing acquisition index per frame")
    times = [None] * count if times is None else list(times)
    if len(times) != count:
        raise ValueError("Provide one timestamp or None per selected frame")
    previous = None
    for t in times:
        if t is not None:
            _number(t, "timestamp", minimum=-float("inf"))
            if previous is not None and t < previous:
                raise ValueError("Known timestamps must be non-decreasing")
            previous = t
    times = [None if t is None else float(t) for t in times]
    spacing, units = _spacing(pixel_size)
    detections, identities, clean = {}, set(), []
    for node in nodes:
        n = deepcopy(dict(node))
        population = n.get('population')
        cell = _cell(population, n.get('track'))
        frame = _integer(n.get('frame'), 'frame')
        label = _integer(n.get('label'), 'label', minimum=1)
        p = ('A', 'B').index(population)
        if frame >= count or not np.any(masks[frame, p] == label):
            raise ValueError("A tracking detection has no corresponding mask")
        key = (frame, p, label)
        identity = (frame, cell)
        if key in detections or identity in identities:
            raise ValueError("Each detection and each cell identity must occur once per frame")
        n.update(frame=frame, label=label, track=int(n['track']), cell_id=cell,
                 source_frame=frames[frame], time_s=times[frame])
        detections[key] = n
        identities.add(identity)
        clean.append(n)
    for frame, labels in enumerate(masks):
        for population, plane in enumerate(labels):
            expected = {int(v) for v in np.unique(plane) if v}
            actual = {key[2] for key in detections if key[:2] == (frame, population)}
            if expected != actual:
                raise ValueError("Every mask must have a tracking detection before contact analysis")
    return masks, clean, detections, times, frames, spacing, units


def _array_hash(array):
    if array is None:
        return None
    result = hashlib.sha256(json.dumps([array.shape, array.dtype.str]).encode())
    for frame in array:
        result.update(np.ascontiguousarray(frame).tobytes())
    return result.hexdigest()


def _series(value, shape, name):
    if value is None:
        return None
    array = np.asarray(value)
    if array.shape != shape or array.dtype.kind not in 'buif':
        raise ValueError(f"{name} must contain raw numerical values aligned as TYX")
    return array


def detect(masks, nodes, *, times=None, pixel_size=None, fluorescence=None, reporter=None,
           source_frames=None, method="distance", distance_threshold=1., candidate_radius=8.,
           fluorescence_threshold=.35, weight_scale=1.6, minimum_samples=3,
           gap_policy="split", max_gap=0, follow_up_frames=3, follow_up_s=None,
           outcomes=False, background="median", timing_normalisation="total",
           nanowell_mask=None, timing_threshold=.01, reporter_threshold=None,
           population_names=None, provenance=None):
    """Measure all tracked A/B pairs, retaining repeated and simultaneous episodes.

    Frames in the returned records index the selected movie. ``source_frame``
    preserves the acquisition index. Missing timestamps remain None. No detected
    contact, reporter measurement or track disappearance establishes a death.
    """
    from scipy.ndimage import distance_transform_edt

    masks, nodes, lookup, times, frames, spacing, units = _inputs(masks, nodes, times, source_frames, pixel_size)
    if method not in METHODS:
        raise ValueError(f"Choose a contact method from {METHODS}")
    distance_threshold = _number(distance_threshold, "distance_threshold")
    candidate_radius = _number(candidate_radius, "candidate_radius", positive=True)
    if distance_threshold > candidate_radius:
        raise ValueError("candidate_radius must be at least distance_threshold")
    fluorescence_threshold = _number(fluorescence_threshold, "fluorescence_threshold")
    if fluorescence_threshold > 1:
        raise ValueError("Pairwise fluorescence threshold must be between 0 and 1")
    weight_scale = _number(weight_scale, "weight_scale", positive=True)
    minimum_samples = _integer(minimum_samples, 'minimum_samples', minimum=1)
    max_gap = _integer(max_gap, 'max_gap')
    follow_up_frames = _integer(follow_up_frames, 'follow_up_frames', minimum=1)
    if follow_up_s is not None:
        follow_up_s = _number(follow_up_s, 'follow_up_s', positive=True)
    if gap_policy not in ('split', 'bridge_missing'):
        raise ValueError("gap_policy must be split or bridge_missing")
    if type(outcomes) is not bool:
        raise ValueError("outcomes must be true or false")
    if background != 'median':
        background = _number(background, 'background', minimum=-float('inf'))
    if timing_normalisation not in ('total', 'provided'):
        raise ValueError("Choose TIMING normalisation 'total' or 'provided'")
    timing_threshold = _number(timing_threshold, 'timing_threshold')
    if reporter_threshold is not None:
        reporter_threshold = _number(reporter_threshold, 'reporter_threshold', minimum=-float('inf'))
    names = list(population_names or ('Population A', 'Population B'))
    if len(names) != 2 or len(set(names)) != 2 or any(not isinstance(n, str) or not n.strip() for n in names):
        raise ValueError("Provide two distinct population names")
    shape = (len(masks), *masks.shape[-2:])
    fluorescence, reporter = _series(fluorescence, shape, 'fluorescence'), _series(reporter, shape, 'reporter')
    if method in ('pairwise', 'combined', 'timing') and fluorescence is None:
        raise ValueError("The chosen method needs a raw fluorescence channel; use mask distance without one")
    well = None
    if nanowell_mask is not None:
        well = np.asarray(nanowell_mask)
        if well.shape == shape[1:]:
            well = np.broadcast_to(well, shape)
        if well.shape != shape or well.dtype.kind != 'b' or not np.all(well.reshape(len(masks), -1).any(axis=1)):
            raise ValueError("nanowell_mask must be a nonempty boolean YX or TYX array")
        if np.any(np.any(masks > 0, axis=1) & ~well):
            raise ValueError("Select masks contained in one nanowell")
    if method == 'timing' and well is None:
        raise ValueError("TIMING requires an explicitly selected nanowell mask")
    settings = dict(method=method, distance_threshold=distance_threshold, candidate_radius=candidate_radius,
                    fluorescence_threshold=fluorescence_threshold, weight_scale=weight_scale,
                    minimum_samples=minimum_samples, gap_policy=gap_policy, max_gap=max_gap,
                    follow_up_frames=follow_up_frames, follow_up_s=follow_up_s, outcomes=outcomes,
                    background=background, timing_normalisation=timing_normalisation,
                    timing_threshold=timing_threshold, reporter_threshold=reporter_threshold,
                    pixel_size_yx_um=list(spacing) if units == 'um' else None, distance_units=units,
                    population_names=names, timing_reference=TIMING_REFERENCE,
                    distance_definition='Minimum foreground pixel-centre distance; zero for overlapping masks',
                    pairwise_formula='sum_A(max(I-bg,0) * 1[D<=R]/(1+D/L)) / sum_A(max(I-bg,0))',
                    timing_formula='sum_{k>=1} sum_{well and k<=D_pixels<k+1}(I_N) / k',
                    timing_normalisation_note='total uses sum of nonnegative background-corrected signal in the well; the section 2.6 denominator is unspecified')
    rows, target_rows = [], []
    cells = defaultdict(list)
    for n in nodes:
        cells[n['cell_id']].append(n)
    for frame, planes in enumerate(masks):
        a_plane, b_plane = planes
        a_labels = [int(v) for v in np.unique(a_plane) if v]
        b_labels = [int(v) for v in np.unique(b_plane) if v]
        outside = (a_plane == 0) & (b_plane == 0)
        if well is not None:
            outside &= well[frame]
        bg = _background(fluorescence[frame], outside, background) if fluorescence is not None else None
        reporter_bg = _background(reporter[frame], outside, background) if reporter is not None else None
        signal = np.maximum(fluorescence[frame].astype(float) - bg, 0.) if fluorescence is not None and bg is not None else None
        for b_label in b_labels:
            b_mask = b_plane == b_label
            b = lookup[frame, 1, b_label]
            distances = distance_transform_edt(~b_mask, sampling=spacing)
            timing = None
            if method == 'timing' and (bg is not None or timing_normalisation == 'provided'):
                timing = timing_score(b_mask, fluorescence[frame], nanowell_mask=well[frame],
                                      normalisation=timing_normalisation,
                                      background=0 if timing_normalisation == 'provided' else bg)
            raw_reporter = None
            if reporter is not None and np.isfinite(reporter[frame][b_mask]).all():
                raw_reporter = float(reporter[frame][b_mask].mean())
            target = dict(frame=frame, source_frame=frames[frame], time_s=times[frame], cell_b=b['cell_id'],
                          track_b=b['track'], label_b=b_label, reporter_mean=raw_reporter,
                          reporter_background=reporter_bg,
                          reporter_signal=None if raw_reporter is None or reporter_bg is None else raw_reporter-reporter_bg,
                          reporter_overlap_fraction=float(np.mean(a_plane[b_mask] > 0)),
                          timing_score=timing, timing_pair_specific=len(a_labels) == 1)
            target_rows.append(target)
            for a_label in a_labels:
                a_mask = a_plane == a_label
                a = lookup[frame, 0, a_label]
                distance = float(distances[a_mask].min())
                score = None
                if signal is not None and np.isfinite(signal[a_mask]).all():
                    total = float(signal[a_mask].sum())
                    if np.isfinite(total) and total > 0:
                        d = distances[a_mask]
                        score = float(np.sum(signal[a_mask] * np.where(d <= candidate_radius, 1/(1+d/weight_scale), 0.))/total)
                geometric = distance <= distance_threshold
                fluorescent = None if score is None else score >= fluorescence_threshold
                timed = None if timing is None or len(a_labels) != 1 else timing >= timing_threshold
                contact = {'distance': geometric, 'pairwise': fluorescent, 'combined': geometric or fluorescent,
                           'timing': timed}[method]
                flags = []
                if fluorescence is not None and score is None:
                    flags.append('missing_fluorescence_signal')
                if fluorescent is not None and geometric != fluorescent:
                    flags.append('distance_fluorescence_disagree')
                if method == 'timing' and len(a_labels) != 1:
                    flags.append('pooled_signal_cannot_identify_partner')
                rows.append(dict(frame=frame, source_frame=frames[frame], time_s=times[frame],
                                 cell_a=a['cell_id'], cell_b=b['cell_id'], track_a=a['track'], track_b=b['track'],
                                 label_a=a_label, label_b=b_label, distance=distance, distance_units=units,
                                 overlap_pixels=int(np.count_nonzero(a_mask & b_mask)),
                                 overlap_fraction_b=float(np.mean(a_mask[b_mask])),
                                 fluorescence_score=score, fluorescence_background=bg,
                                 timing_score=timing, timing_pair_specific=len(a_labels) == 1,
                                 distance_candidate=geometric, fluorescence_candidate=fluorescent,
                                 within_candidate_radius=distance <= candidate_radius,
                                 contact_candidate=contact, flags=flags))
    cell_rows = [dict(id=cell, population=ns[0]['population'], track=ns[0]['track'],
                      frames=sorted(n['frame'] for n in ns),
                      source_frames=sorted(n['source_frame'] for n in ns)) for cell, ns in sorted(cells.items())]
    inputs = dict(masks=_array_hash(masks), fluorescence=_array_hash(fluorescence),
                  reporter=_array_hash(reporter), nanowell=_array_hash(well))
    result = dict(schema_version=1, settings=settings, times_s=times, source_frames=frames,
                  cells=cell_rows, nodes=nodes, measurements=rows, target_measurements=target_rows,
                  episodes=[], deaths=[], death_proposals=[], reviewed_cells=[], history=[],
                  provenance=deepcopy(provenance or {}), mask_sha256=inputs['masks'], input_hashes=inputs)
    result['id'] = digest(dict(inputs=inputs, nodes=nodes, settings=settings, times=times, frames=frames))[:24]
    by_pair = defaultdict(list)
    for row in rows:
        by_pair[row['cell_a'], row['cell_b']].append(row)
    for pair, samples in sorted(by_pair.items()):
        runs = []
        for row in samples:
            if row['contact_candidate'] is not True:
                continue
            join = False
            if runs:
                last = runs[-1][-1]
                gap = frames[row['frame']] - frames[last['frame']] - 1
                between = [r for r in samples if last['frame'] < r['frame'] < row['frame']]
                join = gap == 0 or (gap_policy == 'bridge_missing' and gap <= max_gap
                                        and not any(r['contact_candidate'] is False for r in between))
            if join:
                runs[-1].append(row)
            else:
                runs.append([row])
        for run in runs:
            event = dict(id=digest([result['id'], *pair, run[0]['frame'], run[-1]['frame']])[:24],
                         cell_a=pair[0], cell_b=pair[1], track_a=run[0]['track_a'], track_b=run[0]['track_b'],
                         start_frame=run[0]['frame'], end_frame=run[-1]['frame'],
                         contact='unreviewed', outcome='unreviewed' if outcomes else None,
                         attribution='unresolved' if outcomes else None, death_id=None,
                         origin='automatic', reviewer='', notes='', needs_review=False)
            event.update(_bounds(result, event))
            event['proposal'] = deepcopy({k: event[k] for k in ('cell_a', 'cell_b', 'start_frame', 'end_frame', 'observed_frames', 'flags')})
            result['episodes'].append(event)
    if outcomes and reporter_threshold is not None:
        for cell in cell_rows:
            if cell['population'] != 'B':
                continue
            consecutive = []
            for row in [r for r in target_rows if r['cell_b'] == cell['id']]:
                signal_value = row['reporter_signal']
                if signal_value is None or signal_value < reporter_threshold:
                    consecutive = []
                    continue
                if consecutive and frames[row['frame']] != frames[consecutive[-1]['frame']] + 1:
                    consecutive = []
                consecutive.append(row)
                if len(consecutive) == minimum_samples:
                    result['death_proposals'].append(dict(id=digest([result['id'], cell['id'], 'reporter'])[:24],
                         cell_b=cell['id'], frame=consecutive[0]['frame'], status='unreviewed',
                         basis='reporter-supported', flags=['reporter_does_not_establish_death',
                             *(['population_a_overlap'] if any(r['reporter_overlap_fraction'] for r in consecutive) else [])]))
                    break
    _overlaps(result)
    return result


def _bounds(result, event):
    start, end = event['start_frame'], event['end_frame']
    frames, times, settings = result['source_frames'], result['times_s'], result['settings']
    pair = [r for r in result['measurements'] if (r['cell_a'], r['cell_b']) == (event['cell_a'], event['cell_b'])]
    within = [r for r in pair if start <= r['frame'] <= end]
    observed = [r['frame'] for r in within if r['contact_candidate'] is True]
    if event['origin'] == 'manual' or event.get('boundary_basis') == 'manual':
        observed = [r['frame'] for r in within]
    before = [r['frame'] for r in pair if r['frame'] < start and r['contact_candidate'] is False]
    after = [r['frame'] for r in pair if r['frame'] > end and r['contact_candidate'] is False]
    left, right = (max(before) if before else None), (min(after) if after else None)
    flags = sorted({flag for row in within for flag in row['flags']})
    if len(observed) < settings['minimum_samples']:
        flags.append('below_minimum_persistence')
    if left is None or frames[start] - frames[left] != 1:
        flags.append('incomplete_onset_boundary')
    if right is None or frames[right] - frames[end] != 1:
        flags.append('incomplete_offset_boundary')
    if len(observed) != frames[end] - frames[start] + 1:
        flags.append('missing_observations_within_interval')
    if times[start] is None or times[end] is None:
        flags.append('time_calibration_unavailable')
    span = None if times[start] is None or times[end] is None else times[end] - times[start]
    target = next(c for c in result['cells'] if c['id'] == event['cell_b'])
    available_end = end
    while (available_end+1 in target['frames'] and
           frames[available_end+1] == frames[available_end]+1):
        available_end += 1
    available_frames = frames[available_end]-frames[end]
    available_s = None if times[end] is None or times[available_end] is None else times[available_end]-times[end]
    enough = (available_s is not None and available_s >= settings['follow_up_s']) if settings['follow_up_s'] is not None else available_frames >= settings['follow_up_frames']
    if settings['outcomes'] and (not enough or right is None or right > available_end):
        flags.append('insufficient_follow_up')
    return dict(source_start_frame=frames[start], source_end_frame=frames[end], start_s=times[start], end_s=times[end],
                observed_frames=observed, observed_samples=len(observed), observed_span_s=span,
                observed_span_frames=frames[end]-frames[start], continuous_duration_s=None,
                available_follow_up_frames=available_frames, available_follow_up_s=available_s,
                last_separation_frame=left, first_separation_frame=right,
                last_separation_source_frame=None if left is None else frames[left],
                first_separation_source_frame=None if right is None else frames[right],
                last_separation_s=None if left is None else times[left],
                first_separation_s=None if right is None else times[right], flags=flags)


def _overlaps(result):
    events = result['episodes']
    for event in events:
        active = [e for e in events if e['id'] != event['id'] and e['contact'] != 'rejected'
                  and event['contact'] != 'rejected' and max(e['start_frame'], event['start_frame']) <= min(e['end_frame'], event['end_frame'])
                  and (e['cell_a'] == event['cell_a'] or e['cell_b'] == event['cell_b'])]
        event['simultaneous_episode_ids'] = sorted(e['id'] for e in active)
        event['simultaneous_partners'] = bool(active)


def _find(items, key, value, name):
    found = next((item for item in items if item[key] == value), None)
    if found is None:
        raise ValueError(f"Unknown {name}: {value}")
    return found


def _reviewer(reviewer, notes):
    if not isinstance(reviewer, str) or not reviewer.strip() or len(reviewer) > 200:
        raise ValueError("Provide a reviewer name")
    if not isinstance(notes, str) or len(notes) > 10000:
        raise ValueError("Notes must be text up to 10,000 characters")


def _interval(result, event):
    start = _integer(event['start_frame'], 'start_frame')
    end = _integer(event['end_frame'], 'end_frame')
    if start > end or end >= len(result['source_frames']):
        raise ValueError("Contact bounds must be ordered frames in the selected movie")
    for population, key in (('A', 'cell_a'), ('B', 'cell_b')):
        cell = _find(result['cells'], 'id', event[key], 'cell')
        if cell['population'] != population or start not in cell['frames'] or end not in cell['frames']:
            raise ValueError("Both contact endpoints need observed detections of the selected partners")
        event['track_a' if population == 'A' else 'track_b'] = cell['track']
    for other in result['episodes']:
        if (other['id'] != event['id'] and other['contact'] != 'rejected'
                and (other['cell_a'], other['cell_b']) == (event['cell_a'], event['cell_b'])
                and max(start, other['start_frame']) <= min(end, other['end_frame'])):
            raise ValueError("Episodes for the same pair cannot overlap; adjust the existing episode")


def _follow_up(result, event, end, observed):
    end = _integer(end, 'follow_up_end_frame')
    if observed is not True:
        raise ValueError("A non-lethal decision needs an explicit reviewed observation of survival")
    target = _find(result['cells'], 'id', event['cell_b'], 'cell')
    start = event['end_frame']
    if end >= len(result['source_frames']) or end <= start:
        raise ValueError("Choose an observed follow-up frame after the contact")
    if not set(range(start, end+1)) <= set(target['frames']):
        raise ValueError("Missing target detections interrupt follow-up")
    frames = result['source_frames']
    if any(frames[f+1] != frames[f]+1 for f in range(start, end)):
        raise ValueError("Unobserved acquisition frames interrupt follow-up")
    settings, times = result['settings'], result['times_s']
    if settings['follow_up_s'] is not None:
        if times[start] is None or times[end] is None or times[end]-times[start] < settings['follow_up_s']:
            raise ValueError("Insufficient timestamped follow-up for a non-lethal decision")
    elif frames[end]-frames[start] < settings['follow_up_frames']:
        raise ValueError("Insufficient follow-up frames for a non-lethal decision")
    if event['first_separation_frame'] is None or event['first_separation_frame'] > end:
        raise ValueError("The contact offset must be observed before a non-lethal decision")
    if any(d['cell_b'] == event['cell_b'] and d['status'] == 'observed' and event['start_frame'] <= d['frame'] <= end
           for d in result['deaths']):
        raise ValueError("An observed death conflicts with this non-lethal decision")
    return end


def review(result, *, action='contact', reviewer, notes='', episode_id=None, **changes):
    """Return a new review snapshot; never mutate predictions or an earlier result.

    Actions: contact, add_contact, outcome, death, attribute, cell, invalidate.
    Contact/outcome/death decisions are separate. Individual kills require an
    explicit ``attribute`` operation supported by the reviewer's evidence.
    """
    _reviewer(reviewer, notes)
    out = deepcopy(result)
    old, changed, affected = None, None, set()
    allowed = {
        'contact': {'contact', 'start_frame', 'end_frame', 'cell_a', 'cell_b'},
        'add_contact': {'cell_a', 'cell_b', 'start_frame', 'end_frame', 'contact'},
        'outcome': {'outcome', 'death_id', 'basis', 'evidence', 'follow_up_end_frame', 'follow_up_observed'},
        'death': {'cell_b', 'frame', 'status', 'basis', 'evidence', 'confidence'},
        'attribute': {'death_id', 'attribution', 'contributors', 'evidence'},
        'cell': {'cell_id', 'status'}, 'invalidate': {'cell_ids', 'reason'}}
    if action not in allowed or set(changes)-allowed[action]:
        raise ValueError("Unknown review action or fields")
    if action in ('contact', 'outcome'):
        changed = _find(out['episodes'], 'id', episode_id, 'episode')
        old = deepcopy(changed)
        affected.update((changed['cell_a'], changed['cell_b']))
    if action in ('contact', 'add_contact'):
        if action == 'add_contact':
            if not {'cell_a', 'cell_b', 'start_frame', 'end_frame'} <= changes.keys():
                raise ValueError("A manual contact needs both partners and both frame bounds")
            changed = dict(id=digest([out['id'], 'manual', len(out['history']), changes])[:24],
                           origin='manual', proposal=None, contact='confirmed',
                           outcome='unreviewed' if out['settings']['outcomes'] else None,
                           attribution='unresolved' if out['settings']['outcomes'] else None,
                           death_id=None, needs_review=False)
            out['episodes'].append(changed)
        changed.update(changes)
        if changed['contact'] not in CONTACT_STATES:
            raise ValueError("Unknown contact review state")
        _interval(out, changed)
        if set(changes).intersection(('cell_a', 'cell_b', 'start_frame', 'end_frame')):
            changed['boundary_basis'] = 'manual'
        changed.update(_bounds(out, changed))
        changed['needs_review'] = changed['contact'] == 'needs_review'
        if old and any(changed[k] != old[k] for k in ('cell_a', 'cell_b', 'start_frame', 'end_frame', 'contact')):
            changed.update(outcome='unreviewed' if out['settings']['outcomes'] else None,
                           attribution='unresolved' if out['settings']['outcomes'] else None, death_id=None)
        affected.update((changed['cell_a'], changed['cell_b']))
    elif action == 'outcome':
        if not out['settings']['outcomes']:
            raise ValueError("Enable Contacts and outcomes before recording an outcome")
        outcome = changes.get('outcome')
        if outcome not in OUTCOMES:
            raise ValueError("Unknown outcome")
        if changed['contact'] != 'confirmed' or changed['needs_review']:
            raise ValueError("Confirm the current contact before reviewing its outcome")
        evidence = changes.get('evidence', notes)
        basis = changes.get('basis', 'manual')
        if basis not in ('manual', 'reporter-supported') or not isinstance(evidence, str):
            raise ValueError("Choose a manual or reporter-supported basis and textual evidence")
        if outcome in ('lethal', 'non-lethal') and not evidence.strip():
            raise ValueError("Record the evidence for a lethal or non-lethal decision")
        if outcome == 'lethal':
            death = _find(out['deaths'], 'id', changes.get('death_id'), 'death')
            if death['status'] != 'observed' or death['cell_b'] != changed['cell_b'] or death['frame'] < changed['start_frame']:
                raise ValueError("A lethal outcome needs an observed death of this target after contact began")
            changed['death_id'] = death['id']
        else:
            changed['death_id'] = None
        if outcome == 'non-lethal':
            changed['follow_up_end_frame'] = _follow_up(out, changed, changes.get('follow_up_end_frame'), changes.get('follow_up_observed'))
        changed.update(outcome=outcome, outcome_basis=basis, outcome_evidence=evidence,
                       attribution='unresolved')
    elif action == 'death':
        if not out['settings']['outcomes']:
            raise ValueError("Enable Contacts and outcomes before recording a death observation")
        cell = _find(out['cells'], 'id', changes.get('cell_b'), 'cell')
        frame = _integer(changes.get('frame'), 'frame')
        if cell['population'] != 'B' or frame not in cell['frames']:
            raise ValueError("A death observation requires an observed population B cell at that frame")
        status, basis = changes.get('status', 'observed'), changes.get('basis', 'manual')
        evidence = changes.get('evidence', notes)
        confidence = changes.get('confidence', 'unspecified')
        if status not in ('observed', 'uncertain', 'rejected') or basis not in ('manual', 'reporter-supported'):
            raise ValueError("Choose a valid death observation state and evidence basis")
        if not isinstance(evidence, str) or not evidence.strip() or confidence not in ('high', 'moderate', 'low', 'unspecified'):
            raise ValueError("Record textual death evidence and a valid confidence")
        if basis == 'reporter-supported' and not any(r['cell_b'] == cell['id'] and r['frame'] == frame
                                                   and r['reporter_signal'] is not None for r in out['target_measurements']):
            raise ValueError("No reporter measurement supports this cell and frame")
        changed = next((d for d in out['deaths'] if d['cell_b'] == cell['id']), None)
        old = deepcopy(changed)
        if changed is None:
            changed = dict(id=digest([out['id'], cell['id'], 'death'])[:24], cell_b=cell['id'])
            out['deaths'].append(changed)
        changed.update(frame=frame, source_frame=out['source_frames'][frame], time_s=out['times_s'][frame],
                       status=status, basis=basis, evidence=evidence, confidence=confidence,
                       attribution='unresolved', contributors=[])
        affected.add(cell['id'])
        for event in out['episodes']:
            if event['cell_b'] == cell['id']:
                event['attribution'] = 'unresolved'
                if event['outcome'] in ('lethal', 'non-lethal'):
                    event['outcome'] = 'unresolved'
                    event['death_id'] = None
                affected.add(event['cell_a'])
    elif action == 'attribute':
        changed = _find(out['deaths'], 'id', changes.get('death_id'), 'death')
        old = deepcopy(changed)
        kind = changes.get('attribution', 'unresolved')
        contributors = changes.get('contributors', [])
        evidence = changes.get('evidence', notes)
        if changed['status'] != 'observed' or kind not in ('individual', 'shared', 'unresolved'):
            raise ValueError("Attribution requires an observed death and a valid attribution state")
        if not isinstance(contributors, list) or any(not isinstance(c, str) for c in contributors) or len(set(contributors)) != len(contributors):
            raise ValueError("Choose distinct contributor cell IDs")
        if (kind == 'individual' and len(contributors) != 1) or (kind == 'shared' and len(contributors) < 2) or (kind == 'unresolved' and contributors):
            raise ValueError("Individual attribution has one contributor; shared has at least two; unresolved has none")
        if kind != 'unresolved' and (not isinstance(evidence, str) or not evidence.strip()):
            raise ValueError("Record evidence resolving the death attribution")
        for cell in contributors:
            if not any(e['cell_a'] == cell and e['cell_b'] == changed['cell_b'] and e['contact'] == 'confirmed'
                       and not e['needs_review'] and e['outcome'] == 'lethal' and e['death_id'] == changed['id']
                       for e in out['episodes']):
                raise ValueError("Every contributor needs a reviewed lethal contact linked to this death")
        changed.update(attribution=kind, contributors=contributors, attribution_evidence=evidence)
        affected.update([changed['cell_b'], *contributors, *old.get('contributors', [])])
        for event in out['episodes']:
            if event['death_id'] == changed['id']:
                event['attribution'] = kind if event['cell_a'] in contributors else 'unresolved'
    elif action == 'cell':
        cell = _find(out['cells'], 'id', changes.get('cell_id'), 'cell')
        status = changes.get('status', 'reviewed')
        if status not in ('reviewed', 'needs_review'):
            raise ValueError("Cell review state must be reviewed or needs_review")
        related = [e for e in out['episodes'] if cell['id'] in (e['cell_a'], e['cell_b'])]
        if status == 'reviewed' and any(e['contact'] in ('unreviewed', 'needs_review') or e['needs_review'] for e in related):
            raise ValueError("Review every proposed contact for this cell before completing its history")
        changed = next((c for c in out['reviewed_cells'] if c['cell_id'] == cell['id']), None)
        old = deepcopy(changed)
        if changed is None:
            changed = dict(cell_id=cell['id'])
            out['reviewed_cells'].append(changed)
        changed.update(status=status, reviewed_frames=list(cell['frames']))
    elif action == 'invalidate':
        ids = changes.get('cell_ids', [c['id'] for c in out['cells']])
        if not isinstance(ids, list) or any(c not in {x['id'] for x in out['cells']} for c in ids):
            raise ValueError("Choose known cells to invalidate")
        affected.update(ids)
        for event in out['episodes']:
            if affected.intersection((event['cell_a'], event['cell_b'])):
                event.update(contact='needs_review', needs_review=True,
                             outcome='unresolved' if out['settings']['outcomes'] else None,
                             attribution='unresolved' if out['settings']['outcomes'] else None)
        for death in out['deaths']:
            if death['cell_b'] in affected or affected.intersection(death['contributors']):
                death.update(status='needs_review', attribution='unresolved', contributors=[])
        changed = dict(cell_ids=ids, reason=changes.get('reason', notes))
    if changed is not None:
        changed.update(reviewer=reviewer.strip(), notes=notes, reviewed_utc=now())
    for cell in out['reviewed_cells']:
        if cell['cell_id'] in affected:
            cell['status'] = 'needs_review'
    # Any edited evidence withdraws attribution until its current dependencies are reviewed.
    if action in ('contact', 'add_contact', 'outcome'):
        for death in out['deaths']:
            if death['cell_b'] in affected:
                death.update(attribution='unresolved', contributors=[])
                for event in out['episodes']:
                    if event['cell_b'] == death['cell_b'] and out['settings']['outcomes']:
                        event['attribution'] = 'unresolved'
    out['history'].append(dict(operation=action, reviewer=reviewer.strip(), utc=now(), notes=notes,
                               previous=old, current=deepcopy(changed)))
    _overlaps(out)
    return out


def cell_histories(result):
    """Summarise reviewed cells without converting unreviewed cells to zero-contact observations."""
    reviews = {c['cell_id']: c for c in result['reviewed_cells']}
    rows = []
    for cell in result['cells']:
        review_state = reviews.get(cell['id'], {}).get('status', 'unreviewed')
        reviewed = review_state == 'reviewed'
        episodes = [e for e in result['episodes'] if cell['id'] in (e['cell_a'], e['cell_b'])]
        confirmed = [e for e in episodes if e['contact'] == 'confirmed' and not e['needs_review']]
        unresolved = [e for e in episodes if e['contact'] not in ('confirmed', 'rejected') or e['needs_review']]
        kills = [d for d in result['deaths'] if d['status'] == 'observed' and d['attribution'] == 'individual'
                 and d['contributors'] == [cell['id']]]
        rows.append(dict(cell_id=cell['id'], population=cell['population'], track=cell['track'],
                         review_status=review_state, source_frames=cell['source_frames'],
                         observed_contacts=len(confirmed) if reviewed else None,
                         zero_contact_confirmed=reviewed and not confirmed and not unresolved,
                         unresolved_contacts=len(unresolved), contact_episode_ids=[e['id'] for e in confirmed],
                         simultaneous_episodes=[e['id'] for e in confirmed if e['simultaneous_partners']],
                         individually_attributed_kills=len(kills) if reviewed else None,
                         attributed_death_ids=[d['id'] for d in kills],
                         reviewer=reviews.get(cell['id'], {}).get('reviewer', '')))
    return rows


def _csv_value(value):
    if value is None:
        return ''
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)
    if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@', '\t', '\r', '\n')):
        return "'" + value
    return value


def _write_csv(path, rows, minimum_fields):
    fields = list(dict.fromkeys([*minimum_fields, *(key for row in rows for key in row)]))
    with path.open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fields)
        writer.writeheader()
        writer.writerows({k: _csv_value(v) for k, v in row.items()} for row in rows)
    return fields


def export_tables(result, destination, *, nodes=None, reviewed_only=True, cell_ids=None, provenance=None):
    """Write an immutable analysis folder; an existing destination is never overwritten."""
    if type(reviewed_only) is not bool:
        raise ValueError("reviewed_only must be true or false")
    selected = {c['id'] for c in result['cells']} if cell_ids is None else set(cell_ids)
    if not selected <= {c['id'] for c in result['cells']}:
        raise ValueError("Select known cell IDs")
    events = [deepcopy(e) for e in result['episodes'] if selected.intersection((e['cell_a'], e['cell_b']))
              and (not reviewed_only or e['contact'] == 'confirmed' and not e['needs_review'])]
    histories = [h for h in cell_histories(result) if h['cell_id'] in selected
                 and (not reviewed_only or h['review_status'] == 'reviewed')]
    pairs = {(e['cell_a'], e['cell_b']) for e in events}
    related = selected | {c for pair in pairs for c in pair}
    measurements = [r for r in result['measurements'] if (r['cell_a'], r['cell_b']) in pairs
                    or not reviewed_only and selected.intersection((r['cell_a'], r['cell_b']))]
    targets = [r for r in result['target_measurements'] if r['cell_b'] in related]
    deaths = [d for d in result['deaths'] if d['cell_b'] in related and (not reviewed_only or d['status'] == 'observed')]
    tracks = []
    spacing = result['settings']['pixel_size_yx_um']
    for node in result['nodes'] if nodes is None else nodes:
        cell_id = _cell(node['population'], node['track'])
        if cell_id not in related:
            continue
        local = int(node['frame'])
        record = {**deepcopy(node), 'cell_id': cell_id, 'local_frame': local,
                  'frame': result['source_frames'][local], 'time_s': result['times_s'][local],
                  'coordinate_units': 'px', 'x_um': None, 'y_um': None}
        if spacing and 'x' in node and 'y' in node:
            record.update(x_um=node['x']*spacing[1], y_um=node['y']*spacing[0])
        tracks.append(record)
    destination = Path(destination).expanduser().absolute()
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.'+destination.name+'-', dir=destination.parent))
    try:
        tables = {
            'tracks.csv': (tracks, ('cell_id', 'population', 'frame', 'local_frame', 'label', 'track', 'parent', 'time_s', 'x', 'y')),
            'contacts.csv': (events, ('id', 'cell_a', 'cell_b', 'start_frame', 'end_frame', 'source_start_frame', 'source_end_frame', 'contact', 'outcome')),
            'measurements.csv': (measurements, ('frame', 'source_frame', 'time_s', 'cell_a', 'cell_b', 'distance', 'distance_units', 'fluorescence_score')),
            'signals.csv': (targets, ('frame', 'source_frame', 'time_s', 'cell_b', 'reporter_mean', 'reporter_background', 'reporter_signal', 'timing_score')),
            'cell_history.csv': (histories, ('cell_id', 'review_status', 'observed_contacts', 'zero_contact_confirmed', 'individually_attributed_kills'))}
        if result['settings']['outcomes']:
            tables['outcomes.csv'] = ([{k: e.get(k) for k in ('id', 'cell_a', 'cell_b', 'outcome', 'outcome_basis', 'outcome_evidence',
                                       'death_id', 'attribution', 'follow_up_end_frame', 'reviewer', 'notes')} for e in events],
                                       ('id', 'cell_a', 'cell_b', 'outcome', 'death_id', 'attribution'))
            tables['deaths.csv'] = (deaths, ('id', 'cell_b', 'frame', 'source_frame', 'time_s', 'status', 'basis', 'evidence', 'attribution', 'contributors'))
        schemas = {name: _write_csv(stage/name, rows, fields) for name, (rows, fields) in tables.items()}
        atomic_json(stage/'correction_history.json', result['history'])
        lineage = {(n['cell_id'], n['population'], n.get('parent')) for n in tracks if n.get('parent') is not None}
        atomic_json(stage/'lineage.json', [dict(cell_id=c, population=p, parent=parent) for c, p, parent in sorted(lineage)])
        from . import __version__
        atomic_json(stage/'manifest.json', dict(schema_version=1, analysis_id=result['id'],
                    created_utc=now(), cytotoxicvision_version=__version__, reviewed_only=reviewed_only,
                    selected_cell_ids=sorted(selected), settings=result['settings'], source_frames=result['source_frames'],
                    timestamps_s=result['times_s'], mask_sha256=result['mask_sha256'], input_hashes=result['input_hashes'],
                    provenance={**result.get('provenance', {}), **(provenance or {})}, table_columns=schemas,
                    null_convention='Empty CSV fields are missing values; lists and objects are JSON',
                    time_semantics='Observed span is not exact continuous contact duration',
                    spatial_semantics='Apparent 2D contact; projected overlaps may be at different depths',
                    unique_observed_deaths=sum(d['status'] == 'observed' for d in deaths),
                    individually_attributed_kills=sum(d['status'] == 'observed' and d['attribution'] == 'individual' for d in deaths),
                    files={p.name: sha256(p) for p in sorted(stage.iterdir())}))
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        stage.rename(destination)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return destination
