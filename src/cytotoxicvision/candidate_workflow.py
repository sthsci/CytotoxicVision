"""Durable per-field segmentation candidates using the common worker contract."""
from copy import deepcopy
from contextlib import closing
from pathlib import Path
import time
import tempfile
from uuid import uuid4

import numpy as np

from . import scheduler
from .common import Conflict, atomic_json, lock, read_json, sha256
from .preprocessing import Pipeline
from .project import Dataset, create_project
from .segmentation import quality
from .worker import completion, safe_path, task_directories
from .workflow import _mask_source, _resolve, _versions


def _plan(experiment, name):
    if not isinstance(name, str) or len(name) != 32 or any(c not in '0123456789abcdef' for c in name):
        raise ValueError('Choose a saved segmentation job')
    root = safe_path(experiment.workspace, 'candidate-jobs/' + name)
    plan = read_json(safe_path(root, 'plan.json', must_exist=True))
    plan['tasks'] = task_directories(root, plan['tasks'])
    for field in plan['fields']:
        field['tasks'] = task_directories(root, field['tasks'])
        if not set(field['tasks']) <= set(plan['tasks']):
            raise ValueError('Field candidates must belong to this segmentation job')
        safe_path(root, field['folder'] + '/' + field['raw'], must_exist=True)
    safe_path(root, plan['receipt'])
    return root, plan


def plans(experiment):
    parent = safe_path(experiment.workspace, 'candidate-jobs')
    result = []
    if parent.exists():
        for root in sorted(parent.iterdir()):
            if not root.is_symlink() and (root / 'plan.json').is_file():
                _, plan = _plan(experiment, root.name)
                receipt = safe_path(root, plan['receipt'] + '/receipt.json')
                result.append(dict(name=root.name, task_count=len(plan['tasks']), fields=len(plan['fields']),
                                   state=read_json(receipt)['state'] if receipt.exists() else 'planned',
                                   projects=[f['project'] for f in plan['fields'] if f.get('project')]))
    return result


def prepare(experiment, records, layers, *, frames=None, z=0, profile=None, progress=lambda event: None):
    records, layers = list(records), deepcopy(list(layers))
    if not records or not layers or len({r['id'] for r in records}) != len(records):
        raise ValueError('Choose distinct fields and at least one segmentation candidate')
    names = [p.get('name', f'Candidate {i+1}') for i, p in enumerate(layers)]
    if len(set(names)) != len(names) or any(not isinstance(n, str) or not n.strip() for n in names):
        raise ValueError('Use distinct non-empty candidate names')
    for candidate, name in zip(layers, names):
        candidate['name'] = name
    profile = scheduler.validate_profile(profile or {'kind': 'local'})
    root = safe_path(experiment.workspace, 'candidate-jobs/' + uuid4().hex)
    root.mkdir(parents=True)
    result = dict(schema_version=1, fields=[], tasks=[], layers=layers, profile=profile, receipt='submission', versions=_versions())
    try:
        for index, record in enumerate(records):
            if record.get('error'):
                raise ValueError(record['error'])
            count, channels, depth, height, width = record['shape']
            indices = list(range(count)) if frames is None else list(frames)
            if not indices or indices != sorted(set(indices)) or any(type(i) is not int or not 0 <= i < count for i in indices):
                raise ValueError('Choose distinct increasing acquisition frame indices')
            if z not in ('max', 'mean') and (type(z) is not int or not 0 <= z < depth):
                raise ValueError('Choose a valid optical plane or projection')
            if height*width > 4096**2:
                raise ValueError('Select planes below the browser editor size limit')
            folder = root / f'field-{index:04}'
            folder.mkdir()
            raw = None
            try:
                for j, frame in enumerate(indices):
                    progress(dict(stage=f'Preparing field {index+1}/{len(records)}', completed=j, total=len(indices)))
                    image = experiment.read(record['id'], frame=frame, z=z)
                    if raw is None:
                        raw = np.lib.format.open_memmap(folder/'raw.npy', mode='w+', dtype=image.dtype, shape=(len(indices), channels, height, width))
                    raw[j] = image
                raw.flush()
                field = dict(record=record, frames=indices, z=z, raw='raw.npy', raw_sha256=sha256(folder/'raw.npy'),
                             source_sha256=experiment.checksum(record['id']), folder=folder.name, tasks=[], project=None)
                for i, candidate in enumerate(layers):
                    channel = _resolve(record, candidate)
                    images = folder/f'channel-{channel}.npy'
                    if not images.exists():
                        np.save(images, raw[:, channel], allow_pickle=False)
                    inputs = {'images': images}
                    method, params = candidate.get('method', 'watershed'), candidate.get('params', {})
                    if method == 'import':
                        source = _mask_source(experiment, record, params, z)
                        spacing = source.get('metadata', {}).get('spacing_um') or {}
                        expected = record.get('metadata', {}).get('spacing_um') or {}
                        if any(spacing.get(a) and expected.get(a) and spacing[a] != expected[a] for a in ('X','Y')):
                            raise ValueError('Imported candidate calibration differs from the selected movie')
                        imported = []
                        for frame in indices:
                            plane = 0 if source['shape'][2] == 1 else z
                            imported.append(experiment.read(source['id'], frame=frame, z=plane)[params.get('channel',0)])
                        labels = folder/f'import-{i}.npy'
                        np.save(labels, np.stack(imported), allow_pickle=False)
                        inputs['masks'] = labels
                        params = {}
                    task = folder/f'candidate-{i:04}'
                    spec = scheduler.prepare_task(task, 'segmentation', inputs,
                        options=dict(method=method, params=params, steps=candidate.get('steps', []), scope=candidate.get('scope', 'frame')),
                        metadata=dict(source_id=record['id'], source_sha256=field['source_sha256'], field=record['path'],
                            frames=indices, z=z, spacing_um=record.get('metadata', {}).get('spacing_um'), candidate=candidate), review_required=True)
                    field['tasks'].append(str(task))
                    result['tasks'].append(str(task))
                result['fields'].append(field)
            finally:
                if raw is not None:
                    raw._mmap.close()
        atomic_json(root/'plan.json', result)
        return dict(name=root.name, **scheduler.preview(result['tasks'], profile, job_directory=root/'submission'))
    except BaseException:
        atomic_json(root/'preparation-failed.json', dict(task_count=len(result['tasks']), fields=len(result['fields'])))
        raise


