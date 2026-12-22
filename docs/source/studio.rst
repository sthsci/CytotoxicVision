Segment and review HeLa nuclei
==============================

Start with one movie and eight frames. You will compare six thresholds
on the same image, check whether they separate adjacent nuclei and correct
the result in the mask editor. This exercise runs on a CPU without model
weights. You can also :doc:`open your own images <import>` and skip the
download.

.. _ctc-source:

About the movies
----------------

The MitoCheck Consortium recorded two sequences of HeLa cells expressing
H2B–GFP. The fluorescence marks nuclei. Each pixel spans 0.645 µm and
consecutive frames are 30 minutes apart. Both recordings come from the
**Fluo-N2DL-HeLa** training set in the
`Cell Tracking Challenge (CTC) catalogue <https://celltrackingchallenge.net/2d-datasets/>`_.

Read the `CTC conditions of use <https://celltrackingchallenge.net/datasets/>`_
before downloading. The images and annotations have their own terms. Do
not redistribute them or subsets of them. For public scientific use outside
the challenge, obtain permission from the organisers. Commercial use also
requires permission from the data providers. Publications should acknowledge
the Cell Tracking Challenge and cite
`Maška et al., Nature Methods (2023) <https://doi.org/10.1038/s41592-023-01879-y>`_.

Open the tutorial
-----------------

* **On a Mac**, open CytotoxicVision and choose **Try demo**. The tutorial
  opens inside the app. See :doc:`docker` for installation.
* **With Docker Compose**, run ``docker compose up --build`` from this checkout
  without setting a source directory. Open the private local link from
  the terminal.
* **For Python**, activate a Python 3.11 or newer environment. Install
  from the 2.1 checkout, then start the tutorial in a private working folder.

.. code-block:: console

   python -m pip install -e ".[desktop,processing]"

.. code-block:: console

   cytotoxicvision studio --demo raw

Use a dedicated, empty or new folder for ``raw``. The command keeps
analysis in a sibling directory named ``raw-analysis``. Repeat the same
command to resume. For a local browser session, install the processing
extra and run ``cytotoxicvision studio --demo raw --browser``. Keep the
terminal open until you finish, then stop the server with Ctrl+C.

Inspect the recordings
----------------------

#. In **Experiment**, expand **Data source and conditions of use**. Choose
   **Download movies · 182 MB** to fetch the official archive. Allow 1 GB
   of free space plus room for your runs. The app stacks the original
   16-bit frames in time order and leaves out the reference annotations.
   Once the movies are ready you can reopen them offline.
#. Select **01.ome.tif** in the catalogue. Press **Play** or drag the
   timeline. Find a dim nucleus, a pair of touching nuclei and a patch
   of empty background. These regions reveal different kinds of error.
#. Click **02.ome.tif** to inspect the second recording. Select the first
   movie again and choose **Try nuclear segmentation**. The app opens
   **Process & segment** with percentile normalisation, Otsu thresholding
   and **Batch frames** set to ``0:8``. This selects indices 0 through 7.
   At 30 minutes per frame, frame 7 is 3 hours 30 minutes after frame 0.

Compare thresholds
------------------

#. Set **Frame** to 0 and select **Test segmentation**. Zoom in on the
   regions you chose. In the first movie, inspect the faint nuclei near
   the upper left and the closely spaced nuclei on the right. Check
   whether each visible nucleus has its own orange outline. A single
   outline around a pair counts them as one object.
#. Choose **Compare thresholds**. Otsu, Yen, Li, ISODATA, Triangle and
   Mean use the same processed frame, foreground polarity and cleanup
   settings. Select an image to test that method at full resolution.
   Check for missed dim nuclei, background specks and merged neighbours.
   A higher object count alone gives no evidence of better segmentation.
#. Turn on **Guidance** for an explanation of each parameter. Enable
   **Live preview**, choose **Manual** and increase the cutoff in small
   steps. Check which nuclei disappear first. The cutoff applies after
   normalisation. Return to your preferred method before running the batch.
