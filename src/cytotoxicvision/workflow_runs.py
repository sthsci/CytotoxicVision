"""Saved movie workflows that release compute work only when inputs are ready."""
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

from . import analysis_jobs, candidate_workflow, scheduler, workflow_joint
from .analysis import AnalysisStore
from .common import Conflict, atomic_json, lock, now, read_json
from .worker import safe_path


STAGES = ('segmentation', 'tracking', 'interactions')
FINISHED = ('completed', 'failed', 'cancelled', 'stale')


def _configuration(layers, populations, route, stop_after):
    if route not in ('review_first', 'combine') or stop_after not in ('masks', 'tracks', 'interactions'):
        raise ValueError('Choose a supported pipeline and stopping stage')
    if not isinstance(populations, list) or len(populations) != 2:
        raise ValueError('Configure two biological populations')
    result = []
    for key, p in zip(('A', 'B'), populations):
        name, layer = p.get('name'), p.get('mask_layer')
        candidates = p.get('candidates', [layer])
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120:
            raise ValueError('Use a distinct name for each population')
        if type(layer) is not int or not 0 <= layer < len(layers):
            raise ValueError('Choose an existing mask layer for each population')
        if not isinstance(candidates, list) or not candidates or any(type(c) is not int or not 0 <= c < len(layers) for c in candidates) or len(set(candidates)) != len(candidates):
            raise ValueError('Choose distinct candidate layers for each population')
        if layer not in candidates:
            raise ValueError('The selected mask must belong to that population')
        if type(p.get('divisions', False)) is not bool:
            raise ValueError('Division settings must be true or false')
        signals = {k: p.get(k) for k in ('fluorescence_channel', 'reporter_channel')}
        if any(v is not None and (type(v) is not int or v < 0) for v in signals.values()):
            raise ValueError('Signal channels must be non-negative indices or None')
        result.append(dict(id=key, name=name.strip(), mask_layer=layer, candidates=candidates,
                           divisions=p.get('divisions', False), **signals))
    if result[0]['name'] == result[1]['name'] or set(result[0]['candidates']) & set(result[1]['candidates']):
        raise ValueError('Populations need distinct names and separate candidate layers')
    if set(result[0]['candidates'] + result[1]['candidates']) != set(range(len(layers))):
        raise ValueError('Assign every segmentation candidate to one population')
    return result


def describe(records, layers, populations, *, route='review_first', stop_after='interactions'):
    _configuration(layers, populations, route, stop_after)
    records = list(records)
    if not records or len({r['id'] for r in records}) != len(records):
        raise ValueError('Choose distinct movies')
    counts = dict(movies=len(records), segmentation=len(records)*len(layers),
                  tracking=0 if stop_after == 'masks' else len(records)*2,
                  interactions=len(records) if stop_after == 'interactions' else 0)
    counts['total'] = sum(counts[s] for s in STAGES)
    return counts


def _plan(experiment, name):
    if not isinstance(name, str) or len(name) != 32 or any(c not in '0123456789abcdef' for c in name):
        raise ValueError('Choose a saved workflow run')
    path = safe_path(experiment.workspace, 'workflow-runs/' + name + '/plan.json', must_exist=True)
    return path.parent, read_json(path)


def _summary(name, plan):
    return dict(name=name, state=plan['state'], counts=plan['counts'], candidate_job=plan['candidate_job'],
                route=plan['route'], mode=plan['mode'], stop_after=plan['stop_after'], profiles=plan['profiles'],
                fields=deepcopy(plan['fields']), segmentation=plan.get('segmentation'), capabilities=plan.get('capabilities'),
                created_utc=plan['created_utc'], updated_utc=plan['updated_utc'], cancelled=plan['cancelled'])


def status(experiment, name):
    """Read the saved state; use advance to reconcile workers and release ready stages."""
    return _summary(name, _plan(experiment, name)[1])


def plans(experiment):
    parent = safe_path(experiment.workspace, 'workflow-runs')
    if not parent.exists():
        return []
    return [status(experiment, p.name) for p in sorted(parent.iterdir())
            if not p.is_symlink() and (p / 'plan.json').is_file()]


