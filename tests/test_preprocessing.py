import json

import numpy as np
import pytest

from cytotoxicvision.preprocessing import OPERATIONS, OPERATION_GROUPS, Pipeline, illumination_correction, normalize, unmix_channels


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
    if name in OPERATION_GROUPS["Binary morphology"]:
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



def test_grouped_recipe_choices_are_unique_and_round_trip(tmp_path):
    keys = [name for names in OPERATION_GROUPS.values() for name in names]
    assert keys == list(OPERATIONS)
    recipe = Pipeline()
    for name in keys:
        recipe.add(name)
    assert Pipeline.load(recipe.save(tmp_path / 'all.json')).steps == recipe.steps


@pytest.mark.parametrize("name,params", [
    ("canny", {"low_threshold": 0.8, "high_threshold": 0.2}),
    ("frangi", {"min_sigma": 4, "max_sigma": 2}),
    ("frangi", {"black_ridges": 1}),
    ("butterworth", {"cutoff_frequency_ratio": 0.6}),
    ("gabor", {"frequency": 0}),
    ("difference_of_gaussians", {"low_sigma": 4, "high_sigma": 1}),
    ("rank_gradient_percentile", {"p0": 95}),
    ("area_opening", {"connectivity": 3}),
    ("corner_fast", {"n": 19}),
    ("local_binary_pattern", {"points": 48}),
    ("richardson_lucy", {"num_iter": 3.5}),
    ("wiener", {"psf_sigma": 0}),
    ("rank___getattr__", {}),
    ("corner_peaks", {}),
])
def test_operation_domains_and_allowlist(name, params):
    with pytest.raises(ValueError):
        Pipeline().add(name, **params)


def test_spatial_frequency_and_edge_responses():
    pytest.importorskip("skimage")
    from skimage import filters

    plane = np.zeros((48, 64), np.float32)
    plane[20:26, 15:50] = 1
    np.testing.assert_allclose(Pipeline().sobel().apply(plane), filters.sobel(plane))
    np.testing.assert_allclose(Pipeline().difference_of_gaussians().apply(plane),
                               filters.difference_of_gaussians(plane, 1, 4))
    real, imag = filters.gabor(plane, 0.2, theta=np.pi / 2, sigma_x=3, sigma_y=3)
    np.testing.assert_allclose(Pipeline().gabor(frequency=0.2, theta=90).apply(plane), np.hypot(real, imag))
    assert Pipeline().canny().apply(plane).max() == 1
    assert Pipeline().sato().apply(plane)[23, 32] > 0
    assert Pipeline().sato(black_ridges=True).apply(1-plane)[23, 32] > 0


def test_rank_filters_use_quantised_input_and_entropy_is_in_bits():
    pytest.importorskip("skimage")
    from skimage import filters, morphology, util

    x = np.linspace(0, 16383, 63 * 41).reshape(63, 41).astype(np.float32)
    codes = util.img_as_ubyte(x / x.max())
    expected = filters.rank.entropy(codes, morphology.disk(2))
    np.testing.assert_allclose(Pipeline().rank_entropy(radius=2).apply(x), expected)
    assert 0 < expected.max() < 8
    np.testing.assert_array_equal(Pipeline().rank_percentile(radius=2, p0=.75).apply(x),
                                  filters.rank.percentile(codes, morphology.disk(2), p0=.75))


def test_component_filters_and_binary_reductions():
    pytest.importorskip("skimage")
    image = np.zeros((40, 52), np.float32)
    image[2, 3] = 1
    image[10:30, 5:17] = 0.5
    for name in ("area_opening", "diameter_opening", "opening_by_reconstruction"):
        cleaned = Pipeline().add(name).apply(image)
        assert cleaned[2, 3] == 0
        assert cleaned[10, 5] == .5
    with pytest.raises(ValueError, match="binary"):
        Pipeline().skeletonize().apply(image)
    mask = image > 0
    for name in ("skeletonize", "thin", "medial_axis"):
        p = Pipeline().add(name)
        first = p.apply(mask)
        assert 0 < first.sum() < mask.sum()
        assert (first <= mask).all()
        np.testing.assert_array_equal(first, p.apply(mask))


def test_deconvolution_requires_a_plausible_psf():
    pytest.importorskip("skimage")
    from skimage import restoration

    raw = np.zeros((41, 41), np.float32)
    raw[20, 20] = 1024
    y, x = np.indices((7, 7)) - 3
    kernel = np.exp(-(x*x+y*y)/2)
    result = Pipeline().richardson_lucy(psf_sigma=1, num_iter=3).apply(raw)
    expected = restoration.richardson_lucy(raw, kernel/kernel.sum(), num_iter=3, clip=False)
    np.testing.assert_allclose(result, expected, atol=1e-5)
    assert result.max() > 1
    with pytest.raises(ValueError, match="nonnegative"):
        Pipeline().richardson_lucy().apply(raw - 1)
    with pytest.raises(ValueError, match="fit inside"):
        Pipeline().wiener(psf_sigma=10).apply(raw)


def test_flat_shape_index_and_shared_calibration():
    pytest.importorskip("skimage")
    plane = np.ones((64, 64), np.float32)
    np.testing.assert_array_equal(Pipeline().shape_index().apply(plane), np.zeros_like(plane))
    ramp = np.arange(2048).reshape(32, 64)
    fitted = Pipeline().area_opening().normalize((0, 100)).invert().fit([ramp, ramp * 2])
    assert fitted.apply(ramp).min() == pytest.approx(.5)
    assert fitted.apply(2 * ramp).min() == pytest.approx(0)
