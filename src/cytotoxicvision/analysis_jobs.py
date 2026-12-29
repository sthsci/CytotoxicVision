"""Prepare, inspect and adopt stage jobs without overwriting analysis revisions."""
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import numpy as np

from . import scheduler
from .common import Conflict, atomic_json, digest, read_json
from .worker import completion, safe_path, task_spec, task_directories


def _root(store, name):
    if not isinstance(name, str) or len(name) != 32 or any(c not in '0123456789abcdef' for c in name):
        raise ValueError('Choose a saved job from this project')
    return safe_path(store.root, 'jobs/' + name + '/analysis-job.json', must_exist=True).parent


def jobs(store):
    parent = safe_path(store.root, 'jobs')
    result = []
    if parent.exists():
        for path in sorted(parent.iterdir()):
            if not path.is_symlink() and (path / 'analysis-job.json').is_file():
                record = read_json(safe_path(path, 'analysis-job.json', must_exist=True))
                receipt = safe_path(path, record.get('receipt', 'submission') + '/receipt.json')
                result.append(dict(name=path.name, stage=record['stage'], input_revision=record['input_revision'],
                                   state=read_json(receipt)['state'] if receipt.exists() else 'planned',
                                   adopted_revision=record.get('adopted_revision')))
    return result


def prepare(store, stage, profile, *, options=None):
    if stage not in ('tracking', 'interactions'):
        raise ValueError('Choose tracking or interactions for this saved mask project')
    profile = scheduler.validate_profile(profile)
    state, options = store.state(), dict(options or {})
    root = safe_path(store.root, 'jobs/' + uuid4().hex)
    root.mkdir(parents=True)
    tasks, dependencies = [], []
    try:
        if stage == 'tracking':
            if state.get('selected_review') or any(t.get('status') == 'approved' or any(n.get('review_status') == 'reviewed' for n in t.get('nodes', [])) for t in state['tracks'].values()):
                raise Conflict('Reviewed trajectories require the selected-mask comparison workflow before a new result can be adopted')
            for p in state['populations']:
                if state['route'] == 'review_first':
                    frozen = state['approved_masks'].get(p['id'])
                    if not frozen or frozen.get('stale'):
                        raise ValueError('Approve current masks before preparing tracking')
                    arrays, signature, layers = [store._load(frozen)], frozen['signature'], frozen['layers']
                    candidate_metadata = None
                else:
                    layers = p['candidates']
                    arrays, signature = store._snapshot(layers, approved=False)
                    candidate_metadata = [dict(source_id=store.dataset.identity, population=p['id'], frames=state['source_frames'],
                        pixel_size=state['metadata'].get('pixel_size_yx_um') or state['metadata']['pixel_size_um'], z=state['z'],
                        field=state['metadata']['name']) for a in arrays]
                paths = {}
                for index, array in enumerate(arrays):
                    source = root / f'{p["id"]}-candidate-{index}.npy'
                    np.save(source, array, allow_pickle=False)
                    paths[f'candidate_{index:04}'] = source
                task = root / ('task-' + p['id'])
                settings = dict(options, divisions=p['divisions'], candidate_metadata=candidate_metadata,
                                preserve_masks=state['route'] == 'review_first')
                if state['route'] == 'combine':
                    settings['method'] = 'ultrack'
                spec = scheduler.prepare_task(task, stage, paths, options=settings,
                    metadata=dict(input_revision=state['revision'], population=p, signature=signature, layers=layers), review_required=True)
                tasks.append(str(task))
                dependencies.extend(signature)
        else:
            if set(state['tracks']) != {'A', 'B'} or any(t['status'] != 'approved' or t.get('stale') for t in state['tracks'].values()):
                raise ValueError('Approve both current track sets before preparing contact analysis')
            masks = np.stack([store._load(state['tracks'][p]['masks']) for p in ('A', 'B')], axis=1)
            np.save(root / 'masks.npy', masks, allow_pickle=False)
            atomic_json(root / 'nodes.json', [n for t in state['tracks'].values() for n in t['nodes']])
            paths = dict(masks=root / 'masks.npy', nodes=root / 'nodes.json')
            for name, p, key in [('fluorescence', 0, 'fluorescence_channel'), ('reporter', 1, 'reporter_channel')]:
                channel = state['populations'][p][key]
                if channel is not None:
                    source = root / (name + '.npy')
                    np.save(source, store.dataset.arrays['images'][:, channel], allow_pickle=False)
                    paths[name] = source
            reserved = {'times', 'pixel_size', 'source_frames', 'outcomes', 'population_names', 'provenance', 'fluorescence', 'reporter'}
            if reserved.intersection(options):
                raise ValueError('Source coordinates, signals and population settings come from the saved workspace')
            full_well = options.pop('nanowell_full_frame', False)
            if type(full_well) is not bool:
                raise ValueError('Confirm explicitly whether the selected field is one complete nanowell')
            if full_well and 'nanowell_mask' in options:
                raise ValueError('Choose a complete-field well or a supplied well mask, not both')
            if full_well:
                # The explicit cropped-well choice is represented as JSON for remote workers.
                options['nanowell_mask'] = np.ones(masks.shape[-2:], dtype=bool).tolist()
            times = state['metadata']['timestamps_s']
            options.update(times=times, source_frames=state['source_frames'],
                pixel_size=state['metadata'].get('pixel_size_yx_um') or state['metadata']['pixel_size_um'],
                outcomes=state['mode'] == 'outcomes', population_names=[p['name'] for p in state['populations']],
                provenance=dict(project_id=store.dataset.metadata['project_id'], dataset_identity=store.dataset.identity,
                    input_analysis_revision=state['revision'], source=store.dataset.metadata['provenance'],
                    populations=state['populations'], nanowell_full_frame_confirmed=full_well,
                    tracks={key: {field: value.get(field) for field in ('method', 'version', 'settings', 'signature', 'masks', 'status')}
                            for key, value in state['tracks'].items()}))
            task = root / 'task-contacts'
            dependencies = [r for t in state['tracks'].values() for r in t['signature']]
            scheduler.prepare_task(task, stage, paths, options=options, metadata=dict(input_revision=state['revision']), review_required=True)
            tasks.append(str(task))
        record = dict(stage=stage, profile=profile, input_revision=state['revision'], tasks=tasks,
                      signature=sorted(dependencies, key=lambda r: (r[1], r[0])), receipt='submission')
        atomic_json(root / 'analysis-job.json', record)
        return dict(name=root.name, **scheduler.preview(tasks, profile, job_directory=root / 'submission'))
    except BaseException:
        # Keep failed preparation evidence without presenting it as a submitted job.
        atomic_json(root / 'preparation-failed.json', dict(stage=stage, input_revision=state['revision']))
        raise


