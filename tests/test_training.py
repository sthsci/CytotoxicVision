import logging
from pathlib import Path
import sys
from types import SimpleNamespace
import uuid

import numpy as np
import pytest
import tifffile

from cytotoxicvision.common import atomic_json, read_json
from cytotoxicvision.project import create_project, Dataset
from cytotoxicvision.review import encoded, ReviewStore
from cytotoxicvision.training import training_dataset, train_cellpose


def _reviewed(path, donor, source, *, empty=False):
    masks = np.zeros((4, 32, 32), dtype=np.uint32)
    masks[:, 5:18, 6:19] = 70001
    if empty:
        masks[1] = 0
    images = np.stack([np.zeros_like(masks), (masks > 0).astype(np.uint16) * 100], axis=1)
    project = create_project(path, images, masks, axes='TCYX', mask_axes='TYX',
                             processed=images.astype(np.float32) / 100, image_channels=[1],
                             provenance=dict(source_id=source, groups={'donor': donor},
                                             source_frames=[10, 20, 30, 40], processed=[True]))
    store = ReviewStore(Dataset(project), path / 'review')
    try:
        for frame, status in enumerate(['correct', 'corrected', 'needs_correction']):
            current = store.frame('image', frame, native=True)['channels'][0]
            store.save(dict(video='image', frame=frame, channel=0, reviewer='Reviewer',
                            status=status, request_id=str(uuid.uuid4()), original_hash=current['original_hash'],
                            base_revision=0, labels=encoded(masks[frame]), objects={}, actions=[]))
    finally:
        store.dataset.close()
    return project


@pytest.fixture
def projects(tmp_path):
    return [_reviewed(tmp_path / name, name, 'fov-' + name, empty=True) for name in 'abc']


def test_reviewed_snapshots_and_group_assignments(tmp_path, projects):
    projects.append(_reviewed(tmp_path / 'another', 'a', 'fov-2'))
    dataset = training_dataset(projects, tmp_path / 'pairs')
    manifest = read_json(dataset / 'manifest.json')
    assert manifest['inference'] is None
    assert sum(manifest['counts'].values()) == 8
    assert all(manifest['counts'].values())
    assert {item['frame'] for item in manifest['records']} == {10, 20}
    assert sum(item['empty'] for item in manifest['records']) == 3
    assert all(manifest['assignments'][r['group']] == r['split'] for r in manifest['records'])
    assert tifffile.imread(dataset / manifest['records'][0]['image']).max() == 1
    assert tifffile.imread(dataset / manifest['records'][0]['mask']).max() == 70001
    again = training_dataset(reversed(projects), tmp_path / 'raw', processed=False)
    repeat = read_json(again / 'manifest.json')
    assert repeat['assignments'] == manifest['assignments']
    assert tifffile.imread(again / repeat['records'][0]['image']).max() == 100
    with pytest.raises(FileExistsError):
        training_dataset(projects, dataset)


def test_shared_recipe_uses_original_channel_and_unfitted_series_steps(tmp_path):
    from cytotoxicvision.experiment import open_experiment
    from cytotoxicvision.workflow import run_batch

    raw = tmp_path / 'raw'
    for i in range(3):
        folder = raw / f'donor-{i}'
        folder.mkdir(parents=True)
        image = np.arange(2 * 2 * 2 * 16 * 16, dtype=np.uint16).reshape(2, 2, 2, 16, 16) + i
        tifffile.imwrite(folder / 'movie.ome.tif', image, photometric='minisblack',
                         metadata={'axes': 'TCZYX', 'Channel': {'Name': ['Green', 'Red']}})
    exp = open_experiment(raw)
    steps = [{'name': 'normalize', 'params': {'low': 2, 'high': 99}}]
    runs = []
    for i, row in enumerate(exp.records):
        layers = [
            {'method': 'manual', 'name': 'Other', 'channel': 1},
            {'method': 'manual', 'name': 'Cells', 'channel': 'Red' if i == 1 else 1,
             'steps': steps, 'scope': 'series'},
        ]
        run, = run_batch(exp, [row], layers, z='max' if i < 2 else 'mean')
        runs.append(run)
        store = ReviewStore(Dataset(run), run / 'review')
        try:
            channel = store.frame('image', 0, native=True)['channels'][1]
            mask = np.zeros((16, 16), dtype=np.uint32)
            mask[2:6, 3:8] = 1
            store.save(dict(video='image', frame=0, channel=1, reviewer='Reviewer',
                            status='corrected', request_id=str(uuid.uuid4()), original_hash=channel['original_hash'],
                            base_revision=0, labels=encoded(mask), objects={}, actions=[{'action': 'paint'}]))
        finally:
            store.dataset.close()
    same = training_dataset(runs[:2], tmp_path / 'same', mask_layer=1)
    recipe = dict(name='Cells', channel_name='Red', scope='series', steps=steps, z='max')
    assert read_json(same / 'manifest.json')['inference'] == recipe
    original = training_dataset(runs[:2], tmp_path / 'original', mask_layer=1, processed=False)
    assert read_json(original / 'manifest.json')['inference'] == dict(recipe, scope='frame', steps=[])
    mixed = training_dataset(runs, tmp_path / 'mixed', mask_layer=1)
    assert read_json(mixed / 'manifest.json')['inference'] is None


