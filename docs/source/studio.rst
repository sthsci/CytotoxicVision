Work with your own experiment
=============================

For a guided first run, follow the :doc:`NK-cell time-lapse tutorial <demo>`.
The same controls work with your own acquisitions. See :doc:`docker` for the
Mac launcher and Docker setup.

Choose an installation
----------------------

In the Mac project chooser, select **Open experiment**. For the native
Python desktop folder picker, run ``cytotoxicvision studio`` without a
directory. See :doc:`import` for folder labels, metadata and supported
formats. Choose extras to match your data and analysis.

.. list-table:: Optional features
   :header-rows: 1
   :widths: 20 80

   * - Extra
     - What it adds
   * - desktop
     - A PyQt6 window with an embedded browser and native file dialogs.
   * - io
     - ND2, CZI, PNG, JPEG and additional compressed TIFF codecs. See :doc:`import` for restrictions.
   * - processing
     - scikit-image, thresholding, watershed, object measurements, wavelet denoising and FFmpeg for the NK-cell demo.
   * - cellpose
     - Cellpose 4, processing, training and loss plots. PyTorch determines accelerator support.
   * - stardist
     - StarDist 2D, processing and TensorFlow. Install compatible TensorFlow and NumPy versions for the platform.
   * - all
     - Desktop, readers, processing and both neural backends. Use individual extras if one backend lacks a compatible wheel.
   * - notebook, napari
     - Jupyter tools and the optional napari launcher, respectively.

To add both neural segmentation engines to the Python app, run
``python -m pip install ".[desktop,cellpose,stardist]"`` from the project root.
Open **Models** and select **Test model**. An installed package may still need
to download weights on first use. Only load checkpoints from trusted sources.
For GPU installation consult the
`PyTorch installer <https://pytorch.org/get-started/locally/>`_ or
`TensorFlow guide <https://www.tensorflow.org/install/pip>`_.

Select a field
~~~~~~~~~~~~~~

#. In **Experiment**, select a filename to inspect its first image,
   channel names, pixel size and acquisition metadata. Each row represents
   one series. **T × C × Z** reports time points, channels and optical sections.
#. Filter by experimental group and choose **Select visible**. Selections
   persist when filtering. Use **Clear** before selecting a different
   subset. **Check duplicates** compares file contents.
#. Choose **Process selection**. Pick a representative **Preview field**
   and the **Source channel** that shows the target structures. Leave
   **Batch frames** empty for every time point or enter ``0:4:2`` for
   frames 0 and 2.
#. Give the mask layer a descriptive name, such as **Nuclei**. If the
   acquisition contains a Z stack, choose a plane or projection. A projection
   can superimpose cells at different depths. Inspect it before continuing.

Preview a recipe
~~~~~~~~~~~~~~~~

If one side of the field looks dimmer, choose **Even illumination**.
The software estimates spatial shading and then rescales the corrected
plane using percentiles. The Gaussian width should exceed the diameter
of a cell and remain smaller than the scale of the shading. Dense cell
clusters can distort the estimate. Inspect both sides of the field and
reduce the maximum gain if noise increases. Bright pixels clipped during
acquisition cannot be recovered.

Use **Local contrast** for local histogram equalisation (CLAHE). It can
also amplify noise. Each quick choice replaces the current steps after
confirmation. To combine operations, use **Find a filter**, select an
operation and choose **+ Add**. Turn on **Guidance** to see how its
parameters affect the image. See :doc:`processing` for the Python names,
parameter units and limitations.
The example below starts with an empty recipe.

#. Under **Preprocessing**, add **Percentile normalisation** and then **Gaussian**.
   Start with the supplied percentile limits and a Gaussian sigma of one pixel.
   Use the arrows to change the order. Remove a step with the × button.
#. Select **Preview images**. Check the raw and processed histograms. Both
   panels use their own display range. Zoom and drag to compare the same
   spatial region. Adjust parameters and repeat at the beginning and end
   of the movie.
#. For a time series, **Selected series** estimates one range from the
   chosen frames. For calibrated data use **Fixed range** with **Each frame**
   and enter the same bounds for every field. Independent normalisation can
   conceal bleaching or changes in fluorescence. Use the original pixels
   for quantitative intensity measurements.
#. Select **Watershed**, then **Test segmentation**. Check the contours and
   open **Object measurements**. Increase the minimum peak distance if a
   smooth single object breaks into multiple instances. Check crowded regions
   again because a larger distance can also merge neighbours.
#. Optional steps include **Add layer** to segment another channel,
   **Manual annotation** to annotate from scratch, and **Save preset** to store
   layer settings together. A preset records channel indices. Check them when
   reusing it on a different acquisition.

Run and inspect
~~~~~~~~~~~~~~~

**Segment & edit masks** processes the selected fields and opens the first
result in the original editor. **Edit masks** beside an existing field opens
its latest run. In **Current field**, **Annotate from scratch** opens Process
with empty labels, and **Import existing masks** accepts a separate label
TIFF in the same experiment. See :ref:`import-label-tiff` for the expected
dimensions.

**Run selection** writes one project per field in the workspace. Each repeat
creates another run. Cancel stops at a safe processing boundary. A model
may finish its current call before stopping. Completed fields remain available.
Use **Refresh** to see partial results after an interruption.

In **Mask editor**, select **Quality** to inspect counts, area, coverage, equivalent
diameter and border contacts over time. The plots describe the starting
predictions. A change in count can reflect cell movement, cell death or a
segmentation error. Inspect the underlying frames before drawing conclusions.

Choose **Edit masks**. Enter a reviewer name, inspect the prediction, correct
any mistakes and save each layer and time point. Return with **Review runs**.
See :doc:`editor` for correction and export. To retrain a model, select
the reviewed runs and follow :doc:`learning`.

Troubleshooting
---------------

* **No readable fields.** Inspect the error row and install the required
  reader in the same Python environment. After installing, restart and
  rescan. Use an axes override only if you know what each dimension represents.
* **A method cannot load.** Try watershed to check the reader independently.
  For Cellpose, try CPU and verify that the checkpoint path exists.
* **Different channel order.** Split acquisitions by channel layout and
  confirm the channel for each preset.
* **Source changed.** Reopen the original acquisition and check its identity.
  Rescan once you are sure the new data belong in the catalogue.
* **Storage pressure.** Test a short time range first. Each review project
  stores a self-contained copy of its selected pixels and labels. Training
  checkpoints can occupy several gigabytes each.