def _adoption_state(store, record):
    state = store.state()
    if record["stage"] not in ("tracking", "interactions"):
        raise ValueError("Unknown analysis job stage")
    if state['revision'] != record['input_revision']:
        raise Conflict('This job used an older analysis revision. Its outputs are preserved for comparison.')
    if record['stage'] == 'interactions' and any(t.get('stale') or t['status'] != 'approved' for t in state['tracks'].values()):
        raise Conflict('Reviewed masks or trajectories changed after submission; output was not adopted')
    if record['stage'] == 'tracking' and (state.get('selected_review') or any(t.get('status') == 'approved' or t.get('protected_nodes') for t in state['tracks'].values())):
        raise Conflict('Reviewed trajectories require the selected-mask comparison workflow')
    with store.masks.connect() as db:
        if record['signature'] != store._signature(db, {r[1] for r in record['signature']}):
            raise Conflict('Source masks changed after job preparation; outputs were not adopted')
    return state


def adopt_results(store, record, results, *, reviewer, operation):
    """Adopt completion-verified (task, spec, completion, result) tuples atomically."""
    state = _adoption_state(store, record)
    if record['stage'] == 'tracking':
        if len(results) != 2 or {spec['metadata']['population']['id'] for _, spec, _, _ in results} != {'A', 'B'}:
            raise ValueError('Adopt one verified tracking result for each population together')
        from .tracking import validate_nodes
        for task, spec, done, result in results:
            meta = spec['metadata']
            population = meta['population']
            expected_population = next(p for p in state['populations'] if p['id'] == population['id'])
            expected_layers = [population['mask_layer']] if state['route'] == 'review_first' else population['candidates']
            if population != expected_population or meta['layers'] != expected_layers:
                raise Conflict('Tracking result population or candidate selection changed')
            if meta['signature'] != [r for r in record['signature'] if r[1] in expected_layers]:
                raise Conflict('Tracking result mask revision differs from the adoption snapshot')
            result = deepcopy(result)
            masks = np.load(safe_path(task, done['files']['masks']['path'], must_exist=True), allow_pickle=False)
            validate_nodes(result['nodes'], masks)
            if masks.shape != (state['metadata']['shape'][0], *state['metadata']['shape'][-2:]):
                raise ValueError('Tracking masks must match the saved project dimensions')
            if result.get('method') != spec.get('options', {}).get('method', 'btrack'):
                raise ValueError('Tracking result changed the requested method')
            if state['route'] == 'review_first' and not np.array_equal(masks, store._load(state['approved_masks'][population['id']])):
                raise Conflict('Worker changed approved geometry; output was not adopted')
            for node in result['nodes']:
                node.update(population=population['id'], source_frame=state['source_frames'][node['frame']],
                            time_s=state['metadata']['timestamps_s'][node['frame']])
            state['tracks'][population['id']] = dict(result, masks=store._array(masks), signature=meta['signature'],
                layers=meta['layers'], status='unreviewed', stale=False, population_hash=digest(population))
        store._invalidate(state)
    else:
        if len(results) != 1:
            raise ValueError('Adopt exactly one verified interaction result')
        state['contacts'] = dict(results[0][3], stale=False)
    from .selected_masks import locked_review
    with locked_review(store, state):
        saved = store._commit(state, record['input_revision'], reviewer, operation, expected=record['signature'])
    return saved


