import json

import numpy as np
import pytest

from cytotoxicvision.preprocessing import OPERATIONS, Pipeline, normalize, unmix_channels


def test_normalize_percentiles_and_round_trip(tmp_path):
    image = np.array([[0, 1, 2, 3, 4]], dtype=np.uint16)
    pipeline = Pipeline().normalize((25, 75))
    path = pipeline.save(tmp_path / "recipe.json")
    assert json.loads(path.read_text()) == [{"name": "normalize", "params": {"low": 25, "high": 75}}]
    np.testing.assert_equal(Pipeline.load(path).apply(image), [[0, 0, 0.5, 1, 1]])
    np.testing.assert_equal(normalize(image, (25, 75), (-1, 1), False), [[-2, -1, 0, 1, 2]])
    np.testing.assert_equal(normalize(np.full((2, 3), 4)), np.zeros((2, 3)))
    np.testing.assert_equal(normalize(np.eye(10), (1, 50)), np.eye(10))


def test_shared_calibration_and_fixed_reference():
    images = np.arange(10).reshape(2, 1, 5)
    pipeline = Pipeline().normalize((0, 100))
    recipe = pipeline.fit(iter(images))
    assert recipe.steps == Pipeline().fixed_range(low=0, high=9).steps
    np.testing.assert_allclose(recipe.apply(images[0]), images[0] / 9)
    np.testing.assert_allclose(recipe.apply(images[1]), images[1] / 9)
    assert pipeline.steps[0]["name"] == "normalize"
    assert Pipeline().minmax().fit(images).steps == recipe.steps
    assert Pipeline().minmax().fit([np.zeros((2, 2))]).apply(np.zeros((2, 2))).max() == 0
    with pytest.raises(ValueError):
        pipeline.fit([])
    with pytest.raises(ValueError):
        pipeline.minmax().fit(images)


@pytest.mark.parametrize("name", OPERATIONS)
def test_operations(name):
    if name not in ("normalize", "fixed_range", "minmax"):
        pytest.importorskip("skimage")
    if name == "denoise_wavelet":
        pytest.importorskip("pywt")
    rng = np.random.default_rng(42)
    image = rng.integers(0, 65536, (40, 48), dtype=np.uint16)
    original = image.copy()
    pipeline = Pipeline()
    if name.startswith("remove_small_"):
        pipeline.threshold_otsu()
    result = pipeline.add(name).apply(image)
    assert result.shape == image.shape and result.dtype == np.float32
    assert np.isfinite(result).all()
    np.testing.assert_equal(image, original)


def test_binary_cleanup_on_exact_boundary():
    pytest.importorskip("skimage")
    image = np.array([[1, 1, 0, 1, 1, 1]])
    cleaned = Pipeline().remove_small_objects(max_size=2).apply(image)
    np.testing.assert_equal(cleaned, [[0, 0, 0, 1, 1, 1]])
    with pytest.raises(ValueError, match="binary"):
        Pipeline().remove_small_objects().apply(image * 3)


@pytest.mark.parametrize("steps", [
    [{"name": "__import__"}],
    [{"name": "minmax", "params": {"other": 2}}],
    [{"name": "normalize", "params": {"high": 0}}],
    [{"name": "threshold_local", "params": {"block_size": 2}}],
    [{"name": "gaussian", "params": {"sigma": float("nan")}}],
    [{"name": "opening", "params": {"radius": 3.2}}],
])
def test_reject_unknown_or_invalid_parameters(steps):
    with pytest.raises(ValueError):
        Pipeline(steps)


def test_unmix_channels():
    original = np.arange(12).reshape(2, 2, 3)
    mixing = np.array([[1, 0.2], [0.3, 1]])
    observed = (mixing @ original.reshape(2, -1)).reshape(original.shape)
    np.testing.assert_allclose(unmix_channels(observed, mixing), original, atol=1e-6)
    with pytest.raises(ValueError, match="full rank"):
        unmix_channels(observed, np.ones((2, 2)))


@pytest.mark.parametrize("pixels", [[], [[np.nan]], [[np.inf]], np.ones((2, 3, 4))])
def test_invalid_plane(pixels):
    with pytest.raises(ValueError):
        Pipeline().apply(pixels)

