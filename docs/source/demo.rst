Segment and review HeLa nuclei
==============================

.. raw:: html

   <link rel="stylesheet" href="_static/demo.css">
   <script defer src="_static/demo.js"></script>
   <div id="cv-guide">
     <div class="cv-kicker">CytotoxicVision 2.1 &nbsp; / &nbsp; Cell Tracking Challenge</div>
     <strong>From eight frames to an editable mask stack</strong>
     <p>Fluo-N2DL-HeLa &nbsp; · &nbsp; H2B–GFP &nbsp; · &nbsp; 30 min per frame</p>
     <div class="cv-meter" hidden><progress max="5" value="0" aria-label="Tutorial progress"></progress><output aria-live="polite"></output></div>
   </div>

Can you recover a faint nucleus without turning background noise into
extra objects? Open the first recording in CytotoxicVision and keep this
page beside the app. You will compare six thresholds, correct outlines
and export integer labels. This exercise runs on a CPU without model weights.

.. _demo-launch:

1. Open the demo
----------------

Choose one route. If the movies already appear in **Experiment**, skip
straight to :ref:`demo-inspect`.

* **Mac app.** Double-click ``CytotoxicVision.app`` in ``local-data`` and
  choose **Try demo**. For the first installation, follow :doc:`docker`.
* **Docker Compose.** Extract the
  `release ZIP <https://github.com/sthsci/CytotoxicVision/archive/refs/tags/v2.1.0.zip>`_.
  Run ``docker compose up --build`` in the folder containing ``compose.yaml``
  without setting ``CV_DATA``. Open the private link printed in the terminal.
* **Python desktop.** In an environment with Python 3.11 or newer, use the
  following commands in a private working directory. Choose a new name
  if you already have a folder named ``raw``.

.. code-block:: console

   python -m pip install "cytotoxicvision[desktop,processing]==2.1.0"
   cytotoxicvision studio --demo raw

Read the :ref:`dataset conditions <ctc-source>`. In **Experiment**, open
**Data source and conditions of use**, then click **Download movies · 182 MB**.
Allow 1 GB of free space plus room for your runs. The app downloads the
archive from the Cell Tracking Challenge and stacks the original 16-bit
frames locally. The challenge reference annotations are omitted.

**Check your catalogue.** You should see ``01.ome.tif`` and ``02.ome.tif``.
Each contains 92 frames and one fluorescence channel. Reopening the same
demo reuses these files.

.. _demo-inspect:

2. Choose eight frames
----------------------

#. Click the **filename** ``01.ome.tif``. The checkbox selects a movie
   for batch processing. The filename changes the movie you see.
#. Press **Play**. Drag the timeline back to frame 0. Find a faint nucleus
   near the upper left, two close neighbours on the right and a dark patch
   of background. Keep these three regions in mind when comparing outlines.
#. Click **Try nuclear segmentation**. In **Process & segment**, check
   that the layer is **Nuclei**, the channel is **H2B-GFP** and **Batch
   frames** reads ``0:8``. The app previews frame 0 with Otsu thresholding.

.. raw:: html

   <div id="cv-range" hidden>
     <label for="cv-stop">Practise setting the batch range</label>
     <output for="cv-stop" id="cv-selection"></output>
     <input id="cv-stop" type="range" min="1" max="8" value="8" step="1">
     <div id="cv-frames" aria-hidden="true"></div>
     <output for="cv-stop" id="cv-elapsed" aria-live="polite"></output>
   </div>

The stop index is excluded. The range ``0:8`` includes frames 0 through 7.
Seven 30-minute intervals separate the first and last images, so the elapsed
time is 3 hours 30 minutes. The practice slider on the website illustrates the range.
Change **Batch frames** in the app to change the actual run.

.. _demo-compare:

3. Compare the outlines
-----------------------

The preset maps the 1st and 99.8th intensity percentiles to 0 and 1 for
each frame. This makes the nuclei easier to see. Use the original channel
to measure fluorescence, since the display scale can change over time.

#. Click **Compare thresholds**. Otsu, Yen, Li, ISODATA, Triangle and Mean
   use the same processed pixels and cleanup settings. Click a thumbnail
   for a larger preview. Use **Zoom** and drag to compare matching regions.
#. Look for one orange outline per visible nucleus. Hold the preprocessing
   settings fixed as you switch methods. An increase in object count can
   mean that dim nuclei reappeared or that noise crossed the threshold.
