"""Review selected boundaries without overwriting candidates or accepted identities."""
from __future__ import annotations

from collections import defaultdict
from contextlib import closing, contextmanager
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

import numpy as np

from .common import Conflict, digest, sha256
from .project import Dataset, create_project
from .review import ReviewStore, encoded


def _directory(store, descriptor):
    name = descriptor['directory']
    if not isinstance(name, str) or Path(name).name != name or not name.startswith('selected-'):
        raise ValueError('Invalid selected-mask review directory')
    root = store.root / name
    if root.is_symlink() or not root.is_dir() or (root/'project.json').is_symlink():
        raise ValueError('Selected-mask review must stay inside its analysis workspace')
    if sha256(root/'project.json') != descriptor['project_sha256']:
        raise Conflict('The selected-mask source metadata changed')
    if (root/'review').is_symlink() or (root/'review'/'corrections.sqlite3').is_symlink():
        raise ValueError('The selected-mask review journal cannot be a symbolic link')
    return root


@contextmanager
def _editor(store, descriptor):
    dataset = Dataset(_directory(store, descriptor))
    try:
        yield ReviewStore(dataset, dataset.run/'review')
    finally:
        dataset.close()


def _signature(db, count):
    heads = {(row[0], row[1]): row[2] for row in db.execute(
        'SELECT frame,channel,max(id) FROM revisions WHERE video=? GROUP BY frame,channel', ('image',))}
    return [[frame, layer, heads.get((frame, layer), 0)] for layer in range(2) for frame in range(count)]


def signature(store, descriptor):
    database = _directory(store, descriptor)/'review'/'corrections.sqlite3'
    with closing(sqlite3.connect(database.as_uri()+'?mode=ro', uri=True)) as db:
        return _signature(db, store.dataset.metadata['shape'][0])


def source_hash(state):
    return digest({key: {name: value.get(name) for name in ('nodes', 'masks', 'signature', 'population_hash')}
                   for key, value in state['tracks'].items()})


def locked_nodes(tracked):
    """Keep complete accepted trajectories and the parents of accepted divisions."""
    nodes = tracked['nodes']
    previous = {(n['frame'], n['label']) for n in tracked.get('protected_nodes', [])}
    protected = {n['track'] for n in nodes if tracked['status'] == 'approved' or
                 n.get('review_status') == 'reviewed' or (n['frame'], n['label']) in previous}
    while True:
        parents = {n['parent'] for n in nodes if n['track'] in protected and n.get('parent') is not None}
        if parents <= protected:
            break
        protected.update(parents)
    return [{key: n.get(key) for key in ('frame', 'label', 'track', 'parent')}
            for n in nodes if n['track'] in protected]


def annotate_state(store, state):
    descriptor = state.get('selected_review')
    if not descriptor:
        return
    current = signature(store, descriptor)
    descriptor['current_signature'] = current
    descriptor['source_changed'] = descriptor['source_track_hash'] != source_hash(state)
    for key, tracked in state['tracks'].items():
        dependency = tracked.get('selected_dependency')
        if dependency and dependency['directory'] == descriptor['directory']:
            relevant = [r for r in current if r[1] == ('A', 'B').index(key)]
            if dependency['signature'] != relevant:
                tracked.update(stale=True, status='needs_review')
    pending = descriptor.get('pending')
    if pending:
        pending['stale'] = pending['signature'] != current or pending['source_track_hash'] != source_hash(state)


def _state(store, base_revision):
    state = store.state()
    if state['revision'] != base_revision:
        raise Conflict('Another editor saved a newer analysis revision. Reload before continuing.')
    if set(state['tracks']) != {'A', 'B'}:
        raise ValueError('Track both populations before reviewing selected boundaries')
    with store.masks.connect() as db:
        for p in state['populations']:
            tracked = state['tracks'][p['id']]
            if (tracked['signature'] != store._signature(db, tracked['layers']) or
                    tracked.get('population_hash') != digest(p)):
                raise Conflict('Original candidate masks or population settings changed; retain this review and rerun the current inputs')
    return state


def _expected(state):
    return sorted([r for t in state['tracks'].values() for r in t['signature']], key=lambda r: (r[1], r[0]))