def _requirements(layers, options):
    return dict(segmentation=[dict(stage='segmentation', options=dict(method=p.get('method','watershed'),params=p.get('params',{}))) for p in layers],
                tracking=[dict(stage='tracking',options=options['tracking'])],
                interactions=[dict(stage='interactions',options=options['interactions'])])


def prepare(experiment, records, layers, populations, *, reviewer, route='review_first', mode='contacts',
            frames=None, z=0, profiles=None, tracking_options=None, interaction_options=None,
            stop_after='interactions'):
    """Freeze a complete task-count plan without submitting it."""
    records, layers = list(records), deepcopy(list(layers))
    counts = describe(records, layers, populations, route=route, stop_after=stop_after)
    populations = _configuration(layers, populations, route, stop_after)
    if not isinstance(reviewer, str) or not 1 <= len(reviewer.strip()) <= 120:
        raise ValueError('Enter the operator name before starting analysis')
    if mode not in ('contacts', 'outcomes'):
        raise ValueError('Choose contact analysis or cytotoxic outcomes')
    profiles = dict(profiles or {})
    if set(profiles) - set(STAGES):
        raise ValueError('Execution profiles must name segmentation, tracking or interactions')
    profiles = {s: scheduler.validate_profile(profiles.get(s, {'kind': 'local'})) for s in STAGES}
    options = dict(tracking=dict(tracking_options or {'method': 'btrack'}), interactions=dict(interaction_options or {}))
    if route == 'combine':
        options['tracking']['method'] = 'ultrack'
    requirements = _requirements(layers, options)
    capability_checks = {s:scheduler.check_profile(profiles[s],requirements[s],workdir=experiment.workspace)
                         for s in STAGES if counts[s]}
    root = safe_path(experiment.workspace, 'workflow-runs/' + uuid4().hex)
    root.mkdir(parents=True)
    candidate = candidate_workflow.prepare(experiment, records, layers, frames=frames, z=z, profile=profiles['segmentation'])
    plan = dict(schema_version=1, created_utc=now(), updated_utc=now(), state='planned', counts=counts,
                candidate_job=candidate['name'], populations=populations, route=route, mode=mode,
                profiles=profiles, options=options, stop_after=stop_after, reviewer=reviewer.strip(), cancelled=False,
                requirements=requirements, capabilities=capability_checks,
                fields=[dict(id=r['id'], name=r['path'], project=None, state='planned', jobs={}) for r in records])
    atomic_json(root / 'plan.json', plan)
    return _summary(root.name, plan)


def _receipt_summary(value):
    return {k: value[k] for k in ('state', 'job_id', 'task_count', 'task_status', 'error', 'job_directory') if k in value}


def _save(root, plan):
    plan['updated_utc'] = now()
    atomic_json(root / 'plan.json', plan)


def _stage(root, plan, field, store, stage):
    if stage not in field['jobs']:
        job = analysis_jobs.prepare(store, stage, plan['profiles'][stage], options=plan['options'][stage])
        field['jobs'][stage] = dict(name=job['name'], state='planned')
        _save(root, plan)
    entry = field['jobs'][stage]
    folder = analysis_jobs._root(store, entry['name'])
    record = read_json(folder / 'analysis-job.json')
    adopted = next((h['id'] for h in store.history() if h['operation'] == 'adopt_job:' + entry['name']), None)
    if adopted is not None:
        # Recover a commit that completed before either receipt was updated.
        entry.update(state='completed', adopted_revision=adopted)
        if record.get('adopted_revision') != adopted:
            record['adopted_revision'] = adopted
            atomic_json(folder / 'analysis-job.json', record)
        return True
    if not safe_path(folder, record['receipt'] + '/receipt.json').exists():
        analysis_jobs.operate(store, entry['name'], 'submit')
    receipt = analysis_jobs.operate(store, entry['name'], 'status')
    entry.update(_receipt_summary(receipt))
    if receipt['state'] in ('completed', 'ready_to_collect'):
        saved = analysis_jobs.operate(store, entry['name'], 'adopt', reviewer=plan['reviewer'])
        entry.update(state='completed', adopted_revision=saved['revision'])
        return True
    field['state'] = receipt['state'] if receipt['state'] in (*FINISHED, 'unknown') else stage
    return False


