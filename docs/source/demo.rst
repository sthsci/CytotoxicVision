Review target cells in NK cell movies
=====================================

.. raw:: html

   <link rel="stylesheet" href="_static/demo.css">
   <script defer src="_static/nk-demo.js"></script>
   <div id="cv-guide">
     <div class="cv-kicker">CytotoxicVision 2.1.1 &nbsp; / &nbsp; NK cell tutorial</div>
     <strong>When does one target become several masks?</strong>
     <p>CHP134 and K562 &nbsp; · &nbsp; Calcein-labelled targets &nbsp; · &nbsp; CC BY 4.0</p>
     <div class="cv-meter" hidden><progress max="5" value="0" aria-label="Tutorial progress"></progress><output aria-live="polite"></output></div>
   </div>

Natural killer (NK) cells interact with green, calcein-labelled targets
in these movies. One target can break into several fluorescent fragments.
A segmentation algorithm may count each fragment as a separate object.
In this exercise you will compare six thresholds, review touching targets
and export eight frames of masks. You only need a CPU.

.. _screen-recording:

Watch a mask correction
-----------------------

.. raw:: html

   <video controls playsinline preload="metadata" width="1600" height="900" style="display:block;width:100%;height:auto;background:#102944;border-radius:8px" aria-label="Screen recording of a mask correction in CytotoxicVision, with captions" src="https://sthsci.github.io/CytotoxicVision/_static/CytotoxicVision.mp4"></video>

`Download the captioned MP4 <https://github.com/sthsci/CytotoxicVision/releases/download/v2.1.1/CytotoxicVision.mp4>`_

In frame 3, one outline encloses several touching CHP134 cells. Select
that mask, choose **Split** and draw across the narrow join. The cell
on the right now has its own mask. Save the correction and export all
eight frames. Only frame 3 changes.

This screen recording uses an excerpt of :ref:`Movie S1 <nk-source>`
by Somanchi et al. (2015), CC BY 4.0. It shows the derived image channels
and the mask outlines in CytotoxicVision.

**Watch the originals.** Open a player and press Play to stream a movie
from PLOS. You can also download each MP4 directly. The players show
the published colour movies. Studio uses two :ref:`derived channels <nk-source>`.

.. raw:: html

   <div class="cv-trouble" id="cv-movies">
     <strong>Somanchi et al. (2015) · PLOS ONE · <a href="#nk-source">Credits and licence</a></strong>
     <details>
       <summary>Movie S1 · CHP134 targets</summary>
       <p>Look for the diagonal band of touching green cells. Watch how some targets lose their green signal.</p>
       <video controls playsinline preload="none" width="578" style="max-width:100%;height:auto" aria-label="Movie S1, NK cells interacting with CHP134 targets"></video>
       <p><a href="https://journals.plos.org/plosone/article/file?type=supplementary&amp;id=10.1371/journal.pone.0141074.s001" rel="noreferrer">Download Movie S1 from PLOS (MP4)</a></p>
     </details>
     <details>
       <summary>Movie S2 · K562 targets</summary>
       <p>Watch the cluster at the lower left. The smaller pieces can stay bright after a target breaks apart.</p>
       <video controls playsinline preload="none" width="484" style="max-width:100%;height:auto" aria-label="Movie S2, NK cells interacting with K562 targets"></video>
       <p><a href="https://journals.plos.org/plosone/article/file?type=supplementary&amp;id=10.1371/journal.pone.0141074.s002" rel="noreferrer">Download Movie S2 from PLOS (MP4)</a></p>
     </details>
   </div>

.. _demo-launch:

1. Open the demo
----------------

Choose one route. If the movies already appear in **Experiment**, skip
straight to :ref:`demo-inspect`.

* **Mac app.** Double-click ``CytotoxicVision.app`` in ``local-data`` and
  choose **Try demo**. For the first installation, follow :doc:`docker`.
* **Docker Compose.** Extract the
  `source ZIP <https://github.com/sthsci/CytotoxicVision/archive/refs/heads/main.zip>`_.
  Run ``docker compose up --build`` in the folder containing ``compose.yaml``
  without setting ``CV_DATA``. Open the private link printed in the terminal.
* **Python desktop.** Run the commands below
  using Python 3.11 or newer. Choose a dedicated demo directory. The
  processing extra supplies FFmpeg for video decoding.

.. code-block:: console

   python -m pip install "cytotoxicvision[desktop,processing]==2.1.1"
   cytotoxicvision studio --demo nk-demo