def create_review(store, *, base_revision, reviewer):
    state = _state(store, base_revision)
    descriptor = state.get('selected_review')
    if descriptor:
        directory = _directory(store, descriptor)
        if descriptor['source_masks'] != {k: t['masks'] for k, t in state['tracks'].items()}:
            raise Conflict('The active masks changed after this review opened. Restore the intended analysis revision before proceeding.')
        if descriptor['source_track_hash'] == source_hash(state):
            return dict(directory=str(directory), revision=state['revision'], review_id=descriptor['directory'])
        descriptor.update(source_track_hash=source_hash(state), pending=None)
        descriptor['protected_nodes'] = {k: locked_nodes(t) for k, t in state['tracks'].items()}
    else:
        directory = store.root / ('selected-' + uuid4().hex)
        masks = np.stack([store._load(state['tracks'][key]['masks']) for key in ('A', 'B')], axis=1)
        metadata = store.dataset.metadata
        create_project(directory, store.dataset.arrays['images'], masks, axes='TCYX', mask_axes='TCYX',
                       channel_names=metadata['channel_names'], mask_names=[p['name'] for p in state['populations']],
                       image_channels=[metadata['image_channels'][p['mask_layer']] for p in state['populations']],
                       timestamps_s=metadata['timestamps_s'], pixel_size_um=metadata['pixel_size_um'],
                       pixel_size_yx_um=metadata.get('pixel_size_yx_um'),
                       provenance=dict(parent_project_id=metadata['project_id'], parent_dataset=store.dataset.identity,
                                       source_frames=state['source_frames'], z=state['z'],
                                       selected_analysis_revision=state['revision']))
        descriptor = dict(directory=directory.name, project_sha256=sha256(directory/'project.json'),
                          origin_revision=state['revision'], source_track_hash=source_hash(state),
                          source_masks={k: deepcopy(t['masks']) for k, t in state['tracks'].items()},
                          protected_nodes={k: locked_nodes(t) for k, t in state['tracks'].items()}, pending=None)
        with _editor(store, descriptor):
            pass
        initial = signature(store, descriptor)
        descriptor['initial_signature'] = initial
        state['selected_review'] = descriptor
        for i, key in enumerate(('A', 'B')):
            state['tracks'][key]['selected_dependency'] = dict(directory=directory.name, signature=[r for r in initial if r[1] == i])
    saved = store._commit(state, base_revision, reviewer, 'open_selected_masks', expected=_expected(state))
    return dict(directory=str(directory), revision=saved['revision'], review_id=directory.name)


def replace_contour(store, *, population, frame, label, candidate_layer, candidate_label,
                    base_revision, reviewer, notes=''):
    state = _state(store, base_revision)
    descriptor = state.get('selected_review')
    if not descriptor:
        raise ValueError('Open selected-mask review before choosing an alternative contour')
    if population not in ('A', 'B'):
        raise ValueError('Choose population A or B')
    i = ('A', 'B').index(population)
    if candidate_layer not in state['populations'][i]['candidates']:
        raise ValueError('Choose a candidate from the same biological population')
    if any(type(v) is not int or v < 0 for v in (frame, label, candidate_layer, candidate_label)) or label == 0 or candidate_label == 0:
        raise ValueError('Choose positive detection labels and valid integer frame/layer indices')
    store.dataset.check('image', frame, candidate_layer)
    candidates, expected = store._snapshot([candidate_layer], approved=False)
    alternative = candidates[0][frame] == candidate_label
    if not alternative.any():
        raise ValueError('The alternative candidate label is absent from this frame')
    with _editor(store, descriptor) as editor:
        current = editor.frame('image', frame, native=True)['channels'][i]
        with editor.connect() as db:
            row = editor.latest(db, 'image', frame, i)
            original = editor.dataset.predictions('image', frame)[i].copy()
            labels = editor.plane(original, row).copy()
        if not np.any(labels == label):
            raise ValueError('The selected detection was deleted; restore it explicitly in the mask editor if intended')
        if np.any(alternative & (labels != 0) & (labels != label)):
            raise Conflict('The alternative contour overlaps another selected object')
        replacement = labels.copy()
        replacement[replacement == label] = 0
        replacement[alternative] = label
        if np.any((labels != original) & (replacement != labels)):
            raise Conflict('The alternative would overwrite corrected pixels or a deleted region. Use the mask editor to review that change explicitly.')
        editor.save(dict(video='image', frame=frame, channel=i, reviewer=reviewer, status='corrected', notes=notes,
                         request_id=str(uuid4()), original_hash=current['original_hash'], base_revision=current['revision'],
                         labels=encoded(replacement), objects={}, actions=[dict(action='replace_contour',
                         description='Alternative candidate boundary', candidate_layer=candidate_layer, candidate_label=candidate_label)]))
    descriptor['pending'] = None
    store._invalidate(state)
    return store._commit(state, base_revision, reviewer, 'selected_alternative_contour', notes, expected=_expected(state))


