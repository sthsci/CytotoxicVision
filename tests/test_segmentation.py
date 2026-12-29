import json
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from cytotoxicvision import segmentation as seg


def test_backend_info():
    info = seg.backend_info()
    assert info.keys() == seg.SEGMENTERS.keys()
    assert info["threshold"]["algorithms"] == list(seg.THRESHOLD_ALGORITHMS)
    assert all(isinstance(item["available"], bool) for item in info.values())
    json.dumps(info, allow_nan=False)


@pytest.mark.parametrize('version, names', [('4.0.9', ['cpsam']), ('4.3', ['cpsam', 'cpsam_v2'])])
def test_cellpose_model_selection(monkeypatch, tmp_path, version, names):
    monkeypatch.setattr(seg, '_version', lambda name: {'cellpose': version, 'torch': '2.10'}.get(name))
    assert seg.backend_info()['cellpose']['models'] == names
    accelerator = SimpleNamespace(is_available=lambda: False)
    torch = SimpleNamespace(cuda=accelerator, backends=SimpleNamespace(mps=accelerator), device=str)
    for name in names:
        (tmp_path / name).write_bytes(b"synthetic checkpoint")
    models = SimpleNamespace(MODEL_NAMES=names, CellposeModel=lambda **kwargs:
                             SimpleNamespace(pretrained_model=str(tmp_path / kwargs['pretrained_model']),
                                             device=kwargs['device']))
    monkeypatch.setitem(sys.modules, 'torch', torch)
    monkeypatch.setitem(sys.modules, 'cellpose', SimpleNamespace(models=models))
    assert seg.load_cellpose().pretrained_model == str(tmp_path / 'cpsam')
    assert seg.SEGMENTERS['cellpose']['model'] == 'cpsam'
    for model in names:
        assert seg.load_cellpose(model).pretrained_model == str(tmp_path / model)
    if 'cpsam_v2' not in names:
        with pytest.raises(ValueError, match='checkpoint'):
            seg.load_cellpose('cpsam_v2')


def test_stardist_cache_error(monkeypatch):
    models = SimpleNamespace(StarDist2D=SimpleNamespace(from_pretrained=lambda name: None))
    monkeypatch.setitem(sys.modules, 'stardist.models', models)
    seg.clear_model_cache()
    with pytest.raises(ValueError, match='Keras cache'):
        seg.segment(np.eye(32), method='stardist')


def test_model_availability_is_not_execution_verification(monkeypatch):
    monkeypatch.setattr(seg, '_version', lambda name: {'cellpose': '4.3rc1', 'torch': '2.16'}.get(name))
    info = seg.backend_info()['cellpose']
    assert info['models'] == ['cpsam', 'cpsam_v2']
    assert info['model_status']['cpsam_v2']['available']
    assert not info['model_status']['cpsam_v2']['weights_checked']
    assert not info['model_status']['cpsam_v2']['device_checked']
    assert info['model_status']['cpdino']['missing'] == ['DINOv3 inference package']


@pytest.mark.parametrize('wrong', ['checkpoint', 'device'])
def test_cellpose_never_silently_substitutes(monkeypatch, tmp_path, wrong):
    monkeypatch.setattr(seg, '_version', lambda name: {'cellpose': '4.3', 'torch': '2.16'}.get(name))
    accelerator = SimpleNamespace(is_available=lambda: False)
    torch = SimpleNamespace(cuda=accelerator, backends=SimpleNamespace(mps=accelerator), device=str)
    checkpoint = tmp_path / ('cpsam_v2' if wrong == 'checkpoint' else 'cpsam')
    checkpoint.write_bytes(b'synthetic weights')
    models = SimpleNamespace(MODEL_NAMES=['cpsam'], CellposeModel=lambda **kwargs:
                             SimpleNamespace(pretrained_model=str(checkpoint), device='mps' if wrong == 'device' else 'cpu'))
    monkeypatch.setitem(sys.modules, 'torch', torch)
    monkeypatch.setitem(sys.modules, 'cellpose', SimpleNamespace(models=models))
    with pytest.raises(RuntimeError, match='different'):
        seg.load_cellpose('cpsam', device='cpu')


