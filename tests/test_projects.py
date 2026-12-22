import base64
import hashlib
import json
import sys
import types
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import numpy as np
import pytest
import tifffile

from cytotoxicvision import create_project, create_demo, launch, open_napari, export_masks, export_training
from cytotoxicvision.common import Conflict, sha256
from cytotoxicvision.project import Dataset
from cytotoxicvision.review import ReviewStore, encoded


def store_at(path):
    return ReviewStore(Dataset(path), path / 'review')


def save_body(store, labels, channel=0, frame=0, reviewer='Test reviewer'):
    current = store.frame('image', frame, native=True)['channels'][channel]
    return dict(video='image', frame=frame, channel=channel, reviewer=reviewer,
                status='corrected', notes='Synthetic test', request_id=str(uuid.uuid4()),
                original_hash=current['original_hash'], base_revision=current['revision'],
                labels=encoded(labels), objects={}, actions=[dict(action='paint', description='Test edit')])


@pytest.mark.parametrize('channels', [1, 2, 5])
def test_arbitrary_channels_and_empty_masks(tmp_path, channels):
    images = np.arange(2 * channels * 6 * 7, dtype=np.uint16).reshape(2, channels, 6, 7)
    before = images.copy()
    path = create_project(tmp_path / 'project', images, axes='TCYX', mask_names=[f'Mask {c}' for c in range(channels)])
    store = store_at(path)
    data = store.frame('image', 1, native=True)
    assert len(data['channels']) == channels
    assert data['display_count'] == channels
    assert np.count_nonzero(store.dataset.predictions('image', 0)) == 0
    assert np.array_equal(np.frombuffer(base64.b64decode(data['raw']), dtype='<f8').reshape(channels, 6, 7), images[1])
    assert np.array_equal(images, before)
    assert not store.dataset.arrays['images'].flags.writeable


def test_explicit_axes_and_channel_mapping(tmp_path):
    images = np.arange(3 * 4 * 2 * 5, dtype=np.float32).reshape(3, 4, 2, 5)
    masks = np.zeros((2, 3, 4), dtype=np.uint32)
    masks[1, 1, 1] = 70000
    path = create_project(tmp_path / 'project', images, masks, axes='YXTC', mask_axes='TYX', image_channels=[4], mask_names=['Cells'])
    data = Dataset(path)
    assert np.array_equal(data.arrays['images'], images.transpose(2, 3, 0, 1))
    assert data.display_layers[0]['image_channel'] == 4
    assert len(data.display_layers) == 5
    assert data.predictions('image', 1)[0, 1, 1] == 70000
    assert data.catalog()['videos'][0]['elapsed_s'] == [None, None]


@pytest.mark.parametrize('kwargs,error', [
    ({'images': np.zeros((2, 3, 4))}, 'Specify'),
    ({'images': np.zeros((2, 3, 4)), 'axes': 'ZYX'}, 'Z stacks'),
    ({'images': np.zeros((3, 4)), 'masks': np.ones((3, 4), dtype=float)}, 'integer'),
    ({'images': np.zeros((3, 4)), 'masks': np.full((3, 4), -1, dtype=int)}, '32-bit'),
    ({'images': np.zeros((3, 4)), 'masks': np.zeros((4, 3), dtype=int)}, 'dimensions'),
    ({'images': np.zeros((3, 4)), 'timestamps_s': [float('nan')]}, 'timestamp'),
    ({'images': np.zeros((3, 4)), 'image_channels': [2]}, 'valid image'),
    ({'images': np.zeros((3, 4)), 'mask_names': []}, 'At least'),
])
def test_invalid_imports_do_not_leave_partial_projects(tmp_path, kwargs, error):
    with pytest.raises(ValueError, match=error):
        create_project(tmp_path / 'invalid', **kwargs)
    assert list(tmp_path.iterdir()) == []


