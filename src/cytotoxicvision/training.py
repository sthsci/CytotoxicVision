"""Freeze reviewed image pairs and fine-tune Cellpose on independent groups."""
from __future__ import annotations

from collections import Counter
from contextlib import closing, contextmanager
import csv
from importlib.metadata import version
import json
import logging
from pathlib import Path
import random
import re
import shutil
import tempfile
import threading
import warnings

import numpy as np
import tifffile

from .common import atomic_json, digest, now, read_json, sha256
from .preprocessing import Pipeline
from .project import Dataset
from .review import ReviewStore


@contextmanager
def _output(destination):
    if destination.exists():
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f'.{destination.name}-', dir=destination.parent))
    try:
        yield stage
        if destination.exists():
            raise FileExistsError(destination)
        stage.rename(destination)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def _write_csv(path, rows):
    def safe(value):
        if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')):
            return "'" + value
        return value

    with path.open('w', encoding='utf-8', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(rows[0])
        writer.writerows([safe(value) for value in row.values()] for row in rows)


def _inference_recipe(meta, mask_layer, processed):
    """Recover the original channel and unfitted steps from a batch run."""
    provenance = meta['provenance']
    layers, z = provenance.get('layers'), provenance.get('z')
    if (not isinstance(layers, list) or len(layers) != len(meta['mask_names'])
            or not isinstance(layers[mask_layer], dict)):
        return None
    if z not in ('mean', 'max') and (type(z) is not int or z < 0):
        return None
    layer = layers[mask_layer]
    name = meta['mask_names'][mask_layer]
    channels = meta['channel_names']
    mapped = meta['image_channels'][mask_layer]
    source = layer.get('channel', layer.get('channel_name', 0))
    if type(source) is int and 0 <= source < len(channels):
        source = channels[source]
    if not isinstance(source, str) or source not in channels:
        return None
    if layer.get('channel_name', source) != source or layer.get('name', name) != name:
        return None
    # Multiple layers can share a raw channel but have different processed pixels.
    if channels[mapped] not in (source, f'{source} (input {mapped + 1})'):
        return None
    steps = layer.get('steps', []) if processed else []
    scope = layer.get('scope', 'frame') if processed else 'frame'
    if not isinstance(steps, list) or scope not in ('series', 'frame'):
        return None
    flags = provenance.get('processed')
    if processed and isinstance(flags, list) and flags[mask_layer] != bool(steps):
        return None
    try:
        steps = Pipeline(steps).steps
    except (ValueError, TypeError):
        return None
    if scope == 'series' and sum(s['name'] in ('normalize', 'minmax') for s in steps) != 1:
        return None
    return dict(name=name, channel_name=source, scope=scope, steps=steps, z=z)


def _snapshot(dataset, stage, records, mask_layer, processed, group_by):
    dataset.check('image', 0, mask_layer)
    meta = dataset.metadata
    channel = meta['image_channels'][mask_layer]
    provenance = meta['provenance']
    source = str(provenance.get('source_id') or meta['files']['images']['sha256'])
    source_path = provenance.get('source_path') or meta['sources']['images'].get('name')
    groups = provenance.get('groups', {})
    frames = provenance.get('source_frames', dataset.frames['image'])
    if processed is None:
        processed = provenance.get('processed', 'processed' in dataset.arrays)
        if isinstance(processed, list):
            processed = processed[mask_layer]
    if type(processed) is not bool or (processed and 'processed' not in dataset.arrays):
        raise ValueError('Select an available image source for training')
    images = dataset.arrays['processed' if processed else 'images']
    store = ReviewStore(dataset, dataset.run / 'review')
    with store.connect() as db:
        db.execute('BEGIN')
        for index in dataset.frames['image']:
            row = store.latest(db, 'image', index, mask_layer)
            if row is None:
                continue
            details = json.loads(row['details'])
            if details['status'] not in ('correct', 'corrected'):
                continue
            if any(value != 'correct' for value in details.get('objects', {}).values()):
                continue
            frame = frames[index]
            group = {'frame': f'{source}:{frame}', 'fov': source,
                     'file': source_path}.get(group_by, groups.get(group_by))
            if group is None or not str(group).strip():
                raise ValueError(f'Missing group {group_by!r} for {source}. Assign it or use group_by="fov".')
            mask = store.plane(dataset.predictions('image', index)[mask_layer], row)
            image = images[index, channel]
            if not np.isfinite(image).all():
                raise ValueError(f'Non-finite training pixels in {source}, frame {frame}')
            stem = f'pair_{len(records):06d}'
            pair = dict(source_id=source, source_path=source_path, frame=frame,
                        source_sha256=provenance.get("source_sha256"), series=provenance.get("series"),
                        project_frame=index, group=str(group).strip(),
                        groups=groups, dataset_id=dataset.identity, revision=row['id'],
                        status=details['status'], channel=channel, processed=processed,
                        mask_name=meta['mask_names'][mask_layer], empty=not bool(mask.any()))
            if credit := provenance.get('attribution'):
                pair['attribution'] = credit
            for key, array, filename in [('image', image, stem + '.tif'), ('mask', mask, stem + '_masks.tif')]:
                tifffile.imwrite(stage / filename, array, photometric='minisblack', metadata={'axes': 'YX'})
                pair[key] = filename
                pair[key + '_sha256'] = sha256(stage / filename)
            records.append(pair)
    return _inference_recipe(meta, mask_layer, processed)


def _check_splits(records, group_by):
    seen, sources, groups = set(), {}, {}
    for record in records:
        group, split = record['group'], record['split']
        source = record['source_id']
        acquisition = (record.get('source_sha256') or source, record.get('series'))
        key = (acquisition, record['frame'])
        if key in seen:
            raise ValueError('Duplicate source frame. Select one reviewed version per field.')
        seen.add(key)
        if groups.setdefault(group, split) != split:
            raise ValueError('A group cannot appear in multiple splits')
        if group_by != 'frame' and sources.setdefault(acquisition, group) != group:
            raise ValueError('The same field cannot belong to different groups')
    splits = set(groups.values())
    if not {'train', 'validation'} <= splits <= {'train', 'validation', 'test'}:
        raise ValueError('Provide train and validation groups, with an optional independent test group')
    if len(groups) > 2 and 'test' not in splits:
        raise ValueError('Reserve at least one independent test group')


def training_dataset(projects, destination, *, group_by='donor', seed=42, mask_layer=0,
                     assignments=None, processed=None):
    """Export a frozen, grouped set of reviewed image and instance-mask TIFF pairs.

    Parameters
    ----------
    projects : iterable of path-like
        Editor projects. Only the latest saved correct or corrected review
        with no unresolved object flags qualifies, including an approved empty mask.
    destination : path-like
        New directory. The manifest records each source, revision and file checksum.
    group_by : str
        Field in the provenance groups, fov for source ID or file for source path. The frame option
        allows a leakage-prone split and issues a warning. Two groups give training
        and validation only. With three or more, a separate test group is held out.
    seed : int
        Seed for shuffling sorted group names. About 20% of groups go to each
        held-out split. Group sizes can vary, so frame counts can differ.
    mask_layer : int
        Zero-based mask layer. The image channel follows the project mapping.
    assignments : dict, optional
        Complete mapping of group names to train, validation or test.
    processed : bool, optional
        Use processed pixels when true, raw when false. By default use the run's
        recorded choice, falling back to the processed array when available.
        The manifest stores a shared inference recipe only when all contributing
        projects agree on the mask, input channel, Z selection and preprocessing.

    Returns
    -------
    pathlib.Path
        Directory accepted by train_cellpose and evaluate.
    """
    if group_by == 'frame':
        warnings.warn('Adjacent frames can leak between splits. Prefer donor or fov.', UserWarning,
                      stacklevel=2)
    destination = Path(destination).expanduser().absolute()
    records, recipes = [], []
    with _output(destination) as stage:
        for project in projects:
            with closing(Dataset(project)) as dataset:
                before = len(records)
                recipe = _snapshot(dataset, stage, records, mask_layer, processed, group_by)
                if len(records) > before:
                    recipes.append(recipe)
        groups = sorted({item['group'] for item in records})
        if len(groups) < 2:
            raise ValueError('Approve frames from at least two independent groups for training and validation')
        if assignments is None:
            random.Random(seed).shuffle(groups)
            n = max(1, round(len(groups) * 0.2))
            assignments = dict.fromkeys(groups, 'train')
            assignments.update(dict.fromkeys(groups[:n], 'validation'))
            if len(groups) > 2:
                assignments.update(dict.fromkeys(groups[n:2*n], 'test'))
        elif set(assignments) != set(groups):
            raise ValueError('Assign every approved group exactly once')
        for item in records:
            item['split'] = assignments[item['group']]
        _check_splits(records, group_by)
        counts = Counter(item['split'] for item in records)
        atomic_json(stage / 'manifest.json', {
            'created_utc': now(), 'group_by': group_by, 'mask_layer': mask_layer, 'seed': seed,
            'assignments': assignments, 'counts': {s: counts[s] for s in ('train', 'validation', 'test')},
            'records': records, 'inference': recipes[0] if all(r == recipes[0] for r in recipes) else None,
        })
    return destination


def _manifest(dataset):
    manifest = read_json(dataset / 'manifest.json')
    _check_splits(manifest['records'], manifest['group_by'])
    for item in manifest['records']:
        if item['split'] != manifest['assignments'][item['group']]:
            raise ValueError('Dataset split disagrees with its group assignment')
    return manifest


def _pair(dataset, item):
    data = []
    for key in ('image', 'mask'):
        path = dataset / item[key]
        if path.parent != dataset or path.is_symlink() or sha256(path) != item[key + '_sha256']:
            raise ValueError(f'Training {key} changed or outside dataset')
        data.append(tifffile.imread(path))
    image, mask = data
    if (image.ndim != 2 or image.shape != mask.shape or mask.dtype.kind not in 'ub'
            or not np.isfinite(image).all()):
        raise ValueError('Expected finite YX pixels and matching unsigned instance labels')
    return image, mask


@contextmanager
def _training_progress(progress):
    logger = logging.getLogger('cellpose.train')
    owner = threading.get_ident()
    observed = {}

    class LossLog(logging.Handler):
        def emit(self, record):
            if record.thread != owner:
                return
            match = re.match(r'(\d+), train_loss=([^,]+), test_loss=([^,]+), LR=([^,]+),', record.getMessage())
            if match:
                index, train, val, rate = match.groups()
                item = dict(epoch=int(index) + 1, train_loss=float(train),
                            validation_loss=float(val), learning_rate=float(rate))
                if not np.isfinite(list(item.values())).all():
                    raise ValueError('Training diverged. Check input intensities and learning rate.')
                observed[int(index)] = item
                if progress:
                    progress(item)

    level, handler = logger.level, LossLog()
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        yield observed
    finally:
        logger.removeHandler(handler)
        logger.setLevel(level)


def _loss_plots(path, history):
    from matplotlib.figure import Figure
    fig = Figure(figsize=(7, 4), layout='constrained')
    ax = fig.subplots()
    for key, label, color in [('train_loss', 'Training', '#245bb7'),
                              ('validation_loss', 'Validation', '#b44523')]:
        points = [(row['epoch'], row[key]) for row in history if row[key] is not None]
        if points:
            ax.plot(*zip(*points), label=label, color=color, marker='.' if key == 'validation_loss' else '')
    ax.set(xlabel='Epoch', ylabel='Cellpose loss')
    ax.legend(frameon=False)
    for suffix in ('png', 'svg'):
        fig.savefig(path / f'loss.{suffix}', dpi=180)


def train_cellpose(dataset, *, base_model='cpsam', name='fine-tuned', epochs=100,
                   learning_rate=1e-5, batch_size=1, weight_decay=0.1, save_every=10,
                   device='auto', progress=None, destination=None, normalize=True):
    """Fine-tune fresh Cellpose weights on an approved dataset.

    Parameters
    ----------
    dataset : path-like
        Directory from training_dataset. Cellpose's test_data receives
        validation images only. The independent test split is never loaded here.
    base_model : str or path-like
        Installed Cellpose model name or trusted local weights.
    name : str
        Filename for the model. Use letters, digits, dots, underscores or hyphens.
    epochs, batch_size, save_every : int
        Training epochs, examples per batch and Cellpose checkpoint interval.
    learning_rate, weight_decay : float
        Peak learning rate and AdamW weight decay.
    device : str
        auto, cpu, cuda or mps.
    progress : callable, optional
        Receives a dictionary at each Cellpose log event with a one-based epoch,
        interval mean training loss, sampled validation loss and learning rate.
    destination : path-like, optional
        New run directory. Defaults to dataset/models/name.
    normalize : bool
        Use Cellpose intensity normalization. Match this setting at inference.

    Returns
    -------
    dict
        Weights path, parameters, per-epoch losses and the shared inference
        recipe if available. Missing validation values are null. The run also
        includes CSV, JSON, PNG and SVG exports.

    Notes
    -----
    The training and validation splits are loaded into memory. Cellpose controls
    augmentation and its learning rate schedule. A single epoch may have zero
    learning rate during warm-up. Checkpoints can require several GB of storage.
    """
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,119}', name):
        raise ValueError('Choose a simple model filename with no path components')
    if any(type(v) is not int or v < 1 for v in (epochs, batch_size, save_every)):
        raise ValueError('Epochs, batch size and checkpoint interval must be positive integers')
    if not np.isfinite([learning_rate, weight_decay]).all() or learning_rate <= 0 or weight_decay < 0:
        raise ValueError('Choose a positive learning rate and non-negative weight decay')
    if type(normalize) is not bool:
        raise ValueError('normalize must be true or false')
    dataset = Path(dataset).expanduser().resolve()
    manifest = _manifest(dataset)
    destination = (dataset / 'models' / name if destination is None
                   else Path(destination).expanduser().absolute())
    if destination.exists():
        raise FileExistsError(destination)
    splits = {'train': ([], []), 'validation': ([], [])}
    for item in manifest['records']:
        if item['split'] in splits:
            image, mask = _pair(dataset, item)
            images, masks = splits[item['split']]
            images.append(image.astype(np.float32, copy=False))
            masks.append(mask)
    train_data, train_labels = splits['train']
    test_data, test_labels = splits['validation']
    if not any(mask.any() for mask in train_labels):
        raise ValueError('Training requires at least one labelled cell in the training split')
    try:
        from cellpose import train
        from .segmentation import clear_model_cache, load_cellpose
    except ImportError as exc:
        raise ImportError('Install cytotoxicvision[cellpose] for fine-tuning') from exc
    with _output(destination) as stage:
        clear_model_cache()
        model = load_cellpose(str(base_model), device=device)
        with _training_progress(progress) as observed:
            weights, training, validation = train.train_seg(
                model.net, train_data=train_data, train_labels=train_labels, test_data=test_data,
                test_labels=test_labels, normalize=normalize, n_epochs=epochs,
                batch_size=batch_size, learning_rate=learning_rate, weight_decay=weight_decay,
                min_train_masks=0, save_path=str(stage), save_every=save_every, save_each=True,
                model_name=name)
        weights = Path(weights)
        if not weights.is_file() or not weights.stat().st_size:
            raise ValueError('Cellpose did not save model weights')
        if len(training) != epochs or len(validation) != epochs:
            raise ValueError('Cellpose returned incomplete loss histories')
        history = []
        for index, (loss, held_out) in enumerate(zip(training, validation)):
            if not np.isfinite([loss, held_out]).all():
                raise ValueError('Non-finite loss. Check training images and learning rate.')
            # Cellpose 4 leaves zero placeholders between validation passes.
            sampled = index in observed or held_out != 0
            history.append(dict(epoch=index + 1, train_loss=float(loss),
                                validation_loss=float(held_out) if sampled else None,
                                learning_rate=observed.get(index, {}).get('learning_rate')))
        report = dict(name=name, created_utc=now(), weights=str(destination / weights.relative_to(stage)),
                      weights_sha256=sha256(weights), base_model=str(base_model),
                      cellpose_version=version('cellpose'), dataset_id=digest(manifest),
                      device=str(model.net.device), epochs=epochs, batch_size=batch_size,
                      learning_rate=learning_rate, weight_decay=weight_decay, normalize=normalize,
                      save_every=save_every, history=history, inference=manifest.get('inference'))
        atomic_json(stage / 'history.json', report)
        _write_csv(stage / 'history.csv', history)
        _loss_plots(stage, history)
    return report
