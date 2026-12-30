Two worked pipelines
======================

.. _review-first-recording:

Recorded walkthrough
--------------------

This captioned recording operates CytotoxicVision 3.0 on synthetic images.
It runs the actual ``cpsam`` checkpoint on Apple MPS, corrects and saves a mask,
tracks with BayesianTracker, splits and restores a trajectory, reviews a contact
and exports the results. The recorded processing wait is 34.675 seconds for two
populations and two frames on this machine, including worker startup, inference
and collection. No waits are shortened; caption pauses allow time to read.
This execution example does not measure biological accuracy or model throughput.

.. raw:: html

   <video controls playsinline preload="metadata" style="display:block;width:100%;height:auto;background:#081624" poster="_images/review-first-3.0.png" aria-label="Captioned actual CytotoxicVision 3.0 Cellpose, correction, tracking and contact review recording" src="https://github.com/sthsci/CytotoxicVision/releases/download/v3.0.0/CytotoxicVision-3.0-review-first.mp4"></video>

.. image:: ../images/review-first-3.0.png
   :alt: Actual CytotoxicVision mask editor showing two synthetic populations
   :width: 1px
   :class: recording-poster-resource

`Download the 3.0 MP4 <https://github.com/sthsci/CytotoxicVision/releases/download/v3.0.0/CytotoxicVision-3.0-review-first.mp4>`_.
Its SHA-256 is ``341e0eeb7b91857007ef8f3024de8387752f1f9095bddac2dcf3d5318d55bdde``.
The :ref:`2.1.1 recording <screen-recording>` remains available with its original
credits. The reproducible capture scripts are in ``examples/record_tutorial.py``
and ``examples/record_tutorial.cjs``; install Playwright's Chromium and FFmpeg
components before recording.


Both tutorials begin with a small synthetic movie and end with a reviewed
analysis folder. They use the actual segmentation, tracking, correction and
export interfaces. The shapes, movements and reporter transition are designed
examples. They provide no estimate of biological accuracy.

The first tutorial fixes masks before tracking. The second combines alternative
boundaries with Ultrack and then reviews its selection. Each route can run
stages locally or on a configured worker. Start with :doc:`docker` for the
installation matching the intended backends. The preserved :doc:`Cellpose
recording <demo>` shows mask editing on licensed microscopy images.

Published immune–tumour imaging
--------------------------------

The `Maté Biró imaging compatibility note <https://github.com/sthsci/CytotoxicVision/blob/main/docs/biro-imaging-compatibility.md>`_
considers public research movies, including the CTL, tumour and propidium-iodide
example in Video 3 of the 2020 eLife swarming study. It describes the raw channels,
timing and calibration needed for a trial, and the limits of projections and
pairwise analysis. These published movies have not been analysed as part of
this assessment. The tutorials below use generated images.

Prepare the example
---------------------

From a checkout containing the 3.0 changes, use an isolated environment with
processing and tracking support. The following commands create new folders;
choose another name if a destination already exists.

.. code-block:: console

   python -m venv .venv
   source .venv/bin/activate
   python -m pip install -e ".[processing,tracking,desktop]"
   python examples/contact_tutorial.py contact-tutorial
   cytotoxicvision studio contact-tutorial/images --workspace tutorial-route1 --browser

The generator writes a 15-frame, three-channel OME-TIFF, separate reference
masks and a JSON description. Pixels are 0.5 µm in X and Y; frames are 60 s apart.
Only open the ``images`` directory as the acquisition. Reference masks are kept
outside it so that they are not mistaken for another raw movie.

Population A contains three objects and B contains two. The third channel has
an illustrative reporter transition. The reference identities are A:7, A:9,
A:2, B:12 and B:3. A:7 remains centred at Y=20, X=20; A:2 remains at Y=5, X=5.
B:12 is next to A:7 in frames 2–8, and B:3 is next to A:7 in frames 5–11.
A:9 is next to B:12 in frames 7–10. B:12 has a synthetic reporter transition
at frame 12. A:2 never contacts B.