def test_missing_dino_is_actionable_before_loading(monkeypatch):
    monkeypatch.setattr(seg, '_version', lambda name: {'cellpose': '4.3', 'torch': '2.16'}.get(name))
    models = SimpleNamespace(MODEL_NAMES=['cpdino'])
    monkeypatch.setitem(sys.modules, 'torch', SimpleNamespace())
    monkeypatch.setitem(sys.modules, 'cellpose', SimpleNamespace(models=models))
    def missing(name):
        raise ImportError('DINO unavailable')
    monkeypatch.setattr(seg, 'import_module', missing)
    with pytest.raises(ImportError, match='requires DINOv3'):
        seg.load_cellpose('cpdino')


def test_model_check_records_exact_weights_without_duplicate_inference(monkeypatch, tmp_path):
    from hashlib import sha256
    calls = []
    checkpoint = tmp_path / 'cpsam'
    checkpoint.write_bytes(b'synthetic weights')
    def evaluate(image, **kwargs):
        calls.append(kwargs)
        labels = np.zeros(image.shape, np.uint32)
        labels[30:50, 30:50] = 1
        return labels, [], []
    predictor = SimpleNamespace(eval=evaluate, pretrained_model=str(checkpoint), device='cpu')
    monkeypatch.setattr(seg, 'load_cellpose', lambda model, device: predictor)
    seg.clear_model_cache()
    result = seg.check_model('cellpose', model='cpsam', device='cpu', flow_threshold=.3)
    assert len(calls) == 1
    assert result['model'] == 'cpsam' and result['device'] == 'cpu'
    assert result['parameters']['flow_threshold'] == .3
    assert result['checkpoint_files'] == [{'name': 'cpsam', 'bytes': 17,
                                          'sha256': sha256(b'synthetic weights').hexdigest()}]
    assert result['validation'] == 'synthetic execution only'
    assert result['object_count'] == 1
    changed = seg.check_model('cellpose', model='cpsam', device='cpu', flow_threshold=.4)
    assert changed['signature'] != result['signature']
    json.dumps(result, allow_nan=False)
    seg.clear_model_cache()


def test_checkpoint_provenance_follows_loaded_weights(monkeypatch, tmp_path):
    from hashlib import sha256
    checkpoint = tmp_path / 'cpsam'
    checkpoint.write_bytes(b'first weights')
    loads = []

    def load(model, device):
        loads.append(checkpoint.read_bytes())
        return SimpleNamespace(pretrained_model=str(checkpoint), device='cpu',
                               eval=lambda image, **options: (np.zeros(image.shape, np.uint32), [], []))

    monkeypatch.setattr(seg, 'load_cellpose', load)
    seg.clear_model_cache()
    try:
        seg.segment(np.eye(32), model='cpsam', device='cpu')
        checkpoint.write_bytes(b'second, updated weights')
        # Reporting a completed prediction describes the model loaded then.
        old = seg.model_provenance('cellpose', model='cpsam', device='cpu')
        assert old['checkpoint_files'][0]['sha256'] == sha256(b'first weights').hexdigest()
        assert loads == [b'first weights']
        # The next prediction must reload the changed file and update its record.
        seg.segment(np.eye(32), model='cpsam', device='cpu')
        new = seg.model_provenance('cellpose', model='cpsam', device='cpu')
        assert new['checkpoint_files'][0]['sha256'] == sha256(b'second, updated weights').hexdigest()
        assert loads == [b'first weights', b'second, updated weights']
    finally:
        seg.clear_model_cache()


def test_watershed():
    pytest.importorskip("skimage")
    y, x = np.indices((70, 70))
    foreground = (((x - 24)**2 + (y - 35)**2 < 14**2)
                  | ((x - 46)**2 + (y - 35)**2 < 14**2))
    image = foreground.astype(np.uint16) * 1024
    image[1, 1] = 1024
    labels = seg.segment(image, method="watershed")
    assert labels.dtype == np.uint32
    np.testing.assert_equal(labels > 0, foreground)
    assert seg.quality(labels)["count"] == 2
    inverse = seg.segment(1024 - image, method="watershed", invert=True, threshold=512)
    np.testing.assert_equal(labels, inverse)
    empty = seg.segment(np.ones((32, 32)), method="watershed")
    assert not empty.any()
    assert seg.quality(empty)["count"] == 0