#. Move **Frame** to 7 and repeat the check. If the background connects
   adjacent objects, try another threshold. If touching nuclei remain
   joined, test **Watershed** or a fluorescence model in **StarDist**.
   StarDist needs its optional backend and pretrained weights.
#. Select **Segment & edit masks**. The batch uses the chosen settings
   across the selected frames. Automatic methods estimate the threshold
   for each frame. A manual cutoff stays fixed in processed intensity units.
   The editor opens the new project and retains the starting labels.

Review a frame
--------------

#. Select a joined pair and use **Split · pencil** to draw a line across
   the join. To add a missed nucleus, use **Draw contour**, follow its
   boundary and press Enter. Hold **Option** on Mac or **Alt** elsewhere
   to check the fluorescence underneath the mask.
#. Enter your reviewer name. Set **Frame/channel review** to **Looks
   correct** after checking an unchanged prediction, or **Corrected**
   after completing edits. Choose **Needs correction** if errors remain.
   Select **Save changes**. Repeat for each frame you review.
#. Choose **Review runs** to return to **Mask editor**. **Edit masks**
   reopens saved work. **Quality** summarises the initial predictions.
   To save the edited labels as TIFFs, choose **Export corrected masks**
   inside the editor. This export also includes unreviewed frames.
#. Repeat the exercise for **02.ome.tif** if you want to practise
   :doc:`curating training examples <learning>`. Use the same layer name
   in both projects. Choose **Group by** ``file`` to keep each recording
   intact. These are two movies of the same cell line. One file can
   supply training images and the other validation images. Neither is an
   independent test set. A held-out comparison needs another group.

The labels identify nuclei within one frame. Their numbers can change
between frames. See :doc:`editor` for correction tools and
:doc:`workflow` for the Python equivalent of this exercise.

Practise local thresholding
---------------------------

Return to the first movie and choose **Try nuclear segmentation** for
a fresh preview. Keep percentile normalisation as the only step. For this
exercise, leave **Live preview** off until you have set the window and
area. No new run is needed.

#. Choose **Local · Gaussian** under **Threshold rule**. Set **Window
   width** to 81 pixels and **Minimum area** to 100 square pixels.
   With **Local offset** set to zero, click **Test segmentation**. Inspect
   a dark patch. Local fluctuations can produce many small outlines
   because the cutoff follows the background.
#. Set **Local offset** to ``-0.03`` and repeat. The software subtracts
   the offset from the weighted mean, so this negative value raises the
   cutoff by 0.03 on the normalised scale. Compare the background and
   the faint nuclei on the same patch. For raw 16-bit images, choose
   an offset in raw intensity units instead.
#. Enable **Live preview**. Try ``-0.05`` and check for nuclei whose
   outlines now fall inside the fluorescent boundary. Repeat on frame 7.
   If a small nucleus disappears entirely, reduce **Minimum area**
   while keeping the offset fixed. This distinguishes area filtering
   from a change in the intensity cutoff.

These values illustrate how the controls interact. Check the contours
on both movies before saving a preset. To resume the previous exercise,
open its saved run under **Mask editor**.

Use your own experiment
-----------------------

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
     - scikit-image, thresholding, watershed, object measurements and wavelet denoising.
   * - cellpose
     - Cellpose 4, processing, training and loss plots. PyTorch determines accelerator support.
   * - stardist
     - StarDist 2D, processing and TensorFlow. Install compatible TensorFlow and NumPy versions for the platform.
   * - all
     - Desktop, readers, processing and both neural backends. Use individual extras if one backend lacks a compatible wheel.
   * - notebook, napari
     - Jupyter tools and the optional napari launcher, respectively.

To add both neural segmentation engines from the 2.1 checkout, run
``python -m pip install -e ".[cellpose,stardist]"``.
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