A segmentation label is local to its frame. Trackers can assign different
persistent IDs from the reference. Identify cells from their location and
trajectory, record the correspondence, and correct identity switches before
interpreting contact counts. The abrupt synthetic moves deliberately require
inspection; they are not a model of cell motility.

.. _complete-workflow:

Coordinate a complete run
---------------------------

The **Complete workflow** section in **Segmentation** connects these same
stages across selected movies. Use it after preparing and previewing each layer.
The detailed tutorials below explain the review operations at each pause.

#. Assign every candidate layer to exactly one of the A and B checklists.
   Enter population names, optional raw contact fluorescence and reporter
   channels, and division settings. For **Review masks first**, use one layer
   per population. For **Combine candidates with Ultrack**, select the
   alternatives for each population separately.
#. Choose **Contacts only** or **Contacts and outcomes**, a reviewer, the
   approved-mask tracker, maximum displacement and contact distance. The
   combined route uses Ultrack. Select **Stop after** segmentation masks,
   trajectories for review, or interaction proposals.
#. Choose saved destinations independently for segmentation, tracking and
   interactions. An empty stage selection uses the segmentation destination
   configured below. A stage's worker must have its required backend installed.
#. **Preview complete workflow** reports computational task counts. Four movies
   with one candidate per population require 8 segmentation, 8 tracking and
   4 interaction tasks. Two candidates per population require 16, 8 and 4,
   respectively. These are tasks, not scheduler submission counts. The preview
   saves a prepared run and freezes its inputs. Inspect the selected destinations
   and transfer files. If any setting changes, preview again before starting a
   remote run; its configuration must match the prepared preview.
#. **Start complete analysis** releases ready work from the prepared run. In
   the combined route, each population's Ultrack solve can start when its own
   verified candidates are ready. Both populations must finish before their
   tracks are adopted into the field project. Route 1 pauses
   for mask review before tracking; both routes pause for trajectory review
   before interaction detection. Compute workers finish their stage instead
   of holding an allocation while the reviewer works.
#. Use each movie's **Review masks**, **Review tracks** or **Review interactions**
   button. Save corrections in that workstation. At a review boundary, select
   **Approve masks and continue** or **Approve tracks and continue** after
   inspecting the revision displayed in that row. A save made after the row was
   loaded requires a refresh and another inspection before approval. The next
   eligible stage uses the approved input. Review errors or changed sources
   remain explicit.
#. **Resume and refresh** reconciles saved jobs after reopening. **Retry
   incomplete tasks** retains completed results and retries failures where
   safe; an ambiguous scheduler submission must be reconciled first.
   **Cancel workflow** stops releasing new stages and requests cancellation
   of active jobs. A finished result is not deleted by cancellation.

A workflow labelled completed has finished the requested computational stages.
``review_pending`` identifies masks, tracks or interaction proposals that still
need human review. Completion does not automatically confirm contacts or death.
A stop after tracks can be followed by manual approval and a track-only export.
Detached workers may continue after closing the interface. Studio must remain
active, or **Resume and refresh** must be used later, to reconcile completions
and release subsequent stages. The coordinator is not a background service.
Each stage's receipts,
source revisions and outputs remain in the workspace.

.. _pipeline-review-first:

Tutorial 1: review masks first
--------------------------------

Segment both populations
~~~~~~~~~~~~~~~~~~~~~~~~~~

#. In **Experiment**, choose ``contacts.ome.tif``. Inspect channel names,
   dimensions and calibration. Select **Process selection**.
#. Name the first layer **A core**, choose **Population A** as its source
   channel, and remove preprocessing steps for this exercise. Select
   **Thresholding**, **Manual cutoff**, cutoff ``400`` and minimum area ``15``.
   These are raw synthetic intensity units. The bright core is above 400;
   its dim halo is below 400.