def collect(experiment, name):
    root, _ = _plan(experiment, name)
    with lock(safe_path(root, ".collect.lock")):
        return _collect(experiment, name)


def _collect(experiment, name):
    root, plan = _plan(experiment, name)
    receipt = safe_path(root, plan['receipt'])
    if (receipt/'receipt.json').exists():
        try:
            scheduler.collect(receipt, partial=True)
            plan.pop('collection_error', None)
        except (OSError, ValueError, RuntimeError) as exc:
            plan['collection_error'] = str(exc)
    output = safe_path(experiment.workspace, 'segmentations')
    output.mkdir(exist_ok=True)
    for index, field in enumerate(plan['fields']):
        if field['project']:
            continue
        try:
            completions = [completion(t) for t in field['tasks']]
            if not all(completions):
                continue
            _collect_field(experiment, root, plan, name, index, field, completions, output)
            field.pop('error', None)
            field['state'] = 'completed'
        except (OSError, ValueError, RuntimeError) as exc:
            field.update(error=str(exc), state='stale' if isinstance(exc, Conflict) else 'failed')
        atomic_json(root/'plan.json', plan)
    return dict(name=name, projects=[f['project'] for f in plan['fields'] if f['project']],
                incomplete_fields=[f['record']['id'] for f in plan['fields'] if not f['project']],
                errors=[dict(field=f['record']['id'], state=f['state'], error=f['error']) for f in plan['fields'] if f.get('error')])