def test_tiff_source_unchanged_and_existing_project_refused(tmp_path):
    images = np.arange(2 * 3 * 4, dtype=np.int16).reshape(2, 3, 4) - 10
    source = tmp_path / 'source.tif'
    tifffile.imwrite(source, images, photometric='minisblack', metadata={'axes': 'TYX'}, compression='zlib')
    before = sha256(source)
    path = create_project(tmp_path / 'project', source)
    assert np.array_equal(Dataset(path).arrays['images'][:, 0], images)
    assert sha256(source) == before
    assert not list(path.glob('*.import'))
    with pytest.raises(FileExistsError):
        create_project(path, images, axes='TYX')
    assert sha256(source) == before


def test_caller_owned_memmap_stays_usable(tmp_path):
    source = np.lib.format.open_memmap(tmp_path / 'input.npy', mode='w+', dtype=np.uint16, shape=(3, 4))
    source[:] = 42
    create_project(tmp_path / 'project', source)
    assert source[0, 0] == 42
    assert not source._mmap.closed


def test_save_retry_conflict_and_reopen(tmp_path):
    path = create_demo(tmp_path / 'demo')
    store = store_at(path)
    original_files = {name: sha256(path / name) for name in ['images.npy', 'masks.npy', 'project.json']}
    labels = np.zeros((128, 160), dtype=np.uint32)
    body = save_body(store, labels)
    revision = store.save(body)['revision']
    assert store.save(body)['revision'] == revision
    with pytest.raises(Conflict, match='another tab'):
        store.save({**body, 'request_id': str(uuid.uuid4())})
    with pytest.raises(Conflict, match='reused'):
        store.save({**body, 'notes': 'Different request'})
    reopened = store_at(path)
    assert not np.frombuffer(base64.b64decode(reopened.frame('image', 0)['channels'][0]['labels']), dtype='<u4').any()
    assert reopened.audit()['saved_revisions'] == 1
    assert original_files == {name: sha256(path / name) for name in original_files}


def test_concurrent_saves_have_one_winner(tmp_path):
    path = create_demo(tmp_path / 'demo')
    store = store_at(path)
    body = save_body(store, np.zeros((128, 160), dtype=np.uint32))
    def save(request):
        try:
            return store.save(request)['saved']
        except Conflict:
            return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(save, [body, {**body, 'request_id': str(uuid.uuid4())}])) == [False, True]


def test_export_deleted_objects_untouched_frames_and_training_pairs(tmp_path):
    path = create_demo(tmp_path / 'demo')
    store = store_at(path)
    labels = np.zeros((128, 160), dtype=np.uint32)
    labels[3, 4] = 70000
    store.save(save_body(store, labels, reviewer='=FORMULA()'))
    exported = export_masks(path)
    result = tifffile.imread(exported['mask'])
    assert result.shape == (3, 2, 128, 160)
    assert np.array_equal(result[0, 0], labels)
    assert np.array_equal(result[1:], store.dataset.arrays['masks'][1:])
    manifest = json.loads(Path(exported['manifest']).read_text())
    assert manifest['all_source_frames'] and manifest['source_frame_indices'] == [0, 1, 2]
    assert manifest['mask_sha256'] == sha256(exported['mask'])
    csv = (Path(exported['directory']) / 'correction_log.csv').read_text()
    assert "'=FORMULA()" in csv
    target = export_training(path, tmp_path / 'training', frames=[0, 2])
    assert np.array_equal(tifffile.imread(target / 'frame_00000_masks.tif'), labels)
    assert np.array_equal(tifffile.imread(target / 'frame_00000.tif'), store.dataset.arrays['images'][0, 0])
    statuses = [record['status'] for record in json.loads((target / 'manifest.json').read_text())['frames']]
    assert statuses == ['corrected', 'unreviewed']
    with pytest.raises(FileExistsError):
        export_training(path, target)