#. Choose **Test segmentation**. Compare frames 0, 7 and 14. There should be
   three A objects in each frame. **Add layer**, name it **B core**, map it to
   **Population B**, and use the same settings. B should contain two objects.
#. Leave **Batch frames** empty to process all 15 frames. Select **Segment &
   edit masks**. For experimental data, use a method and recipe calibrated
   against independent annotations. Cellpose-SAM, its available newer
   checkpoints, StarDist, watershed and imported labels can replace the
   threshold recipe. Test the selected checkpoint and device explicitly.

Review and save masks
~~~~~~~~~~~~~~~~~~~~~~~

#. Enter a reviewer name in the mask editor. Inspect each frame and both
   layers. Use the image-channel selector to compare the matching raw signal.
   Hold **Alt** or **Option** to hide masks temporarily.
#. Practise **Split** on a core, inspect the result, then **Undo** so the
   generated reference geometry is restored. Draw, merge and delete are also
   available when a real prediction needs correction. **Show starting masks**
   compares the edited plane with its imported baseline.
#. Save every reviewed layer and frame as **Looks correct**, or **Corrected**
   after a retained edit. Review object decisions as well as the frame status.
   Unsaved changes are not inputs to tracking. Return through **Review runs**.

Track and correct identities
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

#. Open **Tracking** and select the saved field. Choose **1 · Review masks
   first**. Name population A and B, map their primary layers to **A core**
   and **B core**, and leave real divisions off for this fixture. Select raw
   **Population A** for contact fluorescence and **Synthetic reporter** for
   B's optional reporter. Keep **Contacts only** initially and **Save
   population settings**.
#. Choose **BayesianTracker (btrack)**, maximum displacement ``50`` pixels
   and missing frames allowed ``0``. This large displacement accommodates the
   example's jumps; it is not a recommended experimental setting. Choose
   **Approve and track**. The route freezes approved masks and verifies that
   tracking preserves their pixels.
#. Click a cell, select its ID or use its timeline. Play the movie with
   **Trails and IDs**, then pause at jumps and close approaches. Arrow keys
   change frames; Space controls playback when the image has focus. Inspect
   the raw intensity trace. The frame label includes original acquisition
   coordinates when they differ from stored indices.
#. To practise a saved correction, select the stationary A trajectory, choose
   **Split trajectory here**, enter correction frame ``7``, add a note and
   **Save track correction**. Inspect the new fragment. Select the earlier
   fragment, choose **Reconnect fragments**, enter the later track ID and
   save with correction frame ``7``, the first frame of the later fragment.
   The two fragments must not overlap in time.
#. Use **Swap identities from this frame** for a crossing error, **Break link
   here** for an unsupported continuation, or **Correct association** for a
   missed association. **Mark division** takes two daughter IDs and requires
   biologically supported lineage. A segmentation split alone is insufficient.
   **Find Bayesian joins** proposes endpoint joins; inspect both preview ends
   before accepting or rejecting a suggestion. Missing masks are never filled
   in by a join.
#. Check **Quality flags** and the reference correspondence through all
   frames. **Revision history** can restore an earlier saved state as a new
   revision. When both populations are satisfactory, choose **Approve tracks**.

Detect concurrent contacts
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

#. Open **Interactions**. Choose **Mask distance**, distance threshold
   ``0.5`` µm, candidate radius ``4`` µm, minimum observed frames ``3``,
   **Split episodes at gaps**, and follow-up frames ``3``. Save an assay
   preset named ``synthetic-core-contact`` and choose **Detect contacts**.
#. Select the A trajectory corresponding to A:7. Its contacts with B:12 and
   B:3 overlap in frames 5–8. Select each episode to highlight both partners.
   The A:9–B:12 episode overlaps the first one in frames 7–8. Keep all three
   intervals; do not replace concurrent partners with one nearest neighbour.