def _collect_field(experiment, root, plan, name, index, field, completions, output):
    record, folder = field['record'], safe_path(root, field['folder'])
    if sha256(folder/field['raw']) != field['raw_sha256'] or experiment.checksum(record['id']) != field['source_sha256']:
        raise Conflict('Source pixels changed after candidate preparation; completed outputs were preserved')
    project=safe_path(output, f'field-{index+1}-{name[:12]}')
    if project.exists():
        # Recover a completed project if the process stopped before updating its plan.
        with closing(Dataset(project)) as recovered:
            source = recovered.metadata['provenance']
            if (source.get('candidate_job') != name or source.get('source_sha256') != field['source_sha256']
                    or source.get('source_id') != record['id'] or source.get('source_frames') != field['frames']
                    or source.get('z') != field['z'] or source.get('layers') != plan['layers']):
                raise Conflict('The candidate destination belongs to another source')
            atomic_json(project/'quality.json', [dict(frame=field['frames'][t], layer=plan['layers'][i]['name'],
                **quality(recovered.arrays['masks'][t,i])) for t in range(len(field['frames'])) for i in range(len(plan['layers']))])
        field['project']=project.name
        return
    mapped = []
    with tempfile.TemporaryDirectory(prefix='.collect-', dir=folder) as temporary:
        scratch = Path(temporary)
        try:
            raw = np.load(folder/field['raw'], mmap_mode='r', allow_pickle=False)
            mapped.append(raw)
            arrays, fitted, candidate_outputs = [], [], []
            for task, result in zip(field['tasks'], completions):
                array = np.load(safe_path(task, result['files']['masks']['path'], must_exist=True), mmap_mode='r', allow_pickle=False)
                mapped.append(array); arrays.append(array)
                candidate_outputs.append(read_json(safe_path(task, result['files']['result']['path'], must_exist=True)))
                source = candidate_outputs[-1]['source']
                if any(source.get(k) != v for k, v in {'source_id': record['id'], 'source_sha256': field['source_sha256'], 'frames': field['frames'], 'z': field['z'], 'candidate': plan['layers'][len(candidate_outputs)-1]}.items()):
                    raise Conflict('Candidate output does not belong to this field and recipe')
                fitted.append(candidate_outputs[-1]['fitted_steps'])
            mapping = [_resolve(record, p) for p in plan['layers']]
            inputs = list(range(raw.shape[1]))
            channels, display_mapping, used = list(record['channels']), [], set()
            for i, c in enumerate(mapping):
                if c in used:
                    display_mapping.append(len(inputs)); inputs.append(c)
                    channels.append(f'{record["channels"][c]} (candidate {i+1})')
                else:
                    display_mapping.append(c); used.add(c)
            shape = (len(raw), len(inputs), *raw.shape[-2:])
            display_raw = np.lib.format.open_memmap(scratch/'display.npy', mode='w+', dtype=raw.dtype, shape=shape)
            processed = np.lib.format.open_memmap(scratch/'processed.npy', mode='w+', dtype=np.float32, shape=shape)
            masks = np.lib.format.open_memmap(scratch/'masks.npy', mode='w+', dtype=np.uint32,
                                            shape=(len(raw), len(arrays), *raw.shape[-2:]))
            mapped.extend([display_raw, processed, masks])
            for t in range(len(raw)):
                display_raw[t] = raw[t, inputs]
                processed[t] = display_raw[t]
                for i, array in enumerate(arrays):
                    masks[t,i] = array[t]
            for i, (c, spec, task, done) in enumerate(zip(mapping, plan['layers'], field['tasks'], completions)):
                source = None
                if 'processed' in done['files']:
                    source = np.load(safe_path(task, done['files']['processed']['path'], must_exist=True), mmap_mode='r', allow_pickle=False)
                    mapped.append(source)
                pipeline = Pipeline(fitted[i])
                for t in range(len(raw)):
                    processed[t, display_mapping[i]] = source[t] if source is not None else pipeline.apply(raw[t,c])
            source_times=record.get('timestamps_s')
            times=[source_times[t] for t in field['frames']] if source_times else None
            spacing=record.get('metadata', {}).get('spacing_um') or {}
            yx=[spacing.get(a) for a in ('Y','X')]
            provenance=dict(source_id=record['id'], source_path=record['path'], series=record.get('series'), groups=record['groups'],
                source_frames=field['frames'], z=field['z'], spacing_um=spacing, source_sha256=field['source_sha256'],
                model=', '.join(s.get('method','watershed') for s in plan['layers']), layers=plan['layers'], fitted_steps=fitted,
                versions=plan['versions'], candidates=candidate_outputs, candidate_job=name)
            if record.get('metadata', {}).get('attribution'):
                provenance['attribution']=record['metadata']['attribution']
            create_project(project, display_raw, masks, axes='TCYX', mask_axes='TCYX', processed=processed,
                channel_names=channels, mask_names=[p.get('name',f'Candidate {i+1}') for i,p in enumerate(plan['layers'])],
                image_channels=display_mapping, timestamps_s=times if times else None,
                pixel_size_um=record.get('pixel_size_um'), pixel_size_yx_um=yx if all(yx) else None, provenance=provenance)
            atomic_json(project/'quality.json',[dict(frame=field['frames'][t],layer=plan['layers'][i]['name'],**quality(masks[t,i]))
                                               for t in range(len(masks)) for i in range(masks.shape[1])])
        finally:
            for array in reversed(mapped):
                array._mmap.close()
    field['project']=project.name

def operate(experiment, name, action):
    root, plan = _plan(experiment,name)
    receipt=safe_path(root,plan['receipt'])
    if action=='preview':
        return scheduler.preview(plan['tasks'],plan['profile'],job_directory=receipt)
    if action=='submit':
        return scheduler.submit(receipt,plan['tasks'],plan['profile'])
    if action in ('status','cancel'):
        return getattr(scheduler,action)(receipt)
    if action=='retry':
        result=scheduler.retry(receipt)
        plan['receipt']=Path(result['job_directory']).relative_to(root).as_posix()
        atomic_json(root/'plan.json',plan)
        return result
    if action=='collect':
        return collect(experiment,name)
    raise ValueError('Unknown candidate job operation')


def run(experiment, records, layers, *, frames=None, z=0, profile=None, progress=lambda event: None):
    plan=prepare(experiment,records,layers,frames=frames,z=z,profile=profile,progress=progress)
    return run_prepared(experiment,plan['name'],progress=progress)


def run_prepared(experiment, name, *, progress=lambda event: None):
    root, record = _plan(experiment, name)
    plan = dict(name=name, task_count=len(record['tasks']))
    if not (root / record['receipt'] / 'receipt.json').exists():
        operate(experiment,name,'submit')
    try:
        while True:
            receipt=operate(experiment,plan['name'],'status')
            count=sum(r.get('state')=='completed' for r in receipt.get('task_status',[]))
            progress(dict(stage='Segmentation candidates',completed=count,total=plan['task_count'],job=plan['name']))
            if receipt['state'] in ('completed','ready_to_collect','failed','cancelled'):
                result=collect(experiment,plan['name'])
                if result['incomplete_fields']:
                    raise RuntimeError(f"Segmentation job {plan['name']} has incomplete candidates. Inspect its logs and retry the failed tasks.")
                return [experiment.workspace/'segmentations'/p for p in result['projects']]
            time.sleep(.25)
    except InterruptedError:
        operate(experiment,plan['name'],'cancel')
        raise
