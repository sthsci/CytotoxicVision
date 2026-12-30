"""Release each population's joint solve as its verified candidates become ready."""
from pathlib import Path
from uuid import uuid4

from . import analysis_jobs, scheduler
from .common import Conflict, atomic_json, now, read_json
from .worker import completion, safe_path, task_spec


def _save(root, plan):
    plan['updated_utc'] = now()
    atomic_json(root / 'plan.json', plan)


def _folder(root, entry):
    name = entry['name']
    if len(name) != 32 or any(c not in '0123456789abcdef' for c in name):
        raise ValueError('Invalid joint tracking receipt')
    return safe_path(root, 'joint/' + name)


def advance(root, plan, field, candidates):
    if 'tracking' not in field['jobs']:
        entry = dict(name=uuid4().hex, state='planned', populations={})
        _folder(root, entry).mkdir(parents=True)
        field['jobs']['tracking'] = entry
        _save(root, plan)
    entry = field['jobs']['tracking']
    if entry.get('adopted_revision') is not None:
        return
    folder = _folder(root, entry)
    for population in plan['populations']:
        key = population['id']
        selected = [candidates['tasks'][i] for i in population['candidates']]
        done = [completion(task) for task in selected]
        if not all(done):
            continue
        if key not in entry['populations']:
            task = safe_path(folder, key + '/task')
            signature = [[frame, layer, 0] for layer in sorted(population['candidates'])
                         for frame in range(len(candidates['frames']))]
            spacing = candidates['record'].get('metadata', {}).get('spacing_um') or {}
            yx = [spacing.get(axis) for axis in ('Y','X')]
            calibration = yx if all(yx) else candidates['record'].get('pixel_size_um')
            metadata = [dict(source_id=candidates['record']['id'], population=key, frames=candidates['frames'],
                             pixel_size=calibration, z=candidates['z'], field=candidates['record']['path']) for _ in selected]
            if not task.exists():
                inputs = {f'candidate_{i:04}':safe_path(source, result['files']['masks']['path'],must_exist=True)
                          for i,(source,result) in enumerate(zip(selected,done))}
                scheduler.prepare_task(task,'tracking',inputs,
                    options=dict(plan['options']['tracking'], method='ultrack', candidate_metadata=metadata,
                                 divisions=population['divisions'], preserve_masks=False),
                    metadata=dict(input_revision=1, population=population, signature=signature,
                                  layers=population['candidates'], source_sha256=candidates['source_sha256']), review_required=True)
            spec = task_spec(task)
            if spec['metadata']['population'] != population or spec['metadata']['signature'] != signature:
                raise Conflict('A saved joint task does not match this workflow')
            entry['populations'][key] = dict(task=str(task), receipt=key + '/submission', state='planned')
            _save(root, plan)
        item = entry['populations'][key]
        receipt = safe_path(folder, item['receipt'])
        try:
            if not safe_path(receipt, 'receipt.json').exists():
                scheduler.submit(receipt,[item['task']],plan['profiles']['tracking'])
            result = scheduler.collect(receipt, partial=True)
            item.update({k:result[k] for k in ('state','job_id','task_status','error') if k in result})
        except (OSError,ValueError,RuntimeError) as exc:
            saved = safe_path(receipt,'receipt.json')
            item.update(state=read_json(saved)['state'] if saved.exists() else 'failed', error=str(exc))
        _save(root, plan)
    states = [item['state'] for item in entry['populations'].values()]
    entry['state'] = ('ready_to_collect' if len(states)==2 and all(s=='completed' for s in states)
                      else 'tracking' if len(states)<2 or any(s not in ('completed','failed','cancelled','stale','unknown') for s in states)
                      else next((s for s in ('unknown','stale','failed','cancelled') if s in states),'tracking'))


def adopt(root, plan, field, store):
    entry = field['jobs']['tracking']
    adopted = next((h['id'] for h in store.history() if h['operation']=='adopt_job:'+entry['name']),None)
    if adopted is not None:
        entry.update(state='completed',adopted_revision=adopted)
        return True
    if entry['state'] != 'ready_to_collect':
        field['state'] = entry['state']
        return False
    results=[]
    for key in ('A','B'):
        task=Path(entry['populations'][key]['task'])
        done=completion(task)
        if not done:
            raise Conflict('A verified joint tracking output is no longer available')
        spec=task_spec(task)
        result=read_json(safe_path(task,done['files']['result']['path'],must_exist=True))
        results.append((task,spec,done,result))
    record=dict(stage='tracking',input_revision=1,
                signature=sorted([row for _,spec,_,_ in results for row in spec['metadata']['signature']],key=lambda r:(r[1],r[0])))
    saved=analysis_jobs.adopt_results(store,record,results,reviewer=plan['reviewer'],operation='adopt_job:'+entry['name'])
    entry.update(state='completed',adopted_revision=saved['revision'])
    return True


def operate(root, field, action):
    entry=field['jobs']['tracking']
    folder=_folder(root,entry)
    for item in entry['populations'].values():
        receipt=safe_path(folder,item['receipt'])
        if not safe_path(receipt,'receipt.json').exists():
            continue
        result=scheduler.status(receipt)
        if action=='cancel' and result['state'] not in (*scheduler.TERMINAL,'ready_to_collect'):
            scheduler.cancel(receipt)
        elif action=='retry' and result['state'] in ('failed','cancelled'):
            result=scheduler.retry(receipt)
            item['receipt']=Path(result['job_directory']).relative_to(folder).as_posix()
        elif action=='retry' and result['state']=='unknown':
            raise Conflict('Reconcile the ambiguous population solve before retrying')