def _advance_field(root, plan, field, store):
    state = store.state()
    if state['revision'] == 0:
        state = store.configure(plan['populations'], base_revision=0, reviewer=plan['reviewer'],
                                route=plan['route'], mode=plan['mode'], notes='Workflow run ' + root.name)
    if state['populations'] != plan['populations'] or state['route'] != plan['route'] or state['mode'] != plan['mode']:
        raise Conflict('Population settings changed after this workflow was prepared')
    field['revision'] = state['revision']
    if plan['stop_after'] == 'masks':
        field.update(state='completed', review_pending='masks')
        return
    if plan['route'] == 'review_first' and (set(state['approved_masks']) != {'A', 'B'} or
            any(m.get('stale') for m in state['approved_masks'].values())):
        field.update(state='awaiting_review', review_pending='masks')
        return
    tracked = workflow_joint.adopt(root, plan, field, store) if plan['route'] == 'combine' else _stage(root, plan, field, store, 'tracking')
    if not tracked:
        field.pop('review_pending', None)
        return
    state = store.state()
    field['revision'] = state['revision']
    if set(state['tracks']) != {'A', 'B'} or any(t.get('stale') for t in state['tracks'].values()):
        raise Conflict('Masks or trajectories changed after tracking; preserved outputs require review')
    if plan['stop_after'] == 'tracks':
        field.update(state='completed', review_pending='tracks')
        return
    if any(t['status'] != 'approved' for t in state['tracks'].values()):
        field.update(state='awaiting_review', review_pending='tracks')
        return
    if not _stage(root, plan, field, store, 'interactions'):
        field.pop('review_pending', None)
        return
    state = store.state()
    if state['contacts'] is None or state['contacts'].get('stale'):
        raise Conflict('Trajectory revisions changed after contact analysis; preserved outputs require review')
    field.update(state='completed', review_pending='interactions', revision=state['revision'])


def _aggregate(plan):
    states = {f['state'] for f in plan['fields']}
    if plan['cancelled']:
        return 'cancelled'
    if states == {'completed'}:
        return 'completed'
    if states - {'completed', 'awaiting_review', *FINISHED, 'unknown'}:
        return 'running'
    for value in ('unknown', 'stale', 'failed', 'cancelled', 'awaiting_review'):
        if value in states:
            return value
    return 'planned'


def advance(experiment, name):
    """Reconcile once, then schedule each movie's eligible work. Never approve reviews."""
    root, _ = _plan(experiment, name)
    with lock(safe_path(root, '.advance.lock')):
        _, plan = _plan(experiment, name)
        if plan['cancelled']:
            return _summary(name, plan)
        candidate_root, candidate = candidate_workflow._plan(experiment, plan['candidate_job'])
        first_submission = not safe_path(candidate_root, candidate['receipt'] + '/receipt.json').exists()
        if first_submission or not plan.get('capabilities'):
            try:
                plan.setdefault('requirements', _requirements(candidate['layers'], plan['options']))
                plan['capabilities'] = {s:scheduler.check_profile(plan['profiles'][s],plan['requirements'][s],workdir=experiment.workspace)
                                        for s in STAGES if plan['counts'][s]}
                _save(root, plan)
            except (OSError, ValueError, RuntimeError) as exc:
                plan['state'] = 'failed'
                for field in plan['fields']:
                    if field['state'] != 'completed':
                        field.update(state='failed', error='Worker capability check failed: ' + str(exc))
                _save(root, plan)
                return _summary(name, plan)
        try:
            if first_submission:
                candidate_workflow.operate(experiment, plan['candidate_job'], 'submit')
            receipt = candidate_workflow.operate(experiment, plan['candidate_job'], 'status')
            plan['segmentation'] = _receipt_summary(receipt)
            candidate_workflow.collect(experiment, plan['candidate_job'])
            candidate = candidate_workflow._plan(experiment, plan['candidate_job'])[1]
        except (OSError, ValueError, RuntimeError) as exc:
            # Other movies may already have verified candidates and remain eligible.
            receipt_path = safe_path(candidate_root, candidate['receipt'] + '/receipt.json')
            receipt = read_json(receipt_path) if receipt_path.exists() else {'state': 'failed'}
            plan['segmentation'] = dict(_receipt_summary(receipt), error=str(exc))
        for field, candidates in zip(plan['fields'], candidate['fields']):
            field.pop('error', None)
            field['project'] = candidates['project']
            if plan['route'] == 'combine' and plan['stop_after'] != 'masks' and not candidates.get('error'):
                try:
                    workflow_joint.advance(root, plan, field, candidates)
                except (OSError, ValueError, RuntimeError) as exc:
                    field.update(state='stale' if isinstance(exc, Conflict) else 'failed', error=str(exc))
                    continue
            if not field['project']:
                segment_state = plan['segmentation']['state']
                if candidates.get('error'):
                    field.update(state=candidates.get('state', 'failed'), error=candidates['error'])
                elif segment_state == 'completed':
                    field.update(state='failed', error=plan['segmentation'].get('error', 'Completed candidates could not be verified for this movie'))
                else:
                    field['state'] = segment_state if segment_state in (*FINISHED, 'unknown') else 'segmentation'
                continue
            try:
                project = safe_path(experiment.workspace, 'segmentations/' + field['project'] + '/project.json', must_exist=True).parent
                with AnalysisStore(project) as store:
                    _advance_field(root, plan, field, store)
            except (OSError, ValueError, RuntimeError) as exc:
                field.update(state='stale' if isinstance(exc, Conflict) else 'failed', error=str(exc))
            _save(root, plan)
        plan['state'] = _aggregate(plan)
        _save(root, plan)
        return _summary(name, plan)