In **Experiment**, open **Movie credits and licence**, then click
**Download movies · 1.5 MB**. The app checks each MP4 against its expected
SHA-256 digest and converts the frames into OME-TIFF files locally.
To import original MP4s you already have, see :doc:`workflow`.

**Check your catalogue.** Look for ``CHP134.ome.tif``
(30 frames, 578 × 422 pixels) and ``K562.ome.tif`` (31 frames, 484 × 362
pixels). Each movie has a **Green excess** channel for segmentation and
a **Red** channel for context. You can reuse the same demo directory.

.. _demo-inspect:

2. Choose eight frames
----------------------

#. Click the **filename** ``CHP134.ome.tif``. The checkbox selects a movie
   for batch processing. The filename changes the movie you see.
#. Press **Play**. Return to frame 0 and find two touching targets in
   the green band running from bottom left to top right. Pick an isolated
   target and a dark patch of background for comparison.
#. Click **Try target segmentation**. In **Process & segment**, check
   that the layer is **Targets**, the channel is **Green excess** and
   **Batch frames** reads ``0:8``. The app previews frame 0 with Otsu
   thresholding.

.. raw:: html

   <div id="cv-range" hidden>
     <label for="cv-stop">Practise setting the batch range</label>
     <output for="cv-stop" id="cv-selection"></output>
     <input id="cv-stop" type="range" min="1" max="8" value="8" step="1">
     <div id="cv-frames" aria-hidden="true"></div>
     <output for="cv-stop" id="cv-elapsed" aria-live="polite"></output>
   </div>

The stop index is excluded. The range ``0:8`` includes frames 0 through 7.
Use frame indices throughout this exercise. Video playback speed cannot
tell you the acquisition interval. The slider illustrates the selection.
Change **Batch frames** in the app to change the actual run.

.. _demo-compare:

3. Compare the outlines
-----------------------

The preset maps the 1st and 99.8th intensity percentiles to 0 and 1 for
each frame. This helps reveal faint outlines, but the display scale can
change as targets lose fluorescence.

#. Click **Compare thresholds**. Otsu, Yen, Li, ISODATA, Triangle and Mean
   use the same processed pixels and cleanup settings. Click a thumbnail
   for a larger preview. Use **Zoom** and drag to compare matching regions.
#. Look for one orange outline per intact target. Hold preprocessing
   fixed as you switch methods. Check whether a higher count comes from
   separating neighbours or labelling more fragments.
#. Under **Threshold rule**, try **Manual cutoff**. With **Live preview**
   on, raise **Intensity cutoff** in small steps. Observe which outlines
   shrink first. The value refers to the processed image. The separate
   **Manual annotation** method starts with empty masks.
#. Return to your preferred rule. Set **Frame** to 7 and inspect the same
   regions again. Click **Test segmentation** if live preview is off.

.. raw:: html

   <div class="cv-trouble" id="cv-troubleshooting">
     <strong>What do you see?</strong>
     <details><summary>A faint target has no outline</summary>
       <p>Compare Li with Otsu on the same frame. With Manual cutoff, lower the cutoff slightly. Check the background before accepting extra outlines.</p></details>
     <details><summary>Two touching targets share one outline</summary>
       <p>Try Watershed and reduce Peak distance in small steps. Check whether isolated targets now split in two. For a single error, use Split · pencil in the editor.</p></details>
     <details><summary>The background fills with specks</summary>
       <p>Raise Minimum area and check the smallest intact target. For uneven illumination, try the <a href="#demo-local">local threshold exercise</a> below.</p></details>
     <details><summary>One target becomes several bright objects</summary>
       <p>Check adjacent frames in the original movie. K562 fragments can retain calcein. If you cannot tell what to label, leave the frame flagged for review.</p></details>
   </div>

For neural segmentation, turn off **Live preview** first. Open **Models**
and use **Test model** to check the installation. First use can download
weights. See :doc:`processing` for the differences between the predictors.

.. _demo-review:

4. Correct a frame
------------------

Click **Segment & edit masks** once. The app creates a new run and opens
the mask editor. If you already have a saved run, use **Mask editor →
Edit masks** instead. Hold **Option** on Mac or **Alt** elsewhere
to inspect the image without the overlay.