def _edges(nodes):
    groups = defaultdict(list)
    for node in nodes:
        groups[node['track']].append(node)
    edges = set()
    for group in groups.values():
        group.sort(key=lambda n: n['frame'])
        edges.update(((a['frame'], a['label']), (b['frame'], b['label'])) for a, b in zip(group, group[1:]))
        parent = group[0].get('parent')
        if parent in groups:
            last = max(groups[parent], key=lambda n: n['frame'])
            edges.add(((last['frame'], last['label']), (group[0]['frame'], group[0]['label'])))
    return edges


def preserve_identities(proposed, old_nodes, protected):
    """Retain accepted paths; solver suggestions for new objects stay separate for review."""
    from .tracking import validate_nodes

    if not protected:
        return deepcopy(proposed), dict(protected_detections=0, removed_protected_detections=0, overridden_links=0)
    anchors = {(n['frame'], n['label']): n for n in protected}
    current = {(n['frame'], n['label']) for n in proposed}
    anchors = {key: value for key, value in anchors.items() if key in current}
    result = deepcopy(proposed)
    highest = max([n['track'] for n in old_nodes] + [0])
    groups = sorted({n['track'] for n in proposed if (n['frame'], n['label']) not in anchors})
    new_ids = {group: highest+i+1 for i, group in enumerate(groups)}
    solver_has_anchors = {n['track'] for n in proposed if (n['frame'], n['label']) in anchors}
    for node in result:
        anchor = anchors.get((node['frame'], node['label']))
        if anchor:
            node.update(track=anchor['track'], parent=anchor.get('parent'), review_status='reviewed')
        else:
            parent = node.get('parent')
            node.update(track=new_ids[node['track']], parent=new_ids.get(parent) if parent not in solver_has_anchors else None,
                        review_status='unreviewed')
    try:
        validate_nodes(result)
    except ValueError as exc:
        raise Conflict('Edited masks conflict with an accepted division or identity. Review that lineage before adopting the rerun.') from exc
    old_edges = _edges([n for n in old_nodes if (n['frame'], n['label']) in anchors])
    if not old_edges <= _edges(result):
        raise Conflict('The rerun could not preserve an accepted association')
    return result, dict(protected_detections=len(anchors), removed_protected_detections=len(protected)-len(anchors),
                        overridden_links=len(_edges(proposed)^_edges(result)),
                        policy='Accepted trajectories retain their identities. New detections remain separate until their links are reviewed.')


def prepare_tracking(store, *, base_revision, reviewer, method='btrack', options=None, progress=lambda event: None):
    from .tracking import track, quality

    state = _state(store, base_revision)
    descriptor = state.get('selected_review')
    if not descriptor:
        raise ValueError('Open selected-mask review first')
    if descriptor['source_track_hash'] != source_hash(state):
        raise Conflict('The trajectories changed since selected-mask review opened. Reopen the selected masks before rerunning.')
    with _editor(store, descriptor) as editor:
        stacks = [[], []]
        with editor.connect() as db:
            db.execute('BEGIN')
            initial = _signature(db, store.dataset.metadata['shape'][0])
            for frame in range(store.dataset.metadata['shape'][0]):
                for layer in range(2):
                    row = editor.latest(db, 'image', frame, layer)
                    if row:
                        details = json.loads(row['details'])
                        if details['status'] not in ('correct', 'corrected') or any(v != 'correct' for v in details.get('objects', {}).values()):
                            raise ValueError('Review every edited selected-mask plane before rerunning tracking')
                    stacks[layer].append(editor.plane(editor.dataset.predictions('image', frame)[layer], row))
        tracks, changes = {}, {}
        for i, population in enumerate(state['populations']):
            key = population['id']
            progress(dict(stage='Retracking corrected '+population['name'], completed=i, total=2))
            corrected = np.stack(stacks[i])
            old = state['tracks'][key]
            result = track([corrected], method, divisions=population['divisions'], preserve_masks=True, **(options or {}))
            selected = result.pop('masks')
            if not np.array_equal(selected, corrected):
                raise Conflict('The tracker altered corrected pixels. The result was rejected.')
            proposed = deepcopy(result['nodes'])
            protected = { (n['frame'], n['label']): n for n in descriptor['protected_nodes'][key] }
            protected.update({(n['frame'], n['label']): n for n in locked_nodes(old)})
            result['nodes'], preservation = preserve_identities(proposed, old['nodes'], list(protected.values()))
            for node in result['nodes']:
                node.update(population=key, source_frame=state['source_frames'][node['frame']],
                            time_s=store.dataset.metadata['timestamps_s'][node['frame']])
            result.update(proposal_nodes=proposed, review_constraints=preservation,
                          quality=quality(result['nodes'], max_distance=(options or {}).get('max_distance', 30)))
            present = {(n['frame'], n['label']) for n in result['nodes']}
            tracks[key] = dict(result, masks=store._array(corrected), signature=old['signature'], layers=old['layers'],
                               population_hash=old['population_hash'], status='unreviewed', stale=False,
                               protected_nodes=[n for identity, n in protected.items() if identity in present],
                               selected_dependency=dict(directory=descriptor['directory'], signature=[r for r in initial if r[1] == i]))
            changes[key] = dict(changed_pixels=int(np.count_nonzero(corrected != store._load(old['masks']))),
                                old_detections=len(old['nodes']), new_detections=len(result['nodes']),
                                changed_links=len(_edges(old['nodes'])^_edges(result['nodes'])), **preservation)
        with editor.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if initial != _signature(db, store.dataset.metadata['shape'][0]):
                raise Conflict('Selected masks changed during retracking. The earlier result was not adopted.')
            descriptor['pending'] = dict(signature=initial, source_track_hash=source_hash(state), tracks=tracks,
                                         comparison=changes, stale=False, scope='Full selected field, both populations')
            store._invalidate(state)
            return store._commit(state, base_revision, reviewer, 'preview_selected_tracking', expected=_expected(state))