def operate(store, job, action, *, reviewer=None):
    root = _root(store, job)
    record = read_json(safe_path(root, 'analysis-job.json', must_exist=True))
    record['tasks'] = task_directories(root, record['tasks'])
    receipt = safe_path(root, record['receipt'])
    if action == 'preview':
        return scheduler.preview(record['tasks'], record['profile'], job_directory=receipt)
    if action == 'submit':
        return scheduler.submit(receipt, record['tasks'], record['profile'])
    if action in ('status', 'cancel'):
        return getattr(scheduler, action)(receipt)
    if action == 'retry':
        result = scheduler.retry(receipt)
        record['receipt'] = Path(result['job_directory']).relative_to(root).as_posix()
        atomic_json(root / 'analysis-job.json', record)
        return result
    if action not in ('collect', 'adopt'):
        raise ValueError('Choose preview, submit, status, cancel, retry, collect or adopt')
    state = _adoption_state(store, record)
    revisions = {task_spec(t)['id']: state['revision'] for t in record['tasks']}
    scheduler.collect(receipt, current_revisions=revisions)
    results = []
    for task in record['tasks']:
        done = completion(task)
        if not done:
            raise ValueError('Some candidates are incomplete; retry only the failed tasks before adoption')
        spec = task_spec(task)
        result = read_json(safe_path(task, done['files']['result']['path'], must_exist=True))
        results.append((Path(task), spec, done, result))
    if action == 'collect':
        return dict(state='ready_for_review', stage=record['stage'], input_revision=record['input_revision'],
                    results=[dict(population=s['metadata'].get('population'), detections=len(r.get('nodes', [])),
                                  episodes=len(r.get('episodes', [])), quality=r.get('quality', []), solver=r.get('solver'))
                             for _, s, _, r in results])
    saved = adopt_results(store, record, results, reviewer=reviewer, operation='adopt_job:' + job)
    record['adopted_revision'] = saved['revision']
    atomic_json(root / 'analysis-job.json', record)
    return saved