@pytest.mark.parametrize("algorithm", seg.THRESHOLD_ALGORITHMS)
def test_threshold_algorithms(algorithm):
    pytest.importorskip("skimage")
    image = np.random.default_rng(9).normal(100, 2, (48, 60)).astype(np.float32)
    image[10:30, 15:35] += 200
    labels = seg.segment(image, "threshold", algorithm=algorithm, value=200, low=160, high=240, min_size=1)
    assert labels.dtype == np.uint32 and labels.shape == image.shape
    assert labels[20, 25] > 0 and labels[5, 5] == 0
    if algorithm not in ("manual", "hysteresis"):
        assert not seg.segment(np.ones((10, 10)), "threshold", algorithm=algorithm).any()


def test_threshold_units_and_classes():
    pytest.importorskip("skimage")
    image = np.array([[0, 150, 255]], np.uint16) * 100
    for algorithm in ("manual", "multiotsu"):
        options = {"algorithm": algorithm, "value": 15000, "min_size": 1}
        bright = seg.segment(image, "threshold", **options)
        dark = seg.segment(image, "threshold", invert=True, **options)
        np.testing.assert_equal(bright, [[0, 0, 1]])
        np.testing.assert_equal(dark, [[1, 0, 0]])
    labels = seg.segment(image, "threshold", algorithm="multiotsu", foreground_classes=2, min_size=1)
    np.testing.assert_equal(labels, [[0, 1, 1]])


@pytest.mark.parametrize("connectivity", [1, 2])
def test_threshold_connectivity_and_hysteresis(connectivity):
    pytest.importorskip("skimage")
    image = np.diag([100, 60, 50]).astype(np.int16)
    options = {"min_size": 1, "connectivity": connectivity}
    labels = seg.segment(image, "threshold", **options)
    assert labels.max() == (3 if connectivity == 1 else 1)
    strong = seg.segment(image, "threshold", algorithm="hysteresis", low=50, high=80, **options)
    inverse = seg.segment(-image, "threshold", algorithm="hysteresis", low=-80, high=-50, invert=True, **options)
    np.testing.assert_equal(strong, inverse)
    np.testing.assert_equal(strong, np.diag([1, int(connectivity == 2), 0]))


def test_threshold_cleanup():
    pytest.importorskip("skimage")
    image = np.zeros((10, 10), np.uint16)
    image[1:6, 1:6] = 100
    image[3, 3] = 0
    image[0, 8] = 100
    image[7:9, 7:9] = 100
    assert not seg.segment(image, "threshold", min_size=25).any()
    labels = seg.segment(image, "threshold", max_hole_size=1, min_size=25)
    expected = np.zeros_like(image)
    expected[1:6, 1:6] = 1
    np.testing.assert_equal(labels, expected)
    labels = seg.segment(image, "threshold", max_hole_size=1000, clear_border=True, min_size=1)
    expected[7:9, 7:9] = 2
    np.testing.assert_equal(labels, expected)


@pytest.mark.parametrize("params", [
    {"algorithm": "other"}, {"algorithm": "sauvola", "r": -1},
    {"algorithm": "local_mean", "block_size": 4}, {"algorithm": "niblack", "block_size": 1},
    {"algorithm": "multiotsu", "foreground_classes": 3}, {"algorithm": "multiotsu", "classes": 6},
    {"algorithm": "hysteresis", "low": 5, "high": 4}, {"connectivity": 3},
    {"min_size": True}, {"max_hole_size": -1}, {"model": "cpsam"}, {"value": float("nan")},
])
def test_threshold_parameters(params):
    pytest.importorskip("skimage")
    with pytest.raises(ValueError):
        seg.segment(np.ones((10, 10)), "threshold", **params)


def test_sparse_label_stats():
    labels = np.zeros((10, 10), np.uint32)
    labels[:3, :3] = 4294967295
    labels[5:8, 5:8] = 4
    stats = seg.quality(labels)
    assert stats["mean_area"] == 9
    assert stats["coverage"] == 0.18
    assert stats["count"] == 2
    assert stats["border_count"] == 1
    pytest.importorskip("skimage")
    objects = seg.objects(labels)
    json.dumps(objects, allow_nan=False)
    assert [obj["id"] for obj in objects] == [4, 4294967295]
    assert [obj["border"] for obj in objects] == [False, True]
    assert seg.objects(labels[:3, :3])[0]["id"] == 4294967295
    assert seg.objects(np.zeros_like(labels)) == []


