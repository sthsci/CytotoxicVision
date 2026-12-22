import json

import numpy as np
import pytest

from cytotoxicvision.preprocessing import OPERATIONS, Pipeline, illumination_correction, normalize, unmix_channels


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


def test_illumination_corrects_shading_without_removing_bright_features():
    pytest.importorskip("skimage")
    y, x = np.indices((128, 256))
    shade = 0.55 + 0.9 * x / 255
    cells = ((x - 48)**2 + (y - 64)**2 < 9) | ((x - 207)**2 + (y - 64)**2 < 9)
    image = (shade * np.where(cells, 2000, 100)).astype(np.float32)
    image[0, 0] = 65535
    corrected = illumination_correction(image, sigma=12)
    assert np.std(corrected[24]) < np.std(image[24]) / 5
    np.testing.assert_allclose(corrected[64, [48, 207]], [2000, 2000], rtol=.04)
    assert corrected[0, 0] > 65535
    np.testing.assert_array_equal(corrected, Pipeline().illumination_correction(sigma=12).apply(image))


def test_illumination_gain_limit_and_degenerate_fields():
    pytest.importorskip("skimage")
    image = np.full((32, 128), 100, np.float32)
    image[:, :32] = 0
    image[16, 4] = 0.01
    corrected = illumination_correction(image, sigma=3, max_gain=2)
    assert np.isfinite(corrected).all()
    assert corrected[16, 4] == pytest.approx(0.02)
    assert (corrected[image == 0] == 0).all()
    for value in (0, 42, -1):
        constant = np.full((4, 5), value)
        np.testing.assert_array_equal(illumination_correction(constant), constant)
    sparse = np.eye(64, dtype=np.float32)
    np.testing.assert_array_equal(illumination_correction(sparse), sparse)


def test_recipe_parameters_are_discoverable_and_saved(tmp_path):
    recipe = Pipeline().illumination_correction(sigma=18, max_gain=1.8).rolling_ball(radius=12)
    recipe.equalize_adapthist(clip_limit=0.03, kernel_size=24)
    assert set(OPERATIONS).issubset(dir(recipe))
    assert Pipeline.load(recipe.save(tmp_path / "custom.json")).steps == [
        {"name": "illumination_correction", "params": {"sigma": 18, "max_gain": 1.8}},
        {"name": "rolling_ball", "params": {"radius": 12}},
        {"name": "equalize_adapthist", "params": {"clip_limit": 0.03, "kernel_size": 24}},
    ]
    for step in recipe.steps:
        name = step["name"]
        assert getattr(Pipeline(), name)().steps[0]["params"] == OPERATIONS[name]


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
    [{"name": "illumination_correction", "params": {"sigma": 0}}],
    [{"name": "illumination_correction", "params": {"max_gain": 0.9}}],
    [{"name": "illumination_correction", "params": {"max_gain": float("inf")}}],
    [{"name": "equalize_adapthist", "params": {"clip_limit": 2}}],
    [{"name": "rolling_ball", "params": {"radius": 0}}],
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