def adopt_tracking(store, *, base_revision, reviewer, notes=''):
    state = _state(store, base_revision)
    descriptor = state.get('selected_review')
    pending = descriptor.get('pending') if descriptor else None
    if not pending:
        raise ValueError('Preview the corrected-mask tracking result before adopting it')
    if pending['source_track_hash'] != source_hash(state):
        raise Conflict('Trajectories changed after the comparison. Prepare a new comparison.')
    with _editor(store, descriptor) as editor, editor.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        if pending['signature'] != _signature(db, store.dataset.metadata['shape'][0]):
            raise Conflict('Selected masks changed after the comparison. Prepare a new comparison.')
        for tracked in pending['tracks'].values():
            store._load(tracked['masks'])
        state['tracks'] = pending['tracks']
        descriptor.update(pending=None, source_masks={k: deepcopy(t['masks']) for k, t in state['tracks'].items()},
                          source_track_hash=source_hash(state), protected_nodes={k: locked_nodes(t) for k, t in state['tracks'].items()})
        store._invalidate(state)
        return store._commit(state, base_revision, reviewer, 'adopt_selected_tracking', notes, expected=_expected(state))


def current_planes(store, state, frame):
    with _editor(store, state['selected_review']) as editor, editor.connect() as db:
        db.execute('BEGIN')
        return [editor.plane(editor.dataset.predictions('image', frame)[layer],
                             editor.latest(db, 'image', frame, layer)).copy() for layer in range(2)]


def intensity_trace(store, state, population, track, channel):
    layer = ('A', 'B').index(population)
    tracked = state['tracks'][population]
    rows = []
    with _editor(store, state['selected_review']) as editor, editor.connect() as db:
        db.execute('BEGIN')
        for node in tracked['nodes']:
            if node['track'] != track:
                continue
            frame = node['frame']
            revision = editor.latest(db, 'image', frame, layer)
            labels = editor.plane(editor.dataset.predictions('image', frame)[layer], revision)
            values = store.dataset.arrays['images'][frame, channel][labels == node['label']]
            mean = float(values.mean()) if values.size and np.isfinite(values).all() else None
            rows.append(dict(frame=frame, source_frame=state['source_frames'][frame],
                             time_s=store.dataset.metadata['timestamps_s'][frame], mean_intensity=mean,
                             mask_review_revision=revision['id'] if revision else 0,
                             masked_pixels=int(values.size), needs_review=tracked.get('stale', False),
                             mask_source='selected_review'))
    return rows


@contextmanager
def locked_review(store, state):
    descriptor = state.get('selected_review')
    if not descriptor:
        yield None
        return
    with _editor(store, descriptor) as editor, editor.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        current = _signature(db, store.dataset.metadata['shape'][0])
        for key, tracked in state['tracks'].items():
            dependency = tracked.get('selected_dependency')
            expected = [r for r in current if r[1] == ('A', 'B').index(key)]
            if not dependency or dependency['directory'] != descriptor['directory'] or dependency['signature'] != expected:
                raise Conflict('Selected masks changed. Preview and adopt corrected tracking before continuing.')
        yield editor, db