#. Under **Threshold rule**, try **Manual cutoff**. With **Live preview**
   on, raise **Intensity cutoff** in small steps. Observe which outlines
   shrink first. The value refers to the processed image. The separate
   **Manual annotation** method starts with empty masks.
#. Return to your preferred rule. Set **Frame** to 7 and inspect the same
   regions again. Click **Test segmentation** if live preview is off.

.. raw:: html

   <div class="cv-trouble">
     <strong>What do you see?</strong>
     <details><summary>A faint nucleus has no outline</summary>
       <p>Compare Li with Otsu on the same frame. With Manual cutoff, lower the cutoff slightly. Look at the background again before accepting the extra outlines.</p></details>
     <details><summary>Two nuclei share one outline</summary>
       <p>Try Watershed and reduce Peak distance in small steps. Check whether single nuclei now split in two. For an isolated error, use Split · pencil in the editor.</p></details>
     <details><summary>The background fills with specks</summary>
       <p>Raise Minimum area and check the smallest visible nucleus. For uneven illumination, try the <a href="#demo-local">local threshold exercise</a> below.</p></details>
     <details><summary>One side of the field is dimmer</summary>
       <p>Save your preset first. Even illumination replaces the preprocessing steps. Choose a field width larger than a nucleus, then inspect both sides. Reduce Max gain if dark areas become noisy.</p></details>
   </div>

For neural segmentation, turn off **Live preview** first. Open **Models**
and use **Test model** to check the installation. First use can download
weights. See :doc:`processing` for the differences between the predictors.

.. _demo-review:

4. Correct a frame
------------------

Click **Segment & edit masks** once. The app creates a new run and opens
the original mask editor. If you already have a saved run, use **Mask
editor → Edit masks** instead. Hold **Option** on Mac or **Alt** elsewhere
to inspect the fluorescence without the overlay.

.. list-table::
   :header-rows: 1
   :widths: 30 70
   :class: cv-keys

   * - Visible error
     - Action in the editor
   * - Two nuclei share one label
     - Press :kbd:`1`, select the joined mask, then press :kbd:`7` for
       **Split · pencil**. Drag across the join from background to
       background. Release and check that you can select each half separately.
   * - A nucleus is missing
     - Press :kbd:`5` for **Draw contour**. Click around the boundary
       and press :kbd:`Enter`, or drag a closed outline and release.
   * - One nucleus has two labels
     - Press :kbd:`8` for **Merge**, click both fragments and press
       :kbd:`Enter`. Click the background to clear the selection.

Toggle **Show starting masks** to compare your edits with the initial
prediction. Switch it off to continue editing. Enter **Your name**, then
choose **Looks correct** for an unchanged prediction you have checked,
**Corrected** for a completed edit or **Needs correction** if work remains.
Use **Save changes** before moving to another frame. A good prediction
can be approved without drawing anything.

.. _demo-export:

5. Export and resume
--------------------

#. In the editor, click **Export corrected masks**. Keep
   ``masks_corrected.tif``, ``manifest.json``, ``edit_history.json`` and the
   correction log together. The TIFF contains all eight frames, including
   any you have yet to review. Zero is background. Positive integers label
   nuclei within a frame. Their values do not track cells across time.
#. Choose **Review runs**. If you approved one frame in the single layer
   and left no unresolved flags, the run shows **1 / 8** approved. Reopen
   it with **Edit masks** and check your saved frame.
#. To resume later, use **Try demo** or repeat the launch command with the
   same folder. Open **Mask editor**, match the field and creation time,
   then choose **Edit masks**. Starting another segmentation creates a
   separate run. In Python, results are in the sibling ``raw-analysis``
   directory. On the Mac launcher, use **Show output**.

To practise :doc:`training <learning>`, repeat the review on ``02.ome.tif``
and group by ``file``. One movie can supply training images and the other
validation images. An independent test needs another group.

.. _demo-local:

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

Compare the same regions on the second movie before saving a preset.
To return to your edits, open **Mask editor** and select the saved run.

Continue in Python
------------------

The `example notebook <https://github.com/sthsci/CytotoxicVision/blob/main/notebooks/experiment.ipynb>`_
plots all six threshold overlays from the original movie on your computer.
Set ``root`` to the directory containing ``Fluo-N2DL-HeLa``. If you use the
Docker demo, set ``workspace`` to a new Python analysis directory so the
two sessions keep separate paths. See :doc:`api` for the same steps in a script.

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