def test_leakage_guards(tmp_path, projects):
    dest = tmp_path / 'pairs'
    with pytest.raises(ValueError, match='at least two'):
        training_dataset(projects[:1], dest)
    with pytest.raises(ValueError, match='Duplicate'):
        training_dataset([*projects, projects[0]], dest)
    with pytest.raises(ValueError, match='every approved group'):
        training_dataset(projects, dest, assignments={'a': 'train'})
    with pytest.raises(ValueError, match='independent test'):
        training_dataset(projects, dest, assignments=dict(a='train', b='validation', c='train'))
    with pytest.raises(ValueError, match='Missing group'):
        training_dataset(projects, dest, group_by='condition')
    with pytest.warns(UserWarning, match='leak'):
        training_dataset(projects[:1], dest, group_by='frame')
    assert read_json(dest / 'manifest.json')['counts']['test'] == 0


def test_manifest_tampering_and_validation(tmp_path, projects):
    dataset = training_dataset(projects, tmp_path / 'pairs')
    manifest = read_json(dataset / 'manifest.json')
    with pytest.raises(ValueError, match='filename'):
        train_cellpose(dataset, name='../bad')
    with pytest.raises(ValueError, match='learning'):
        train_cellpose(dataset, learning_rate=np.nan)
    train = next(item for item in manifest['records'] if item['split'] == 'train')
    (dataset / train['image']).write_bytes(b'altered')
    with pytest.raises(ValueError, match='changed'):
        train_cellpose(dataset)
    train['split'] = 'test'
    atomic_json(dataset / 'manifest.json', manifest)
    with pytest.raises(ValueError, match='multiple splits'):
        train_cellpose(dataset)


@pytest.mark.parametrize('legacy', [True, False])
def test_train_cellpose_adapter(tmp_path, projects, monkeypatch, legacy):
    dataset = training_dataset(projects, tmp_path / 'pairs', assignments=dict(a='train', b='validation', c='test'))
    manifest = read_json(dataset / 'manifest.json')
    if legacy:
        del manifest['inference']
    else:
        manifest['inference'] = dict(name='Cells', channel_name='Red', scope='frame', steps=[], z=0)
    atomic_json(dataset / 'manifest.json', manifest)
    for item in manifest['records']:
        if item['split'] == 'test':
            (dataset / item['image']).unlink()
    history = []
    model = SimpleNamespace(net=SimpleNamespace(device='cpu'))

    def fit(net, **kwargs):
        assert net is model.net
        assert len(kwargs['train_data']) == len(kwargs['test_data']) == 2
        assert not kwargs['train_labels'][1].any() and kwargs['min_train_masks'] == 0
        weights = Path(kwargs['save_path']) / 'models' / kwargs['model_name']
        weights.parent.mkdir()
        weights.write_bytes(b'synthetic')
        logging.getLogger('cellpose.train').info('0, train_loss=1.2, test_loss=0, LR=0, time 0s')
        return weights, [1.2, 0.5], [0, 0]

    monkeypatch.setitem(sys.modules, 'cellpose', SimpleNamespace(train=SimpleNamespace(train_seg=fit)))
    monkeypatch.setitem(sys.modules, 'cytotoxicvision.segmentation',
                        SimpleNamespace(load_cellpose=lambda *a, **k: model, clear_model_cache=lambda: None))
    monkeypatch.setattr('cytotoxicvision.training.version', lambda _: '4')
    monkeypatch.setattr('cytotoxicvision.training._loss_plots', lambda *_: None)
    report = train_cellpose(dataset, name='example', epochs=2, progress=history.append)
    assert report['inference'] == manifest.get('inference')
    assert history == [dict(epoch=1, train_loss=1.2, validation_loss=0., learning_rate=0.)]
    assert [r['validation_loss'] for r in report['history']] == [0, None]
    assert Path(report['weights']).read_bytes() == b'synthetic'
    assert (dataset / 'models' / 'example' / 'history.csv').is_file()
    assert read_json(dataset / 'models' / 'example' / 'history.json') == report
    with pytest.raises(FileExistsError):
        train_cellpose(dataset, name='example')


