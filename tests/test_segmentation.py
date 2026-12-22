import json
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from cytotoxicvision import segmentation as seg


def test_backend_info():
    info = seg.backend_info()
    assert info.keys() == seg.SEGMENTERS.keys()
    assert all(isinstance(item["available"], bool) for item in info.values())
    json.dumps(info, allow_nan=False)


@pytest.mark.parametrize('version, names', [('4.0.9', ['cpsam']), ('4.3', ['cpsam', 'cpsam_v2'])])
def test_cellpose_model_selection(monkeypatch, version, names):
    monkeypatch.setattr(seg, '_version', lambda name: {'cellpose': version, 'torch': '2.10'}.get(name))
    assert seg.backend_info()['cellpose']['models'] == names
    accelerator = SimpleNamespace(is_available=lambda: False)
    torch = SimpleNamespace(cuda=accelerator, backends=SimpleNamespace(mps=accelerator), device=str)
    models = SimpleNamespace(MODEL_NAMES=names, CellposeModel=lambda **kwargs: kwargs)
    monkeypatch.setitem(sys.modules, 'torch', torch)
    monkeypatch.setitem(sys.modules, 'cellpose', SimpleNamespace(models=models))
    assert seg.load_cellpose()['pretrained_model'] == seg.SEGMENTERS['cellpose']['model'] == 'cpsam'
    for model in names:
        assert seg.load_cellpose(model)['pretrained_model'] == model
    if 'cpsam_v2' not in names:
        with pytest.raises(ValueError, match='checkpoint'):
            seg.load_cellpose('cpsam_v2')


def test_stardist_cache_error(monkeypatch):
    models = SimpleNamespace(StarDist2D=SimpleNamespace(from_pretrained=lambda name: None))
    monkeypatch.setitem(sys.modules, 'stardist.models', models)
    seg.clear_model_cache()
    with pytest.raises(ValueError, match='Keras cache'):
        seg.segment(np.eye(32), method='stardist')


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


def test_stardist_input(monkeypatch):
    class Predictor:
        def predict_instances(self, image, **params):
            assert image.max() == 1
            assert params == {"prob_thresh": 0.38, "nms_thresh": 0.4}
            return np.ones(image.shape, dtype=np.uint32), None

    monkeypatch.setattr(seg, "_predictor", lambda *args: Predictor())
    result = seg.segment(np.eye(8) * 300, method="stardist", prob_thresh=0.38)
    assert result.shape == (8, 8)


@pytest.mark.parametrize("params", [
    {"method": "unsupported"},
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