def test_processed_images_and_reference_preferences(tmp_path):
    path = create_project(tmp_path / 'demo', np.full((2, 4, 5), -20, dtype=np.int16), axes='CYX', processed=np.full((2, 4, 5), .125), mask_names=['Cells'], image_channels=[1])
    store = store_at(path)
    frame = store.frame('image', 0)
    assert frame['processed_available']
    assert frame['intensity_domain']['raw'][0] < 0
    store.save_preference(dict(video='image', channel=1, source='layer', value={'mode': 'image', 'imageOpacity': .7}))
    store.save_preference(dict(video='image', channel=0, source='raw', value={'low': -100, 'high': 10, 'brightness': 0, 'contrast': 1}))
    assert store.preferences()['videos']['image']['1']['layer']['imageOpacity'] == .7
    with pytest.raises(ValueError):
        store.save_preference(dict(video='image', channel=1, source='layer', value={'mode': 'masks'}))


def test_source_change_detected_and_foreign_journal_rejected(tmp_path):
    path = create_demo(tmp_path / 'demo')
    other = create_demo(tmp_path / 'other')
    store = store_at(path)
    with pytest.raises(Conflict, match='different project'):
        ReviewStore(Dataset(other), path / 'review')
    with (path / 'masks.npy').open('ab') as handle:
        handle.write(b'changed')
    with pytest.raises(Conflict, match='source changed'):
        store.frame('image', 0)
    with pytest.raises(Conflict, match='data changed'):
        Dataset(path)


def test_local_http_lifecycle_tokens_and_cache(tmp_path):
    path = create_demo(tmp_path / 'demo')
    with launch(path, open_browser=False) as session:
        def get(route, headers=None):
            return urlopen(Request(session.url + route, headers=headers or {}))
        catalog = json.load(get('/api/catalog'))
        assert len(catalog['channels']) == 2
        response = get('/api/frame?video=image&frame=0&native=1')
        etag = response.headers['ETag']
        data = json.load(response)
        with pytest.raises(HTTPError) as cached:
            get('/api/frame?video=image&frame=0&native=1', {'If-None-Match': etag})
        assert cached.value.code == 304
        with pytest.raises(HTTPError) as rejected:
            get('/api/catalog', {'Host': 'untrusted.example'})
        assert rejected.value.code == 403
        body = save_body(store_at(path), np.zeros((128, 160), dtype=np.uint32))
        request = Request(session.url + '/api/save', data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
        with pytest.raises(HTTPError) as rejected:
            urlopen(request)
        assert rejected.value.code == 403
        request.add_header('X-Review-Token', catalog['token'])
        assert json.load(urlopen(request))['saved']
        changed = get('/api/frame?video=image&frame=0&native=1', {'If-None-Match': etag})
        assert changed.status == 200 and changed.headers['ETag'] != etag
        assert 'CytotoxicVision' in get('/').read().decode()
    assert session.closed and not session.thread.is_alive()


def test_napari_companion_reads_saved_corrections_without_editing(tmp_path, monkeypatch):
    path = create_demo(tmp_path / 'demo')
    store = store_at(path)
    labels = np.zeros((128, 160), dtype=np.uint32)
    store.save(save_body(store, labels))
    class Viewer:
        def __init__(self, **kwargs):
            self.layers, self.dims = [], types.SimpleNamespace()
        def add_image(self, data, **kwargs):
            self.layers.append(types.SimpleNamespace(data=data, kind='image'))
        def add_labels(self, data, **kwargs):
            layer = types.SimpleNamespace(data=data, kind='labels', editable=True)
            self.layers.append(layer)
            return layer
    monkeypatch.setitem(sys.modules, 'napari', types.SimpleNamespace(Viewer=Viewer))
    viewer = open_napari(path)
    mask_layers = [layer for layer in viewer.layers if layer.kind == 'labels']
    assert len(mask_layers) == 2 and not any(layer.editable for layer in mask_layers)
    assert not mask_layers[0].data[0].any()
    assert store.audit()['saved_revisions'] == 1