#. Inspect the evidence and movie at onset, offset and surrounding frames.
   Confirm the expected intervals, or mark an unsupported proposal uncertain
   or rejected. **First frame** and **Last frame** are inclusive stored frame
   indices. Adjust them or the partner when needed. **Add missed episode**
   records a contact omitted by the detector.
#. Review every proposal for each cell, then choose **Complete selected cell
   review**. Explicitly review A:2, which has no contacts, and complete its
   review too. This creates a valid zero-contact record. Leaving it unreviewed
   would leave its contact count unknown.

Optional death and outcome exercise
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The synthetic reporter step is only an annotation exercise. In an experiment,
require assay-specific evidence of death, sufficient follow-up and an
independent assessment of possible attribution.

#. Switch the analysis to **Contacts and outcomes** and save settings.
   Set **Reporter proposal threshold** to ``400`` raw intensity units, then
   re-detect contacts and repeat their review because changing the analysis
   mode invalidates the previous interaction snapshot. The raw reporter
   mapping was already selected above, so the masks and identities are unchanged.
#. Select the B:12 partner. Compare the boundary-distance plot with the
   separate reporter plot, which displays raw mean and background-corrected
   intensity. Select its **Reporter-supported proposal**, then **Inspect
   proposal** to visit frame ``12``. Inspection initially sets **Observation
   state** to **Uncertain**; it does not record a death.
#. Enter evidence such as ``Synthetic fixture: designed reporter transition,
   not an experimental death``. For this annotation exercise, select
   **Reporter-supported observation**, **Observed** and an appropriate
   **Confidence**, then **Record target death**. In an experiment, retain
   **Uncertain** or **Rejected** if the evidence does not support death. A manual
   observation can be recorded without a reporter proposal.
#. Keep the death attribution **Unresolved**. A:7 and A:9 both contacted B:12;
   the fixture does not identify an individual killer. If marking a contact
   **Lethal**, link the separately recorded death and save the outcome decision.
   This label alone does not assign a kill to an A cell.
#. For a **Non-lethal** decision, inspect continuous target observations after
   a known contact offset, enter the last follow-up frame and affirm survival
   throughout follow-up. An ended movie, missing target or insufficient interval
   requires **Unresolved**. Complete affected cell reviews again after decisions.

Export and reopen
~~~~~~~~~~~~~~~~~~~

Choose a new folder name such as ``route1-reviewed`` and retain **Reviewed
records only**, then **Export reviewed results**. After the optional outcome
exercise, the shared-death example should contain three confirmed episodes,
one unique observed death and zero individually attributed kills. Verify the
cell correspondence and decisions before expecting these counts. The
zero-contact cell has a completed review and an explicit zero.

Create a second export with **Reviewed records only** unchecked to retain
rejected, uncertain and unreviewed proposals for diagnosis. Close and reopen
Studio with the same acquisition and workspace paths. The saved masks, analysis
revisions and job states remain available. The exports are snapshots and are
not rewritten by subsequent corrections.

.. _pipeline-combine:

Tutorial 2: combine masks with Ultrack
----------------------------------------

Prepare independent candidates
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Use the same generated acquisition and a new workspace. Install the Ultrack
worker described in :doc:`docker`; it may run in a separate Python environment
or container from the desktop and neural segmentation workers.

.. code-block:: console

   cytotoxicvision studio contact-tutorial/images --workspace tutorial-route2 --browser

#. Select the movie and open **Segmentation**. Add four named layers:
   **A core**, **A halo**, **B core** and **B halo**. Map the A layers to
   **Population A** and the B layers to **Population B**.
#. Remove preprocessing for this synthetic example. Use **Thresholding**,
   **Manual cutoff**, minimum area ``15``, and cutoff ``400`` for both core
   layers. Use cutoff ``150`` for the halo layers. Preview frames 0, 7 and 14
   for each candidate. The halos produce distinct larger boundaries.