def test_paired_metrics_and_sparse_labels():
    from cytotoxicvision.evaluation import instance_metrics

    labels = np.array([[0, 9, 9, 0], [0, 0, 0, 2**32 - 1]], np.uint32)
    other = np.array([[0, 4, 0, 0], [5, 0, 0, 0]], np.uint32)
    result = instance_metrics(labels, other)
    assert result == dict(tp=1, fp=1, fn=1, ap=1/3, precision=0.5, recall=0.5, f1=0.5)
    assert instance_metrics(labels, other, 0.75)['tp'] == 0
    assert instance_metrics(labels, labels, 1)['ap'] == 1
    empty = np.zeros((2, 4), np.uint32)
    assert instance_metrics(empty, empty)['ap'] is None
    assert instance_metrics(empty, other)['fp'] == 2
    assert instance_metrics(labels, empty)['fn'] == 2
    with pytest.raises(ValueError):
        instance_metrics(labels, other, 0)
    with pytest.raises(ValueError):
        instance_metrics(labels, other[:, :1])
    with pytest.raises(ValueError):
        instance_metrics(labels, other.astype(float))


def test_equal_overlap_does_not_double_count():
    from cytotoxicvision.evaluation import instance_metrics

    merged = np.array([[1, 1], [2, 3]])
    split = np.array([[2, 3], [1, 1]])
    assert instance_metrics(merged, split)['tp'] == 2
    assert instance_metrics(split, merged)['tp'] == 2
    assert instance_metrics(split, merged, 0.51)['tp'] == 0


def test_paired_evaluation_and_studio(tmp_path, projects, monkeypatch):
    from cytotoxicvision import segmentation
    from cytotoxicvision.evaluation import evaluate
    from cytotoxicvision.studio import _Studio

    dataset = training_dataset(projects, tmp_path / 'training' / 'pairs')
    report_path = dataset / 'evaluation' / 'first'
    calls = []

    def segment(image, method, model, **kwargs):
        calls.append((model, image.copy()))
        return np.zeros_like(image, dtype=np.uint32) if model == 'cpsam' else (image > 0).astype(np.uint32)

    monkeypatch.setattr(segmentation, 'segment', segment)
    progress = []
    result = evaluate(dataset, dict(original='cpsam', tuned='local'), report_path, progress=progress.append)
    assert len(calls) == 4
    assert np.array_equal(calls[0][1], calls[2][1]) and np.array_equal(calls[1][1], calls[3][1])
    assert progress[-1] == dict(completed=4, total=4, model='tuned')
    assert read_json(report_path / 'comparison.json') == result
    assert [s['ap'] for s in result['summary']] == [0, 0, 1, 1]
    assert [s['tp'] for s in result['groups']] == [0, 0, 1, 1]
    assert len(result['factors']) == 8 and len(result['scores']) == 8
    for table in ('summary', 'groups', 'scores', 'factors'):
        assert (report_path / (table + '.csv')).is_file()
    studio = _Studio(SimpleNamespace(workspace=tmp_path))
    panel = studio.request('compare', dict(dataset='pairs', report='first', index=0))
    assert set(panel['predictions']) == {'original', 'tuned'}
    assert panel['raw']['width'] == 32 and panel['reference'] != panel['predictions']['original']
    key = result['frames'][0]['errors']
    assert set(np.unique(tifffile.imread(report_path / key))) == {0, 2}


def test_evaluation_requires_independent_data(tmp_path, projects):
    from cytotoxicvision.evaluation import evaluate

    dataset = training_dataset(projects[:2], tmp_path / 'twogroups')
    with pytest.raises(ValueError, match='test set'):
        evaluate(dataset, {'original': 'cpsam'}, tmp_path / 'eval')
    assert not (tmp_path / 'eval').exists()


def test_reencoded_path_does_not_hide_a_duplicate_source():
    from cytotoxicvision.training import _check_splits

    rows = [dict(source_id=s, source_sha256='same', frame=0, series=0, group=s, split=split)
            for s, split in [('A', 'train'), ('B', 'validation')]]
    with pytest.raises(ValueError, match='Duplicate'):
        _check_splits(rows, 'donor')
    rows[1]['series'] = 1
    _check_splits(rows, 'donor')
