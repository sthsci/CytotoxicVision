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

Parameters below are CytotoxicVision defaults. Spatial sizes are pixels.
Provide whole numbers for integer defaults. The recipe rejects unknown
names, unexpected parameters, non-finite values and invalid ranges.
All operations return float32 planes, including binary and class images.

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

When the input lies outside [0, 1], contrast adjustments and denoisers
first map its minimum and maximum to this interval. To preserve a shared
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

Both cleanup operations require values of zero and one. Thresholds and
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

For area :math:`A` and estimated perimeter :math:`P`, circularity is
:math:`4\pi A/P^2`. Digital perimeter estimates can give values above one,
especially for small objects. Compare counts and shapes across frames to
find images worth reviewing. Accuracy estimates require independent
reference annotations.