#. The candidates may instead use independent neural methods or parameter
   sets. **Select all available** can add installed methods; inspect names,
   channels and settings before running. Available methods do not imply that
   all models are appropriate for the specimen.
#. Open the segmentation execution controls and **Preview candidate tasks**.
   The four layers produce four candidate tasks for this movie. Inspect the
   resource requests and any missing backend. Keep GPU concurrency at one
   unless memory has been checked for the selected models. Start the candidate
   run with **Run selection**, inspect its status and **Collect completed fields**. Retry failed
   candidates without discarding completed results.

Combine and review the selection
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

#. Open **Tracking**, choose **2 · Combine masks with Ultrack**, and save
   population names and channels as in tutorial 1. Select **A core** and
   **A halo** for population A and only **B core** and **B halo** for B.
   **Select all compatible candidates** excludes candidates already assigned
   to the other population; still verify the biological mapping yourself.
#. Keep missing frames allowed at ``0`` for Ultrack. Choose maximum displacement
   ``50`` pixels for this synthetic movie and start tracking. Distinct aligned
   candidates contribute foreground and contour evidence separately for each
   population. Ultrack constructs alternatives, links them, solves and exports
   selected masks and trajectories. Identical candidates are identified by
   content, rather than counted as repeated votes.
#. If Ultrack is in another environment, use **Execution profiles and jobs**
   with that worker's Python executable, **Preview stage**, **Start analysis**,
   **Collect and compare** and **Adopt checked result**. A failed dependency or
   solve stays explicit. No simpler tracker is substituted for Ultrack.
#. Review the selected masks and trajectories in the central movie. Examine
   short fragments, gaps, jumps and lineage flags. Correct a split or mistaken
   link with the trajectory tools, save it, and inspect the saved revision.
   Accepted corrections are protected during the corrected-mask workflow below.

Correct selected boundaries and compare a rerun
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

#. Expand **Selected boundaries and rerun comparison**. Select **Review selected
   boundaries**. This opens a separate, saved review project containing the
   selected masks and the matching raw frames. Original candidates remain intact.
#. Split, draw, merge or delete as needed. Practise a small correction on one
   synthetic boundary, inspect **Show starting masks**, and save the plane as
   **Corrected**. Save reviews for every edited plane and object. Return to
   **Tracking**; the viewer and intensity trace use the saved corrected pixels.
   New detections are marked with an unassigned identity until retracking.
#. For a contour alternative, select an existing cell at the relevant frame,
   choose its population's candidate and enter that candidate's detection label.
   **Use alternative contour here** keeps the selected detection's label. It
   rejects overlap with another selected object or changes to pixels already
   corrected or deleted in the selected-mask journal. Undo an intentional pixel
   correction in the mask editor before replacing those same pixels.
#. Choose a **Corrected-mask tracker** and **Rerun corrected masks for comparison**.
   This reruns the full field and both populations with the saved corrected
   geometry fixed. It does not rerun only a spatial crop. Surviving accepted
   detections retain their identities; deleted detections are not reconstructed.
   New detections remain in separate proposed trajectories until reviewed.
#. Inspect changed pixels, detections, links and protected-identity counts in
   the comparison. The original solver proposal is retained alongside the
   reconciled result. Preserving accepted identities can change the solver's
   proposal; the reconciled graph is not claimed to be its unconstrained optimum.
   **Adopt compared result** saves a new active revision. A mask edit after
   comparison makes that comparison stale and requires another rerun.
#. Check every affected trajectory after adoption. Reconnect a justified new
   fragment manually, resolve conflicts, and **Approve tracks**. Contact
   proposals from the earlier geometry require a new detection and review.

Review contacts, outcomes and export
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