def test_object_measurements():
    pytest.importorskip("skimage")
    labels = np.zeros((6, 8), np.uint32)
    labels[1:4, 2:6] = 4294967295
    labels[5, 7] = 1
    image = np.arange(labels.size, dtype=np.uint16).reshape(labels.shape) + 12000
    simple = seg.objects(labels)
    assert simple[0].keys() == {"id", "area", "diameter", "eccentricity", "circularity", "border"}
    objects = seg.objects(labels, image)
    json.dumps(objects, allow_nan=False)
    single, rectangle = objects
    assert single["intensity_std"] == 0 and single["intensity_mean"] == image[5, 7]
    assert rectangle["id"] == 4294967295
    assert rectangle["centroid_x"] == 3.5 and rectangle["centroid_y"] == 2
    assert rectangle["axis_major_length"] > rectangle["axis_minor_length"] > 0
    assert rectangle["solidity"] == rectangle["extent"] == rectangle["euler_number"] == 1
    assert rectangle["perimeter"] == 10
    for kind in ("mean", "min", "max", "std"):
        assert rectangle["intensity_" + kind] == pytest.approx(getattr(image[1:4, 2:6], kind)())
    for invalid in (image[:, 1:], image * np.nan, image.astype(str), image.astype(complex)):
        with pytest.raises(ValueError, match="intensity"):
            seg.objects(labels, invalid)


def test_predictors(monkeypatch, tmp_path):
    loads = []

    class Predictor:
        def eval(self, image, **params):
            assert params["diameter"] is None
            assert params["normalize"] is False
            assert params["flow_threshold"] == 0.6
            image[:] = 1
            return image.astype(np.uint16), None, None

    def load(model, device):
        loads.append((model, device))
        return Predictor()

    monkeypatch.setattr(seg, "load_cellpose", load)
    path = tmp_path / "weights"
    path.touch()
    try:
        source = np.zeros((4, 4), dtype=np.float32)
        for _ in range(2):
            result = seg.segment(source, model=path, device="cpu", normalize=False, flow_threshold=0.6)
            assert result.dtype == np.uint32 and result.all()
            assert not source.any()
        assert loads == [(str(path.resolve()), "cpu")]
    finally:
        seg._predictor.cache_clear()


def test_model_controls(monkeypatch):
    class Predictor:
        _cv_weight_snapshot = ()

        def predict_instances(self, image, **params):
            assert params["n_tiles"] == (2, 3) and params["scale"] == 1.5 and not params["sparse"]
            return np.zeros(image.shape, dtype=np.uint32), None

        def eval(self, image, **params):
            assert params["batch_size"] == 2 and params["niter"] == 100
            assert params["tile_overlap"] == 0.3 and params["augment"] and not params["resample"]
            return np.zeros(image.shape, dtype=np.uint32), None, None

    monkeypatch.setattr(seg, "_predictor", lambda *args: Predictor())
    seg.segment(np.eye(32), method="stardist", tiles_y=2, tiles_x=3, scale=1.5, sparse=False)
    seg.segment(np.eye(32), batch_size=2, niter=100, tile_overlap=0.3, augment=True, resample=False)


def test_stardist_input(monkeypatch):
    class Predictor:
        _cv_weight_snapshot = ()

        def predict_instances(self, image, **params):
            assert image.max() == 1
            assert params == {"prob_thresh": 0.38, "nms_thresh": 0.4}
            return np.ones(image.shape, dtype=np.uint32), None

    monkeypatch.setattr(seg, "_predictor", lambda *args: Predictor())
    result = seg.segment(np.eye(8) * 300, method="stardist", prob_thresh=0.38)
    assert result.shape == (8, 8)


@pytest.mark.parametrize("params", [
    {"method": "unsupported"},
    {"method": "cellpose", "tile_overlap": 0.8},
    {"method": "cellpose", "max_size_fraction": 0},
    {"method": "stardist", "scale": -1},
    {"method": "stardist", "tiles_x": 10},
    {"method": "cellpose", "foo": 3},
    {"method": "cellpose", "normalize": "false"},
    {"method": "stardist", "device": "cuda"},
    {"method": "stardist", "prob_thresh": 2},
    {"method": "watershed", "min_size": -1},
    {"method": "watershed", "min_distance": 0.1},
])
def test_bad_parameters(params):
    with pytest.raises(ValueError):
        seg.segment(np.ones((4, 4)), **params)


@pytest.mark.parametrize("labels", [np.array([[-1]]), np.ones((3, 3)), np.array([[2**32]])])
def test_bad_labels(labels):
    with pytest.raises(ValueError):
        seg.quality(labels)