def approve_and_continue(experiment, name, field, stage, *, base_revision, reviewer):
    if stage not in ('masks', 'tracks'):
        raise ValueError('Approve masks or trajectories before continuing')
    root, _ = _plan(experiment, name)
    with lock(safe_path(root, '.advance.lock')):
        _, plan = _plan(experiment, name)
        if plan['cancelled']:
            raise Conflict('Resume this cancelled workflow before approving and continuing')
        movie = next((f for f in plan['fields'] if f['id'] == field), None)
        if movie is None or not movie['project']:
            raise ValueError('Choose a movie with verified segmentation results')
        project = safe_path(experiment.workspace, 'segmentations/' + movie['project'] + '/project.json', must_exist=True).parent
        with AnalysisStore(project) as store:
            getattr(store, 'approve_' + stage)(base_revision=base_revision, reviewer=reviewer)
    return advance(experiment, name)


def operate(experiment, name, action):
    if action == 'status':
        return status(experiment, name)
    if action == 'advance':
        return advance(experiment, name)
    if action not in ('cancel', 'retry'):
        raise ValueError('Choose status, advance, cancel or retry')
    root, _ = _plan(experiment, name)
    with lock(safe_path(root, '.advance.lock')):
        _, plan = _plan(experiment, name)
        if action == 'cancel':
            plan['cancelled'] = True
            _save(root, plan)
        candidate_root, candidate = candidate_workflow._plan(experiment, plan['candidate_job'])
        targets = [(None, plan['candidate_job'])] if safe_path(candidate_root, candidate['receipt'] + '/receipt.json').exists() else []
        for field in plan['fields']:
            for entry in field['jobs'].values():
                if entry.get('adopted_revision') is not None:
                    continue
                if 'populations' in entry:
                    workflow_joint.operate(root, field, action)
                    _save(root, plan)
                else:
                    targets.append((field, entry['name']))
        for field, job in targets:
            def apply(store=None):
                operation = (lambda verb: candidate_workflow.operate(experiment, job, verb)) if store is None else (
                    lambda verb: analysis_jobs.operate(store, job, verb))
                receipt = operation('status')
                if action == 'cancel' and receipt['state'] not in (*FINISHED, 'ready_to_collect'):
                    operation('cancel')
                elif action == 'retry' and receipt['state'] in ('failed', 'cancelled'):
                    operation('retry')
                elif action == 'retry' and receipt['state'] == 'unknown':
                    raise Conflict('Reconcile the ambiguous submission before retrying this workflow')
            if field is None:
                apply()
            else:
                with AnalysisStore(safe_path(experiment.workspace, 'segmentations/' + field['project'] + '/project.json', must_exist=True).parent) as store:
                    apply(store)
        if action == 'retry':
            plan['cancelled'] = False
        plan['state'] = _aggregate(plan)
        _save(root, plan)
    return advance(experiment, name) if action == 'retry' else _summary(name, plan)
