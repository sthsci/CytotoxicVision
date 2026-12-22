Review target cells in NK cell movies
=====================================

.. raw:: html

   <link rel="stylesheet" href="_static/demo.css">
   <script defer src="_static/nk-demo.js"></script>
   <div id="cv-guide">
     <div class="cv-kicker">CytotoxicVision 2.1.1 &nbsp; / &nbsp; NK cell tutorial</div>
     <strong>How do you separate four cells that share one mask?</strong>
     <p>CHP134 and K562 &nbsp; · &nbsp; Targets labelled with calcein &nbsp; · &nbsp; CC BY 4.0</p>
     <div class="cv-meter" hidden><progress max="5" value="0" aria-label="Tutorial progress"></progress><output aria-live="polite"></output></div>
   </div>

In the first frame of this natural killer (NK) cell movie, Cellpose
draws one outline around four touching CHP134 targets. Follow the
recording to separate them, check the boundaries against the image
and export the masks for eight frames.

.. _screen-recording:

Correct a Cellpose mask
-----------------------

.. raw:: html

   <video controls playsinline preload="metadata" width="1728" height="972" style="display:block;width:100%;height:auto;background:#103e3c" aria-label="Screen recording with captions showing how to split a Cellpose mask in CytotoxicVision" src="https://sthsci.github.io/CytotoxicVision/_static/CytotoxicVision-Cellpose.mp4"></video>

`Download the captioned MP4 <https://github.com/sthsci/CytotoxicVision/releases/download/v2.1.1/CytotoxicVision-Cellpose.mp4>`_

The recording uses Cellpose 4.0.9 with the ``cpsam`` model and an
excerpt of :ref:`Movie S1 <nk-source>` by Somanchi et al. (2015),
CC BY 4.0. We shortened two waits in this screen recording. On the CPU
used here, the preview took 2 minutes and 30 seconds. The eight frames
took 14 minutes and 2 seconds. Processing times vary by computer.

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

Use Python 3.11 or newer in a fresh environment. These commands install
the version of Cellpose used in the recording. You can run it on a CPU.

.. code-block:: console

   python -m pip install "cytotoxicvision[desktop,cellpose]==2.1.1" "cellpose==4.0.9"
   cytotoxicvision studio --demo nk-demo

If you use the :doc:`Mac launcher or Docker <docker>`, open the demo
there and skip the commands above. The outlines can vary with the
Cellpose version.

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

#. In **Experiment**, click **Process** beside ``CHP134.ome.tif``.
   If you have already saved a run, click the filename and choose
   **Process this field** to start a new one.
#. In **Process & segment**, choose **Cellpose-SAM** and set the model
   to ``cpsam``. The recording uses a CPU. Leave **Live preview** off
   and the preprocessing list empty.
#. Set **Batch frames** to ``0:8``. Name the layer ``Targets`` and
   select **Green excess** as the **Source channel**.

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

3. Check the prediction
-----------------------

Click **Test segmentation** on frame 0. The first run downloads the
model weights and may take several minutes. When the outlines appear,
look at the cluster near the top right. In the recording, four bright
regions share one outline. Compare them with a single isolated target.

Click **Segment & edit masks**. Wait for the editor to open, then
play the eight frames. Check whether the boundaries remain visible
as the targets move. Return to frame 0 before editing.

.. raw:: html

   <div class="cv-trouble" id="cv-troubleshooting">
     <strong>What do you see?</strong>
     <details><summary>A faint target has no outline</summary>
       <p>Check that you selected Green excess. Compare neighbouring frames before drawing a missing outline.</p></details>
     <details><summary>Two touching targets share one outline</summary>
       <p>Use Split in the editor where you can see a boundary. If the boundary is unclear, flag the frame for review.</p></details>
     <details><summary>The background fills with specks</summary>
       <p>Check a dark region in the original movie. To compare another approach to uneven illumination, try the <a href="#demo-local">local threshold exercise</a>.</p></details>
     <details><summary>One target becomes several bright objects</summary>
       <p>Check adjacent frames in the original movie. K562 fragments can retain calcein. If you cannot tell what to label, leave the frame flagged for review.</p></details>
   </div>

If Cellpose is unavailable, open **Models** and select **Test model**
to check your installation. See :doc:`processing` for model settings.

.. _demo-review:

4. Separate the four targets
----------------------------

#. Switch to orange contours. Pan to the cluster and zoom in. Hold
   **Option** on Mac or **Alt** elsewhere to hide the masks and inspect
   the image.
#. Select the shared mask. Choose **Split** and draw from left to right
   between the upper and lower pairs. Start and end outside the mask.
#. Select the upper pair and draw a cut between the two targets. Repeat
   for the lower pair. Check that you can select all four separately.
   If your prediction already separates some targets, cut only the
   remaining joins.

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

Optional exercise with local thresholds
----------------------------------------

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