#. Open **Interactions**, use mask distance ``0.5`` µm and three observed
   frames, then **Detect contacts**. Ultrack-selected boundaries may differ
   from the reference core, so inspect distances and adjust annotations based
   on the saved geometry. Confirm the concurrent A:7–B:12 and A:7–B:3 intervals
   and the A:9–B:12 interval using your actual track IDs.
#. Reject unsupported proposals, retain uncertain evidence, and add or adjust
   missed contacts. Complete each selected cell review, including the isolated
   A:2 cell. Every simultaneous partner remains a separate episode.
#. For the optional outcome exercise, enable **Contacts and outcomes**, save,
   re-detect and review. Record B:12's illustrative death at frame 12 with
   explicit synthetic evidence. Keep attribution unresolved. Link a reviewed
   lethal episode to that one death only when making the corresponding
   outcome decision. Do not assign an individual kill to both A cells.
#. Record **Non-lethal** only when survival was observed through sufficient
   continuous follow-up after a known offset; otherwise use **Unresolved**.
   Complete affected cell reviews again.
#. Export to a new ``route2-reviewed`` folder. Retain reviewed-only filtering
   for analysis and create a separate diagnostic export when needed. Reopen
   the workspace and verify that selected corrections, alternative-contour
   history, identities and outcomes remain available.

.. _tutorial-remote:

Run a stage on a trusted remote worker
----------------------------------------

This sequence applies to either tutorial. Use the synthetic inputs first. A
working SSH alias, installed worker and approved destination are prerequisites;
no live cluster access is assumed by the tutorial.

#. At the stage to run, save its population and method settings. In **Execution
   profiles and jobs**, choose destination **ssh**, **pbs** or **slurm**. Enter
   a trusted SSH host alias, remote working directory and worker Python path.
   Alternatively select the configured Apptainer runtime and image.
#. Set CPUs, RAM, GPU count, concurrency and time limit. For a scheduler, set
   the authorised account and PBS queue or Slurm partition. Use a profile name
   that describes the destination and save it. Do not put passwords or keys
   in these fields.
#. For tracking, approve masks first in route 1; verify all required candidates
   in route 2. For interactions, approve both track sets. Select the stage and
   **Preview stage**. Inspect the task count, source revision, scripts and
   exact file transfer list. Enable transfer only for that trusted destination.
#. Choose **Start analysis**. **Refresh status** shows persisted state and job
   receipts. **Cancel job** requests cancellation; work may stop at the next
   safe boundary. After a timeout, refresh or reconnect before retrying so an
   ambiguous submission is reconciled.
#. When complete, **Collect and compare** validates returned files and
   checksums. Inspect the result, then **Adopt checked result**. A newer mask
   or analysis revision prevents stale adoption. **Retry failed tasks** keeps
   verified completed outputs. Resume local review after adoption.

Segmentation has the corresponding **Preview candidate tasks**, **Refresh
status**, **Retry failed candidates** and **Collect completed fields** controls.
Remote work transfers selected images or derived arrays only when configured;
review and exports remain in the chosen workspace. See :doc:`execution` for
existing remote data, scheduler scripts, platform limits and recovery details.

Read the exported dataset
---------------------------

``tracks.csv`` maps frame-local labels to persistent population-specific IDs.
``contacts.csv`` contains one inclusive observed interval per pair and episode.
``measurements.csv`` records framewise geometric and fluorescence evidence;
``signals.csv`` records target reporter measurements. ``cell_history.csv``
contains completed histories and explicit zero-contact reviews. Outcome mode
adds ``outcomes.csv`` and ``deaths.csv`` with separate contact decisions and
unique death records. JSON histories and manifests retain settings, revisions,
checksums, calibration and original acquisition coordinates.

Studio also exports ``masks_corrected.tif`` and ``track_labels.tif`` in TCYX
order. The selected-boundary workflow adds its own mask correction history.
See :ref:`export-tables` for an annotated example of every table, filtering rules,
missing values, units and uncertainty flags. Unknown seconds stay missing;
observed span is not exact continuous contact duration.
