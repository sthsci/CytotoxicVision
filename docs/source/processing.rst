Preprocessing and segmentation
==============================

Start with one field and inspect several frames. Include a dim frame and a
crowded one. A threshold that works early in a time series can miss cells
later if fluorescence fades. Keep the raw channel for intensity measurements
and use the processed plane as a separate segmentation input.

From pixels to instances
------------------------

The example below makes two overlapping disks. It runs on the CPU with
``cytotoxicvision[processing]`` and needs no network connection or model weights.

.. code-block:: python

   import numpy as np
   from cytotoxicvision.preprocessing import Pipeline
   from cytotoxicvision.segmentation import objects, quality, segment

   y, x = np.indices((70, 70))
   left = (x - 24)**2 + (y - 35)**2 < 14**2
   right = (x - 46)**2 + (y - 35)**2 < 14**2
   raw = (left | right).astype(np.uint16) * 1024

   recipe = Pipeline().normalize(percentiles=(1, 99.8)).gaussian(sigma=1)
   processed = recipe.apply(raw)
   labels = segment(processed, method="watershed", min_distance=5)
   print(quality(labels)["count"])  # 2
   print(objects(labels)[0])

Each ``apply`` or ``segment`` call takes one finite, non-empty ``(Y, X)`` image. To use an experiment
record, select the channel from the ``(C, Y, X)`` array returned by
``experiment.read(record["id"], frame=0, z=0)``. A segmentation returns
a ``uint32`` label image of the same shape. Zero denotes background.
Positive integers identify individual instances within one frame. The same
integer in another frame can refer to a different cell.

Recipe API
----------

.. autoclass:: cytotoxicvision.preprocessing.Pipeline
   :members:

Call an operation as a method with keyword arguments or pass its name to
``add``. For example, ``recipe.median(radius=2)`` and
``recipe.add("median", radius=2)`` have the same effect. The convenience
method ``recipe.normalize(percentiles=(1, 99.8))`` records ``low`` and
``high`` separately. To inspect all accepted operations and their default
parameters, import ``OPERATIONS`` from ``cytotoxicvision.preprocessing``.

.. code-block:: python

   recipe = Pipeline([
       {"name": "white_tophat", "params": {"radius": 12}},
       {"name": "normalize", "params": {"low": 1, "high": 99.8}},
   ])
   recipe.save("nuclei.json")
   restored = Pipeline.load("nuclei.json")
   result = restored.apply(raw)

Methods that add a step modify the current pipeline and return it. To
test another configuration while retaining the original, construct a
new pipeline from ``Pipeline(recipe.steps)``. ``fit`` returns a separate
pipeline. Use an empty pipeline to copy an image as float32.

The Python recipe file is a JSON array of ordered steps for one image plane.
A Studio preset can include several layers, each with its own recipe,
input channel and segmentation settings. To use one recipe in a batch,
pass ``recipe.steps`` as the layer's ``steps`` value.

Normalisation across time
~~~~~~~~~~~~~~~~~~~~~~~~~

Frame-wise normalisation recomputes the intensity limits for every image.
It can obscure a loss of fluorescence. To hold the scale constant, fit a
single range on representative frames or set it from calibrated limits.

