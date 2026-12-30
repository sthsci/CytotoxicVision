import csv
from contextlib import nullcontext
import shutil
import sys
from types import SimpleNamespace

import numpy as np
import pytest
import tifffile

from cytotoxicvision.common import Conflict, sha256
from cytotoxicvision.experiment import load_experiment, open_experiment


def test_ome_projection_calibration_and_relocation(tmp_path):
    raw = tmp_path / 'raw'
    folder = raw / 'D1' / 'Control'
    folder.mkdir(parents=True)
    image = np.arange(3 * 2 * 4 * 9 * 11, dtype='uint16').reshape(3, 2, 4, 9, 11)
    path = folder / 'movie.ome.tif'
    tifffile.imwrite(path, image, photometric='minisblack', compression='deflate',
                     metadata={'axes': 'TCZYX', 'Channel': {'Name': ['Green', 'Red']},
                               'PhysicalSizeX': 500, 'PhysicalSizeXUnit': 'nm',
                               'PhysicalSizeY': .5, 'PhysicalSizeZ': 2, 'TimeIncrement': 20})
    exp = open_experiment(raw, workspace=tmp_path / 'analysis')
    assert exp.summary()['frames'] == 3
    row, = exp.select(donor=['D1'], condition='Control')
    key = row['id']
    assert exp.checksum(key) == sha256(path)
    assert row['channels'] == ['Green', 'Red']
    assert row['timestamps_s'] == [0, 20, 40]
    assert row['pixel_size_um'] == .5
    assert row['metadata']['spacing_um']['Z'] == 2
    assert row['shape'] == list(image.shape)
    for t in range(3):
        np.testing.assert_array_equal(exp.read(key, t, 1), image[t, :, 1])
        np.testing.assert_array_equal(exp.read(key, t, 'max'), image[t].max(1))
        np.testing.assert_array_equal(exp.read(key, t, 'mean'), image[t].mean(1))
    with pytest.raises(IndexError):
        exp.read(key, -1)
    with pytest.raises(ValueError):
        exp.read(key, z=4)
    destination = tmp_path / 'moved'
    raw.rename(destination)
    exp.relink(destination)
    np.testing.assert_array_equal(load_experiment(exp.workspace).read(key), image[0, :, 0])
    assert not (destination / 'CytotoxicVision').exists()


def test_generic_tiff_axis_override_and_rescan(tmp_path):
    arr = np.arange(5 * 6 * 7, dtype='uint16').reshape(5, 6, 7)
    path = tmp_path / 'ambiguous.tif'
    tifffile.imwrite(path, arr, metadata=None, photometric='minisblack')
    exp = open_experiment(tmp_path)
    assert 'axes' in exp.records[0]['error']
    exp.rescan(axes={path.name: 'ZYX'})
    key = exp.records[0]['id']
    assert exp.record(key)['shape'] == [1, 1, 5, 6, 7]
    np.testing.assert_array_equal(exp.read(key, z=4)[0], arr[-1])
    tifffile.imwrite(exp.workspace / 'results.tif', arr[0])
    path.write_bytes(b'changed')
    with pytest.raises(Conflict):
        exp.read(key)
    path.unlink()
    exp.rescan()
    assert exp.summary()['errors'] == exp.summary()['total'] == 1
    assert 'missing' in exp.record(key)['error']
    tifffile.imwrite(path, arr, metadata=None, photometric='minisblack')
    assert exp.rescan().summary()['readable'] == 1


def test_multiseries_rgb_and_axes(tmp_path):
    rgb = np.zeros((8, 11, 3), np.uint8)
    rgb[:, :, 2] = 23
    with tifffile.TiffWriter(tmp_path / 'fields.tiff') as tif:
        tif.write(rgb, photometric='rgb')
        tif.write(np.ones((7, 12), np.uint8))
    exp = open_experiment(tmp_path)
    a, b = exp.records
    assert a['id'] != b['id']
    np.testing.assert_array_equal(exp.read(a['id']), np.moveaxis(rgb, -1, 0))
    assert exp.read(b['id']).shape == (1, 7, 12)


def test_numbered_sequences_are_opt_in_and_naturally_sorted(tmp_path):
    for i in [10, 1, 2]:
        tifffile.imwrite(tmp_path / f'series{i}.tif', np.full((6, 7), i, np.uint8))
    exp = open_experiment(tmp_path)
    assert exp.summary()['total'] == 3
    row, = exp.rescan(sequences=True).records
    assert row['shape'] == [3, 1, 1, 6, 7]
    assert [exp.read(row['id'], t)[0, 0, 0] for t in range(3)] == [1, 2, 10]
    tifffile.imwrite(tmp_path / 'series3.tif', np.ones((6, 8), np.uint8))
    assert 'dimensions' in exp.rescan().records[0]['error']


