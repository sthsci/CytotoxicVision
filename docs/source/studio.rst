Work with your own experiment
===============================

For the two-population workflow, follow :doc:`pipelines`. The
:doc:`NK cell tutorial <demo>` covers the preserved mask-editing exercise.
The same controls work with your own acquisitions. See :doc:`docker` for the
Mac launcher and Docker setup.

Choose an installation
------------------------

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
     - scikit-image, thresholding, watershed, object measurements, wavelet denoising and FFmpeg for the NK cell demo.
   * - cellpose
     - Cellpose 4, processing, training and loss plots. PyTorch determines accelerator support.
   * - stardist
     - StarDist 2D, processing and TensorFlow. Install compatible TensorFlow and NumPy versions for the platform.
   * - tracking
     - BayesianTracker (btrack), Trackpy and supporting analysis dependencies. TrackMate requires a separate Fiji/Java installation.
   * - ultrack
     - Ultrack candidate construction, linking and global optimisation. Use the isolated worker when dependency versions conflict.
   * - all
     - Desktop, readers, processing, neural segmentation and tracking extras. DINO still requires its separate source installation; see :doc:`docker`. Isolated workers remain available for conflicting optional dependencies.
   * - notebook, napari
     - Jupyter tools and the optional napari launcher, respectively.

To add both neural segmentation engines to the Python app, run
``python -m pip install ".[desktop,cellpose,stardist]"`` from the project root.
Open **Models** and select **Test model**. The worker reports the exact
Cellpose checkpoint, package and device. ``cpsam``, ``cpsam_v2``, ``cpdino`` and
``cpdino-vitb`` are separate choices; availability depends on the installed
Cellpose and DINO dependencies. Install the pinned DINO source and its declared
dependencies as described in :doc:`docker`. A successful test of one checkpoint
does not test the others. An installed package may still need
to download weights on first use. Only load checkpoints from trusted sources.
For GPU installation consult the
`PyTorch installer <https://pytorch.org/get-started/locally/>`_ or
`TensorFlow guide <https://www.tensorflow.org/install/pip>`_.

Select a field
~~~~~~~~~~~~~~~~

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
~~~~~~~~~~~~~~~~~~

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
~~~~~~~~~~~~~~~~~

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


Continue through tracking and interactions
--------------------------------------------

To coordinate selected movies, use **Complete workflow** in **Segmentation**.
Assign candidates to A and B, choose the route, stopping stage and stage-specific
execution profiles, then preview and start the run. Per-movie review buttons
and explicit **Approve masks and continue** or **Approve tracks and continue**
release eligible work. A completed computation can still require annotation.
See :ref:`complete-workflow` for the control sequence and recovery behaviour.

Open **Tracking** and choose the saved field. Enter a reviewer name. Under
**Populations and workflow**, name A and B, map their primary mask layers, and
choose optional raw contact fluorescence and reporter channels independently.
A candidate belongs to one population. It is an alternative segmentation, not
another cell type. Save these settings before running a stage.

**1 · Review masks first** freezes saved, approved masks. **Approve and track**
runs the selected tracker against those detections and rejects a changed
approved mask. **2 · Combine masks with Ultrack** takes the checked candidates
for each population through a joint solve. Duplicate content is recorded and
excluded from repeated weighting. Original candidates remain available.

Select a cell in the image, list or timeline. Use the frame slider, arrow keys,
playback, zoom, channel selector and display limits to inspect its trajectory.
Display controls do not alter quantitative intensities. Track corrections save
new revisions. **Revision history** can restore an earlier state as a new
revision, preserving the later history. A stale source or concurrent save must
be reloaded before continuing.

Under **Selected boundaries and rerun comparison**, open **Review selected
boundaries** to edit the selected masks using the existing editor. Save the
changed planes, then **Rerun corrected masks for comparison** and inspect the
comparison before **Adopt compared result**. The rerun covers the full field
and both populations. Corrected pixels and deleted regions stay fixed; accepted
identities are retained for surviving detections. New detections remain separate
until their associations are reviewed. The full procedure is in :doc:`pipelines`.

Choose **Approve tracks**, then **Interactions**. Configure the contact evidence
and assay settings, select **Detect contacts**, and review every proposed episode
for a cell before **Complete selected cell review**. Multiple concurrent partners
remain separate episodes. Optional death observations, outcome decisions and
attribution are distinct records. See :doc:`interactions` for their definitions.

**Export reviewed results** writes a new folder with masks, track labels,
measurement tables, histories and checksums. Uncheck **Reviewed records only**
for a diagnostic export containing proposals and unresolved reviews. A changed
source mask or identity invalidates downstream work before export.

For another machine, open **Execution profiles and jobs**. **Preview stage**
shows validated inputs, resources, scripts and transfer destinations. **Start
analysis** submits ready work. Use **Collect and compare** and **Adopt checked
result** after completion. Jobs stop at a review boundary rather than holding a
compute allocation while a person annotates. See :doc:`execution` for recovery,
worker installation and the distinction between simulated and live checks.

Troubleshooting
-----------------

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