.. code-block:: python

   frames = [raw, raw // 2]
   common = Pipeline().normalize((0, 100)).fit(frames)
   print(common.steps)
   print([float(common.apply(frame).max()) for frame in frames])  # [1.0, 0.5]
   reference = Pipeline().fixed_range(low=0, high=4095)

``fit`` measures intensities after any preceding steps. The original recipe
is unchanged. Fitting requires exactly one ``normalize`` or ``minmax`` step.
Save the fitted recipe to reuse the actual limits. If both percentiles
coincide, the full observed range is used. A constant series uses a width of
one intensity unit. Per-frame histogram equalisation can still change the
contrast independently. Model backends can also renormalise their input.

.. autofunction:: cytotoxicvision.preprocessing.normalize

For two distinct percentile values :math:`L` and :math:`H` and the
default output interval, the transformation is

.. math::

   I_{\mathrm{scaled}}=\mathrm{clip}\left(\frac{I-L}{H-L},0,1\right).

The lower percentile maps to zero and the upper percentile to one. More
extreme values are clipped unless ``clip=False``. For example,
``normalize(raw, (2, 98), output_range=(0, 255))`` produces floating-point
pixels on a scale from zero to 255. It does not convert the image to
8-bit integers.

Correcting uneven illumination
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Choose a correction by comparing similar cells across the field. If the same
cell type looks dimmer at the edge and the background dims in proportion,
illumination may vary across the sensor. Division by an estimated field can
reduce this effect. If an extra haze raises the background and cell intensity
by roughly the same amount, try rolling-ball subtraction. CLAHE adjusts local
contrast and can make weak structures easier to see. It also changes relative
brightness, so retain the original image for fluorescence measurements.

.. code-block:: python

   from cytotoxicvision.preprocessing import Pipeline

   shading = Pipeline().illumination_correction(sigma=40, max_gain=2)
   haze = Pipeline().rolling_ball(radius=50)
   contrast = Pipeline().normalize().equalize_adapthist(clip_limit=0.01, kernel_size=32)

In Studio, **Even illumination** applies illumination correction with
the default gain limit of three followed by percentile normalisation.
For the first example above, set the gain limit to two and remove the
normalisation step. The Gaussian field estimate uses
`skimage.filters.gaussian <https://scikit-image.org/docs/stable/api/skimage.filters.html#skimage.filters.gaussian>`_.
The additive and local contrast examples use
`rolling_ball <https://scikit-image.org/docs/stable/api/skimage.restoration.html#skimage.restoration.rolling_ball>`_
and
`equalize_adapthist <https://scikit-image.org/docs/stable/api/skimage.exposure.html#skimage.exposure.equalize_adapthist>`_.

These are alternative starting points. Preview the correction before
normalising the image. Compare the centre and corners, then check a frame
with a different cell density. Lower ``max_gain`` if dark regions become
noisy. Increase ``sigma`` if individual cells leave dark halos. The values
above are examples and depend on the acquisition's pixel size.

.. autofunction:: cytotoxicvision.preprocessing.illumination_correction

To estimate the illumination field :math:`F`, the algorithm clips the image
between zero and its 95th percentile, then applies a Gaussian filter with
reflected edges. Clipping limits the influence of unusually bright features.
The algorithm corrects the original, unclipped intensities :math:`I` using
the median field intensity :math:`m` and maximum gain :math:`g`.

.. math::

   I_{\mathrm{corrected}}(x,y) =
   I(x,y)\,\frac{m}{\max\left(F(x,y), m/g\right)}

A region with half the median illumination receives twice its original
intensity when the gain limit permits it. The output retains the input
intensity scale and can exceed the detector's integer range. The estimate
is computed separately for each plane, even with series normalisation.
If the 95th percentile or median field is non-positive, the plane passes
through unchanged.

The field estimate assumes that gradual spatial changes mainly reflect
illumination. Cell clusters, genuine intensity gradients and sparse signal
on a black background can violate this assumption. When calibrated
measurements are required, collect a matched flat-field reference and
apply that calibration separately.

Fluorescence channel unmixing
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. autofunction:: cytotoxicvision.preprocessing.unmix_channels

For spectral unmixing, supply an independently measured square matrix. For
example, if channel 1 collects 20% of fluorophore 2 and channel 2 collects
10% of fluorophore 1, use ``[[1, 0.2], [0.1, 1]]`` after scaling both main
responses to one. Check that the matrix follows the same order as the
image channels. Nearly dependent columns can amplify acquisition noise.
The function rejects singular matrices and returns a CYX array. Apply
single-plane recipes after choosing an unmixed channel.

Operation reference
-------------------

The catalogue offers 95 preprocessing operations in ten groups. Of
these, 89 each use a distinct scikit-image function as their main step.
Three use NumPy to set intensity limits. Illumination correction and
opening and closing by reconstruction combine existing operations.

The catalogue covers single-channel, two-dimensional images. Each step
must preserve the pixel grid so that the mask can be edited against the
original image. Tasks such as aligning two acquisitions or resampling a
volume require separate inputs and coordinate information. Use the
`scikit-image API <https://scikit-image.org/docs/stable/api/api.html>`_
directly in Python for those tasks.

Parameters below are CytotoxicVision defaults. Spatial sizes are pixels.
Provide whole numbers for integer defaults. The recipe rejects unknown
names, unexpected parameters, non-finite values and invalid ranges.
All operations return float32 planes, including binary and class images.
The operation groups and defaults used in the interface are also available
in Python. They define the allowed recipe steps.

.. code-block:: python

   from cytotoxicvision.preprocessing import OPERATIONS, OPERATION_GROUPS

   for name in OPERATION_GROUPS["Ridges"]:
       print(name, OPERATIONS[name])

A response map, a binary foreground image and an intensity plane share the
same grid. Their pixel values have different meanings. Inspect intermediate
results before combining steps. In particular, avoid treating texture codes,
skeletons or gradient magnitudes as calibrated fluorescence.

.. _working-range:

Intensity and contrast
~~~~~~~~~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 33 24 43

   * - Operation
     - Defaults
     - Interpretation
   * - ``normalize``
     - ``low=1, high=99.8``
     - Clip intensities to two increasing percentiles in [0, 100] and rescale to [0, 1].
   * - ``minmax``
     - No parameters
     - Map minimum and maximum to zero and one. Constant images become zero.
   * - ``fixed_range``
     - ``low=0, high=65535``
     - Use fixed intensity limits. Values outside the interval are clipped.
   * - ``invert``
     - No parameters
     - Subtract unit-range intensity from one. Dark features become bright.
   * - ``adjust_gamma``
     - ``gamma=1``
     - Raise intensities to a positive power. A value below one brightens midtones.
   * - ``adjust_log``
     - ``gain=1``
     - Logarithmic compression reduces the relative contrast of bright structures.
   * - ``adjust_sigmoid``
     - ``cutoff=0.5, gain=10``
     - Set the midpoint and steepness of a sigmoid intensity transform.
   * - ``equalize_hist``
     - No parameters
     - Redistribute intensities using the image histogram.
   * - ``equalize_adapthist``
     - ``clip_limit=0.01, kernel_size=32``
     - Apply contrast-limited adaptive histogram equalisation (CLAHE) in local tiles. Larger clip limits can amplify local noise.

A unit-range input already in [0, 1] passes through unchanged before
filtering. Otherwise, the minimum and maximum of the plane map to zero
and one. This applies to inversion, contrast adjustments, ``denoise_``
operations, Canny, ridge and corner filters, local binary patterns and rank
filters. To preserve a shared
scale, supply a fixed range before those steps. See
`scikit-image exposure <https://scikit-image.org/docs/stable/api/skimage.exposure.html>`_
and `NumPy percentiles <https://numpy.org/doc/stable/reference/generated/numpy.percentile.html>`_.

Background, denoising and sharpening
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 33 24 43

   * - Operation
     - Defaults
     - Interpretation
   * - ``illumination_correction``
     - ``sigma=40, max_gain=3``
     - Divide out a smoothly varying illumination field. The gain limit bounds amplification in dim areas.
   * - ``rolling_ball``
     - ``radius=50``
     - Estimate and subtract a smooth background. The result depends on both intensity scale and spatial radius.
   * - ``white_tophat``
     - ``radius=10``
     - Subtract a morphological opening to isolate bright structures smaller than the disk.
   * - ``black_tophat``
     - ``radius=10``
     - Subtract the input from a morphological closing to highlight small dark structures.
   * - ``gaussian``
     - ``sigma=1``
     - Smooth with a Gaussian whose standard deviation is sigma.
   * - ``median``
     - ``radius=1``
     - Replace values with the median in a disk. This can suppress isolated hot pixels.
   * - ``denoise_bilateral``
     - ``sigma_color=0.05, sigma_spatial=2``
     - Weight neighbours by similarity in intensity and distance.
   * - ``denoise_nl_means``
     - ``h=0.1, patch_size=5, patch_distance=6``
     - Average similar patches. Larger search distances increase computation.
   * - ``denoise_wavelet``
     - ``sigma=0.05``
     - Supply a noise standard deviation on the working intensity scale. Requires PyWavelets.
   * - ``denoise_tv_chambolle``
     - ``weight=0.1``
     - Apply total variation denoising. Larger weights increase smoothing.
   * - ``unsharp_mask``
     - ``radius=1, amount=1``
     - Add a scaled high-frequency residual. Output can exceed the input range.

Inspect background subtraction on the original intensity scale first.
After normalisation, a rolling ball of the same radius can give a different
estimate. See `scikit-image restoration <https://scikit-image.org/docs/stable/api/skimage.restoration.html>`_
for the underlying background estimator and denoising methods.

Spatial frequencies and edges
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Punctate fluorescence, cell boundaries and fibres call for different
filters. For example, if bright puncta are visible against broad,
slowly varying background, a difference of Gaussians can suppress the
background while retaining features at intermediate scales.

.. code-block:: python

   from cytotoxicvision import Pipeline

   puncta = Pipeline().difference_of_gaussians(low_sigma=1, high_sigma=4)
   outlines = Pipeline().normalize().canny(sigma=1.2, low_threshold=0.1,
                                            high_threshold=0.25)
   components = Pipeline().normalize().gabor(frequency=0.125, theta=90, sigma=3)

.. list-table::
   :header-rows: 1
   :widths: 34 25 41

   * - Operation
     - Defaults
     - Interpretation
   * - ``difference_of_gaussians``
     - ``low_sigma=1, high_sigma=4``
     - Subtract the more strongly smoothed image from the less smoothed image. The positive sigmas must increase. The result can be negative.
   * - ``butterworth``
     - ``cutoff_frequency_ratio=0.1, high_pass=False, order=2``
     - Low-pass filtering attenuates fine structure. Set ``high_pass=True`` to attenuate the background instead. Higher order sharpens the transition.
   * - ``gabor``
     - ``frequency=0.15, theta=0, sigma=3``
     - Return the magnitude of the complex filter response at one orientation. Theta is in degrees. Both Gaussian widths use the same sigma, up to 32 pixels.
   * - ``laplace``
     - No parameters
     - Signed second-derivative response. Smooth noisy images first.
   * - ``canny``
     - ``sigma=1, low_threshold=0.1, high_threshold=0.2``
     - Binary edge map with reflected boundaries. The lower and upper thresholds must increase within [0, 1]. Weak edges are kept when connected to strong edges.
   * - ``sobel``, ``scharr``, ``prewitt``, ``farid``
     - No parameters
     - Gradient magnitude. High values indicate abrupt intensity changes.
   * - ``sobel_h``, ``scharr_h``, ``prewitt_h``, ``farid_h``
     - No parameters
     - Directional filters for horizontal edges. The sign depends on the direction of the contrast change.
   * - ``sobel_v``, ``scharr_v``, ``prewitt_v``, ``farid_v``
     - No parameters
     - Directional filters for vertical edges.
   * - ``roberts``, ``roberts_pos_diag``, ``roberts_neg_diag``
     - No parameters
     - Responses from a small diagonal gradient kernel. Choose the magnitude or either diagonal separately.

Both frequency parameters use cycles per pixel in (0, 0.5]. A Gabor
frequency of 0.125 probes a period of eight pixels. Canny uses a unit-range
input. For the conversion rule see :ref:`working-range`. Inspect the edges
of a field for filtering artefacts, particularly after a Fourier filter.
An outline can be discontinuous and does not define an instance mask.

See the `scikit-image filter API <https://scikit-image.org/docs/stable/api/skimage.filters.html>`_
and `Canny parameters <https://scikit-image.org/docs/stable/api/skimage.feature.html#skimage.feature.canny>`_.

Deconvolution and total variation
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The ``denoise_tv_bregman`` operation uses ``weight=5``, ``max_num_iter=100`` and
``isotropic=True`` by default. It applies
split Bregman total variation denoising. Smaller weights give stronger
smoothing. The weight convention differs from ``denoise_tv_chambolle``.
Set ``isotropic=False`` to penalise horizontal and vertical differences
separately. The iteration limit must be a positive integer.

The two deconvolution methods below assume spatially invariant blur.
They use a normalised, circular Gaussian point-spread function (PSF) with
radius equal to three standard deviations rounded up to the next pixel.
Use a positive ``psf_sigma`` of at most 32 pixels and a field at least as
large as the PSF in both dimensions. Both methods require non-negative
input and leave the output unclipped.

.. list-table::
   :header-rows: 1
   :widths: 27 30 43

   * - Operation
     - Defaults
     - Interpretation
   * - ``richardson_lucy``
     - ``psf_sigma=1.5, num_iter=10``
     - Iterative restoration. More iterations can amplify noise. Check faint objects and background in the preview.
   * - ``wiener``
     - ``psf_sigma=1.5, balance=0.1``
     - Wiener–Hunt deconvolution. A larger positive balance increases regularisation. Expect possible negative intensities and boundary artefacts.

A Gaussian PSF is an approximation. For a measured, anisotropic or
three-dimensional PSF, use the upstream
`restoration functions <https://scikit-image.org/docs/stable/api/skimage.restoration.html>`_
directly and retain the calibration with the result. These image operations
cannot recover information lost to saturation.

Connected morphology and reconstruction
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Area and diameter filters remove small structures without requiring them
to fit a disk. ``connectivity=1`` uses four neighbours in the plane.
``connectivity=2`` also includes the four diagonal neighbours. The component
filters need at least three rows and three columns.

.. list-table::
   :header-rows: 1
   :widths: 35 25 40

   * - Operation
     - Defaults
     - Interpretation
   * - ``area_opening``, ``area_closing``
     - ``area_threshold=64, connectivity=1``
     - Suppress bright components or fill dark components below a given area in square pixels.
   * - ``diameter_opening``, ``diameter_closing``
     - ``diameter_threshold=8, connectivity=1``
     - Suppress bright or dark components whose longest bounding-box dimension falls below the threshold. A long, narrow fibre can survive this filter.
   * - ``opening_by_reconstruction``, ``closing_by_reconstruction``
     - ``radius=3``
     - Erode or dilate with a disk, then reconstruct against the original intensity image. The seed determines which structures survive.

For details on the marker and limiting image, see
`morphological reconstruction <https://scikit-image.org/docs/stable/api/skimage.morphology.html#skimage.morphology.reconstruction>`_.

Ridges and feature maps
~~~~~~~~~~~~~~~~~~~~~~~

``frangi``, ``sato``, ``meijering`` and ``hessian`` evaluate a unit-range
image at every integer Gaussian scale from ``min_sigma=1`` through
``max_sigma=4``, inclusive. Use scales from 1 to 32 pixels. The default
``black_ridges=False`` selects bright structures. Set it to true for dark
lines on bright backgrounds. For example, start with a small number of
scales spanning the width of a fluorescent fibre.

.. code-block:: python

   fibres = Pipeline().sato(min_sigma=1, max_sigma=3, black_ridges=False)
   corners = Pipeline().corner_harris(sigma=1.5, k=0.05)
   maxima = Pipeline().normalize().h_maxima(h=0.15)

Frangi and Sato emphasise vessel-like structures. Meijering is a neurite
filter. The upstream hybrid Hessian filter replaces non-positive responses
with one. Inspect the resulting contrast before choosing a threshold.
The ridge maps depend on width, polarity and neighbourhood structure.
They do not report fibre diameters or calibrated probabilities.

.. list-table::
   :header-rows: 1
   :widths: 33 23 44

   * - Operation
     - Defaults
     - Interpretation
   * - ``hessian_matrix_det``
     - ``sigma=2``
     - Compute the determinant of the Hessian using the non-approximate method. The sign distinguishes different types of curvature.
   * - ``shape_index``
     - ``sigma=1``
     - Curvature descriptor on [−1, 1]. Undefined flat regions map to zero, so a zero alone does not identify a saddle.
   * - ``corner_harris``, ``corner_shi_tomasi``
     - ``sigma=1``, plus ``k=0.05`` for Harris
     - Continuous corner responses from local intensity variations in two directions. Sigma sets the neighbourhood scale.
   * - ``corner_moravec``, ``corner_kitchen_rosenfeld``
     - ``window_size=1`` for Moravec only
     - Alternative response maps based on neighbourhood changes or local derivatives.
   * - ``corner_fast``
     - ``n=12, threshold=0.15``
     - Detect contrasting runs on a 16-pixel ring. Use 1–16 consecutive pixels and an intensity threshold in [0, 1].
   * - ``local_binary_pattern``
     - ``points=8, radius=1``
     - Compute uniform texture codes from an 8-bit plane. Use 1–32 samples on a circle. Codes have no fluorescence units.
   * - ``local_maxima``, ``local_minima``
     - ``connectivity=2``
     - Mark every pixel of an extremal plateau. Use connectivity 1 or 2.
   * - ``h_maxima``, ``h_minima``
     - ``h=0.1``
     - Mark maxima or minima of at least the selected prominence in the working intensity units. Use positive h.

Corner methods use unit-range inputs. They return response images on the
original grid. For point coordinates, the scikit-image
`feature API <https://scikit-image.org/docs/stable/api/skimage.feature.html>`_
provides separate peak and corner selection functions.

Local contrast and texture
~~~~~~~~~~~~~~~~~~~~~~~~~~

Rank filters use an 8-bit representation of the unit-range plane and a
disk of radius five pixels by default. Choose a positive integer radius.
This conversion discards intensity precision. Most outputs use 8-bit
grey levels stored as float32. Entropy is in bits. Apply a fixed range
before a rank filter to keep the same input scale across a time series.

.. list-table::
   :header-rows: 1
   :widths: 45 55

   * - Operation
     - Interpretation
   * - ``rank_autolevel``, ``rank_enhance_contrast``, ``rank_equalize``
     - Stretch the local range, move a pixel towards a local extreme or equalise the local histogram.
   * - ``rank_entropy``, ``rank_gradient``
     - Measure local histogram entropy or the difference between maximum and minimum grey levels.
   * - ``rank_mean``, ``rank_geometric_mean``, ``rank_modal``
     - Return the arithmetic mean, geometric mean or most frequent grey level.
   * - ``rank_noise_filter``, ``rank_subtract_mean``
     - Measure local grey-level isolation or encode deviation from the local mean.
   * - ``rank_autolevel_percentile``, ``rank_enhance_contrast_percentile``, ``rank_gradient_percentile``, ``rank_mean_percentile``, ``rank_subtract_mean_percentile``
     - Use local histogram fractions bounded by ``p0=0.05`` and ``p1=0.95``. Require 0 ≤ p0 < p1 ≤ 1.
   * - ``rank_percentile``
     - Select a local quantile, default ``p0=0.5``. The allowed interval is [0, 1).
   * - ``rank_mean_bilateral``
     - Average neighbours within ``s0=10`` grey levels below and ``s1=10`` above the current grey level.

The corresponding
`scikit-image rank functions <https://scikit-image.org/docs/stable/api/skimage.filters.rank.html>`_
use the same operation names without the ``rank_`` prefix. Their percentiles
use fractions, unlike the percentages in ``Pipeline.normalize``.

Thresholds and morphology
~~~~~~~~~~~~~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 33 24 43

   * - Operation
     - Defaults
     - Interpretation
   * - ``threshold_otsu``
     - No parameters
     - Mark pixels above the global Otsu threshold as foreground.
   * - ``threshold_local``
     - ``block_size=35, offset=0``
     - Compare each pixel with a local Gaussian-weighted threshold minus the offset. Choose an odd block size.
   * - ``threshold_multiotsu``
     - ``classes=3``
     - Assign 2 to 5 intensity classes, starting at zero. The image must have enough distinct histogram values.
   * - ``erosion`` and ``dilation``
     - ``radius=1``
     - Take the local minimum or maximum over a disk.
   * - ``opening`` and ``closing``
     - ``radius=1``
     - Remove small bright features or close small dark gaps.
   * - ``remove_small_objects``
     - ``max_size=15``
     - Remove connected foreground components containing at most this many pixels.
   * - ``remove_small_holes``
     - ``max_size=15``
     - Fill connected background components containing at most this many pixels.

   * - ``skeletonize``, ``thin``, ``medial_axis``
     - No parameters
     - Reduce foreground to a thin centreline. Medial axis uses a fixed random seed for ties. Different thinning algorithms can give different branches.
   * - ``convex_hull_object``
     - ``connectivity=2``
     - Fill each connected object's convex hull. Use connectivity 1 or 2. Hulls can overlap and join nearby objects.

The six binary morphology operations require zeros and ones. A multi-Otsu
class image with more than two classes needs an explicit binary selection
before these operations. Thresholds and
intensity classes describe pixel membership. To assign individual cell
IDs, apply a segmentation method after thresholding. For mathematical
details see `scikit-image filters <https://scikit-image.org/docs/stable/api/skimage.filters.html>`_
and `morphology <https://scikit-image.org/docs/stable/api/skimage.morphology.html>`_.

Segmentation API
----------------

.. autofunction:: cytotoxicvision.segmentation.backend_info

.. autofunction:: cytotoxicvision.segmentation.segment

Inspect ``SEGMENTERS`` in ``cytotoxicvision.segmentation`` for supported
parameter names. Select settings on validation data and reserve an
independent test set for comparing the final models. Only load weights
from sources you trust. The first call for a pretrained model may download
weights to the backend's local cache.

Threshold segmentation
~~~~~~~~~~~~~~~~~~~~~~

Use this method when foreground and background differ in intensity. Unlike
a binary preprocessing step, it assigns a separate positive integer to
each connected object. Touching nuclei can share an ID. Inspect the
contours before saving and split merged instances in the mask editor.

.. code-block:: python

   from cytotoxicvision import segment, objects

   labels = segment(processed, method="threshold", algorithm="local_gaussian",
                    block_size=51, offset=0, min_size=30, max_hole_size=8)
   measurements = objects(labels, intensity_image=raw)

**Compare thresholds** displays six alternatives on the same processed
frame. Check the same dim object, neighbouring pair and background patch
in each view. Select a result to apply its algorithm to the current layer.
The Python equivalent for those six predictions is

.. code-block:: python

   predictions = {
       name: segment(processed, method="threshold", algorithm=name)
       for name in ("otsu", "yen", "li", "isodata", "triangle", "mean")
   }

Choose one of 15 values for ``algorithm``. The default is ``"otsu"``.

* ``manual`` keeps intensities strictly above ``value=0.5``. Use the
  intensity units *after* preprocessing. A value of 0.5 means half the
  range on a plane normalised to [0, 1]. It is close to zero on a raw
  16-bit image. Per-frame normalisation can change the corresponding raw
  intensity from one frame to the next.
* ``otsu``, ``mean``, ``yen``, ``li``, ``isodata``, ``triangle`` and
  ``minimum`` each estimate one cutoff per frame. Minimum requires
  two peaks after histogram smoothing and can fail on a single peak.
* ``multiotsu`` partitions 256 intensity bins into ``classes=3`` groups.
  Keep the brightest ``foreground_classes=1`` group by default. Choose
  two to include the intermediate class. Use two to five classes in
  total and leave at least one for the background.
* ``local_gaussian``, ``local_mean`` and ``local_median`` estimate a
  cutoff around each pixel. Set an odd ``block_size=35`` of at least
  three pixels. Start wider than a nucleus so each window samples some
  background. Increasing ``offset=0.0`` lowers the local cutoff, admitting
  more faint pixels and potentially more noise.
* ``niblack`` and ``sauvola`` use local variation in the same window.
  Niblack subtracts ``k=0.2`` times the local standard deviation from
  the local mean. Sauvola scales the mean according to the ratio of
  that deviation to ``r``. The default ``r=0`` selects half the observed
  intensity range. A positive value fixes the scale across frames.
* ``hysteresis`` starts with pixels above ``high=0.5`` and includes
  connected pixels above ``low=0.25``. Lowering the low cutoff can
  recover a weak rim or connect two distinct nuclei.

Use ``invert=True`` for dark objects. Manual mode then selects pixels
below the cutoff. Hysteresis starts below the lower cutoff and grows
below the higher one. Automatic methods reverse the intensity scale.
The default ``connectivity=1`` connects four neighbours. Set it to 2
to include diagonal neighbours. Set ``max_hole_size`` to fill enclosed
background regions up to that area in pixels (zero disables filling).
Set ``clear_border=True`` to exclude objects cut by the frame edge.
Objects smaller than ``min_size=15`` pixels are discarded. These choices
affect counts even when the threshold stays fixed. See the
`thresholding guide <https://scikit-image.org/docs/stable/auto_examples/applications/plot_thresholding_guide.html>`_.

Watershed
~~~~~~~~~

.. code-block:: python

   masks = segment(processed, method="watershed", threshold="otsu",
                   min_distance=5, min_size=15, invert=False)

The default foreground contains pixels brighter than the Otsu threshold.
A numeric threshold uses the processed plane's intensity units. Set
``invert=True`` to select dark objects. For a binary input, use
``threshold=0.5``. The algorithm identifies local maxima in the foreground
distance transform with
`peak_local_max <https://scikit-image.org/docs/stable/api/skimage.feature.html#skimage.feature.peak_local_max>`_
and uses them as markers for
`watershed <https://scikit-image.org/docs/stable/api/skimage.segmentation.html#skimage.segmentation.watershed>`_.
If two touching cells merge, try decreasing ``min_distance``. Excess markers
can split a cell. ``min_size`` filters small components before flooding and
small instances afterwards. This CPU method needs no learned weights.

Cellpose-SAM
~~~~~~~~~~~~

.. code-block:: python

   cells = segment(raw, method="cellpose", model="cpsam", device="auto",
                   diameter=0, flow_threshold=0.4, cellprob_threshold=0,
                   min_size=15, normalize=True)

Install ``cytotoxicvision[cellpose]``. The default ``cpsam`` identifies the
original Cellpose-SAM weights. Use a name reported by the installed
Cellpose 4 backend or the path of a trusted checkpoint. Newer releases may
also offer ``cpsam_v2``. DINO models require compatible upstream dependencies.
The installed version checks model names at load time. See the
`CellposeModel.eval reference <https://cellpose.readthedocs.io/en/latest/api.html#cellpose.models.CellposeModel.eval>`_
for the underlying predictor. CytotoxicVision passes one image channel
and keeps the integer mask returned by the model. For flow fields or
other model outputs, use the upstream API directly.

* ``diameter`` is the expected diameter in pixels. Zero leaves the image
  at its native scale. A positive value requests Cellpose rescaling.
* ``flow_threshold`` controls rejection of masks whose reconstructed flow
  disagrees with the predicted flow. Smaller positive values are stricter.
* ``cellprob_threshold`` is a score cutoff. Lower values can include faint
  cells and more background pixels.
* ``min_size`` sets the minimum instance area in pixels.
* ``normalize=True`` requests Cellpose's own normalisation. Disable this
  when a calibrated input scale must reach the model unchanged, and use
  the same convention for training and inference.
* ``max_size_fraction=0.4`` excludes masks covering more than 40% of
  the frame. Raise it for tightly cropped images of large cells.
* ``batch_size=8`` controls how many tiles the model processes together.
  Reduce it if prediction runs out of memory. ``tile_overlap=0.1`` shares
  10% of adjacent tiles. Increasing overlap costs more computation but
  can reduce seams. The accepted range is 0.05 to 0.5.
* ``niter=0`` lets Cellpose choose how long to follow the predicted
  flow. Too few iterations can leave parts of one cell in separate masks.
* ``resample=True`` uses the original image resolution for the flow
  dynamics. ``augment=True`` adds flipped tiles at inference, increasing
  computation. Augmentation is off by default.

Use ``device="cpu"`` for a reproducible device choice on machines without
an accelerator. Explicit CUDA or MPS requests fail if PyTorch cannot
access that device.

.. autofunction:: cytotoxicvision.segmentation.load_cellpose

.. autofunction:: cytotoxicvision.segmentation.clear_model_cache

StarDist
~~~~~~~~

.. code-block:: python

   nuclei = segment(raw, method="stardist", model="2D_versatile_fluo",
                    prob_thresh=0.5, nms_thresh=0.4, normalize=True)

Install ``cytotoxicvision[stardist]``. Choose ``2D_versatile_fluo`` or
``2D_paper_dsb2018`` for single-channel fluorescence nuclei, or supply the
directory of a compatible StarDist2D model containing ``config.json`` and
trained ``.h5`` weights. The RGB histology model requires a different
input layout. TensorFlow selects the device.

The probability threshold filters candidate centres. Non-maximum
suppression removes redundant overlapping polygons. Lowering
``nms_thresh`` suppresses more overlaps. Both thresholds range from zero
to one. CytotoxicVision passes these defaults explicitly even when a
checkpoint contains its own optimised thresholds. Set them to the values
validated for your model. ``normalize=True`` maps the 1st and 99.8th
percentiles to zero and one before prediction. See the
`StarDist FAQ <https://stardist.net/faq/>`_ and
`StarDist pretrained models <https://github.com/stardist/stardist#pretrained-models>`_.
The wrapper calls ``StarDist2D.predict_instances`` and returns its integer
labels. The polygon coordinates and confidence scores remain available
through the upstream model API.

Use ``scale=1.0`` to retain the native input size. Larger values enlarge
nuclei for prediction. The output labels still align with the input.
Increase ``tiles_y=1`` or ``tiles_x=1`` to divide large images along
the row or column axis and reduce peak memory use. With ``sparse=True``,
StarDist retains selected candidate locations during prediction. Dense
prediction can use substantially more memory.

Quality control
---------------

.. autofunction:: cytotoxicvision.segmentation.quality

.. autofunction:: cytotoxicvision.segmentation.objects

``quality`` reports ``count``, ``coverage``, ``mean_area``,
``mean_diameter`` and ``border_count``. Empty frames return zeros.
``objects`` returns one record per positive ID. Disconnected regions with a
shared ID count as one instance. ``area`` is in square pixels. ``diameter``
is the diameter of a circle with that area. ``border`` is true when any
pixel of the instance touches an image edge. The shape measurements use
`region properties <https://scikit-image.org/docs/stable/api/skimage.measure.html#skimage.measure.regionprops>`_.

Pass ``intensity_image=raw`` to ``objects`` to report mean, minimum,
maximum and standard deviation of the original signal within each ID.
Use a finite plane on the same pixel grid as the labels. This option
also reports centroid coordinates in pixels, axis lengths, perimeter,
solidity, extent and Euler number. Measurements use the intensities of
the supplied plane. A contrast-enhanced preview can change their values.

For area :math:`A` and estimated perimeter :math:`P`, circularity is
:math:`4\pi A/P^2`. Digital perimeter estimates can give values above one,
especially for small objects. Compare counts and shapes across frames to
find images worth reviewing. Accuracy estimates require independent
reference annotations.