def test_group_edits_csv_and_stale_session(tmp_path):
    folder = tmp_path / 'condition_1' / 'a'
    folder.mkdir(parents=True)
    tifffile.imwrite(folder / 'fov.tif', np.ones((6, 7), np.uint8))
    exp = open_experiment(tmp_path, folder_levels=['treatment', 'replicate'])
    stale = load_experiment(exp.workspace / 'experiment.json')
    row, = exp.select(treatment='condition_1', replicate='a')
    exp.update_groups(row['id'], {'treatment': 'control', 'batch': '1'})
    with pytest.raises(Conflict):
        stale.rescan()
    path = exp.export_csv(tmp_path / 'groups.csv')
    with pytest.raises(FileExistsError):
        exp.export_csv(path)
    with path.open(newline='') as f:
        exported, = csv.DictReader(f)
    assert exported['treatment'] == 'control'
    exported['replicate'] = 'B'
    with path.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=exported.keys())
        writer.writeheader()
        writer.writerow(exported)
    exp.import_csv(path)
    assert open_experiment(tmp_path).rescan().select(batch='1', replicate='B', treatment='control')
    path.write_text('id,batch\nunknown,3\n')
    with pytest.raises(KeyError):
        exp.import_csv(path)


def test_skip_symlinks(tmp_path):
    folder = tmp_path / 'root'
    folder.mkdir()
    path = tmp_path / 'other.tif'
    tifffile.imwrite(path, np.ones((6, 7), np.uint8))
    try:
        (folder / 'linked.tif').symlink_to(path)
    except OSError:
        pytest.skip('Cannot create symlinks')
    assert open_experiment(folder).records == []


def test_png_and_jpeg(tmp_path):
    image = pytest.importorskip('PIL.Image')
    arr = np.arange(63, dtype=np.uint8).reshape(7, 9)
    for ext in ('png', 'jpg'):
        image.fromarray(arr).save(tmp_path / f'image.{ext}')
    jpg, png = open_experiment(tmp_path).records
    exp = open_experiment(tmp_path)
    assert exp.read(jpg['id']).shape == (1, 7, 9)
    np.testing.assert_array_equal(exp.read(png['id'])[0], arr)


def test_czi_uses_scene_roi_offsets_and_channels(tmp_path, monkeypatch):
    def read(*, plane, scene, roi):
        assert roi == (10, 20, 7, 6)
        return np.full((6, 7, 1), scene * 100 + plane['T'] * 10 + plane['C'] + plane['Z'], np.uint16)
    f = SimpleNamespace(total_bounding_box={'C': (2, 4), 'T': (1, 4), 'Z': (0, 2)},
                        pixel_types={2: 'gray16', 3: 'gray16'}, raw_metadata='<Metadata/>',
                        scenes_bounding_rectangle={0: (10, 20, 7, 6), 1: (10, 20, 7, 6)}, read=read)
    monkeypatch.setitem(sys.modules, 'pylibCZIrw', SimpleNamespace(czi=SimpleNamespace(open_czi=lambda path: nullcontext(f))))
    (tmp_path / 'test.czi').touch()
    exp = open_experiment(tmp_path)
    assert len(exp.records) == 2
    assert exp.records[1]['shape'] == [3, 2, 2, 6, 7]
    np.testing.assert_array_equal(exp.read(exp.records[1]['id'], 2, 'max')[:, 0, 0], [133, 134])


def test_nd2_positions_and_nonstandard_loop_order(tmp_path, monkeypatch):
    f = SimpleNamespace(sizes={'Z': 3, 'P': 2, 'T': 4, 'C': 2, 'Y': 6, 'X': 7}, metadata=None,
                        dtype='uint16', read_frame=lambda idx: np.full((2, 6, 7), idx, np.uint16))
    monkeypatch.setitem(sys.modules, 'nd2', SimpleNamespace(ND2File=lambda p: nullcontext(f)))
    (tmp_path / 'test.nd2').touch()
    exp = open_experiment(tmp_path)
    first, second = exp.records
    assert first['shape'] == [4, 2, 3, 6, 7]
    assert exp.read(second['id'], 2, 1)[0, 0, 0] == 14


def test_imagej_and_duplicate_files(tmp_path):
    arr = np.ones((3, 4, 6, 7), np.uint16)
    tifffile.imwrite(tmp_path / 'field.tif', arr, imagej=True, resolution=(2, 2),
                     metadata={'axes': 'TZYX', 'unit': 'um', 'spacing': 1.5, 'finterval': 60})
    shutil.copyfile(tmp_path / 'field.tif', tmp_path / 'copy.tif')
    exp = open_experiment(tmp_path)
    first, second = exp.records
    assert first['timestamps_s'] == [0, 60, 120]
    assert first['metadata']['spacing_um'] == {'X': .5, 'Y': .5, 'Z': 1.5}
    assert exp.duplicates() == [[first['id'], second['id']]]


def test_round_trip_safe_csv(tmp_path):
    tifffile.imwrite(tmp_path / '=image.tif', np.ones((6, 7), np.uint8))
    exp = open_experiment(tmp_path)
    key = exp.records[0]['id']
    exp.update_groups(key, {'@sample': '=A1'})
    path = exp.export_csv(tmp_path / 'annotations.csv')
    assert "'=image.tif" in path.read_text()
    exp.update_groups(key, {'@sample': 'other'})
    exp.import_csv(path)
    assert exp.record(key)['groups'] == {'@sample': '=A1'}


def test_partial_acquisition_times_preserve_known_samples():
    from cytotoxicvision.readers import _record
    record=_record('TYX',(4,16,16),'uint16',times=[0,None,4,7])
    assert record['timestamps_s']==[0,None,4,7]
    assert _record('TYX',(4,16,16),'uint16',times=[0,None,7,4])['timestamps_s'] is None