.. list-table::
   :header-rows: 1
   :widths: 30 70
   :class: cv-keys

   * - Visible error
     - Action in the editor
   * - Two targets share one label
     - Press :kbd:`1`, select the joined mask, then press :kbd:`7` for
       **Split · pencil**. Drag across the join from background to
       background. Release and check that you can select each half separately.
   * - A target is missing
     - Press :kbd:`5` for **Draw contour**. Click around the boundary
       and press :kbd:`Enter`, or drag a closed outline and release.
   * - An intact target has two labels
     - Press :kbd:`8` for **Merge**, click both labels and press
       :kbd:`Enter`. Click the background to clear the selection.

Toggle **Show starting masks** to compare your edits with the initial
prediction. Switch it off to continue editing. Enter **Your name**, then
choose **Looks correct** for an unchanged prediction you have checked,
**Corrected** for a completed edit or **Needs correction** if work remains.
Use **Save changes** before moving to another frame.

.. _demo-export:

5. Export and resume
--------------------

#. In the editor, click **Export corrected masks**. Keep
   ``masks_corrected.tif``, ``manifest.json``, ``edit_history.json`` and the
   correction log together. The TIFF contains all eight frames, including
   any you have yet to review. Zero is background. Positive integers label
   objects within a frame. Their values do not track cells across time.
#. Choose **Review runs**. If you approved one frame in the single layer
   and left no unresolved flags, the run shows **1 / 8** approved. Reopen
   it with **Edit masks** and check your saved frame.
#. To resume later, use **Try demo** or repeat the launch command with the
   same folder. Open **Mask editor**, match the field and creation time,
   then choose **Edit masks**. Starting another segmentation creates a
   separate run. The Python example uses the sibling ``nk-demo-analysis``
   directory. On the Mac launcher, use **Show output**.

Repeat on ``K562.ome.tif``. Watch the lower-left cluster break up in
the full movie. **Mask counts cannot establish how many cells were
killed.** Calcein can remain in several fragments of a single target.
For a practice split by movie, follow the :doc:`training guide <learning>`.

.. _demo-local:

Practise local thresholding
---------------------------

Return to the first movie and choose **Try target segmentation** for
a fresh preview. Keep percentile normalisation as the only step. Leave
**Live preview** off until you have set the window and area.

#. Choose **Local · Gaussian** under **Threshold rule**. Try a **Window
   width** of 81 pixels and a **Minimum area** of 100 square pixels.
   With **Local offset** set to zero, click **Test segmentation**. Inspect
   a dark patch for small outlines caused by local fluctuations.
#. Set **Local offset** to ``-0.03`` and repeat. The software subtracts
   the offset from the weighted mean, so this negative value raises the
   cutoff by 0.03 on the normalised scale. Compare the background and
   the faint targets on the same patch.
#. Enable **Live preview**. Try ``-0.05`` and check for outlines that now
   fall inside the fluorescent boundary. Repeat on frame 7. If a small
   target disappears entirely, reduce **Minimum area** while keeping
   the offset fixed to isolate the effect of area filtering.

Compare the same settings on the second movie before saving a preset.
To return to your edits, open **Mask editor** and select the saved run.

Continue in Python
------------------

The `example notebook <https://github.com/sthsci/CytotoxicVision/blob/main/notebooks/experiment.ipynb>`_
plots all six threshold overlays. Set ``root`` to your ``nk-demo`` directory.
If you use the Docker demo, set ``workspace`` to a new Python
analysis directory to keep the sessions separate. See :doc:`api` for the
same steps in a script.

.. _nk-source:

Movie credits and licence
-------------------------

© 2015 Somanchi SS, McCulley KJ, Somanchi A, Chan LL and Lee DA.
`A Novel Method for Assessment of Natural Killer Cell Cytotoxicity Using Image Cytometry <https://doi.org/10.1371/journal.pone.0141074>`_,
*PLOS ONE* 10, e0141074.
`Movie S1 (CHP134) <https://doi.org/10.1371/journal.pone.0141074.s001>`_
and `Movie S2 (K562) <https://doi.org/10.1371/journal.pone.0141074.s002>`_
are available under
`Creative Commons Attribution 4.0 International <https://creativecommons.org/licenses/by/4.0/>`_.
When sharing the movies or adapted images, credit the authors, link
to the source and licence, and describe your changes.

CytotoxicVision decodes the published RGB composites into two 8-bit
OME-TIFF channels. **Green excess** is ``max(G - max(R, B), 0)``, the
amount by which green exceeds both red and blue. **Red** is the red
component of the same composite. These values depend on the authors'
rendering and video compression. Use them to practise annotation.
Quantitative fluorescence measurements require the original acquisition
data. The demo assigns no physical pixel size or acquisition timestamps.
