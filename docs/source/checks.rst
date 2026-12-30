Validation record
===================

Version 3.0 release validation
---------------------------------

Release tag ``v3.0.0`` identifies tested commit
``adbbb8049ec2552ae329e6f4af26f44d582af24c``. All 14
`application jobs <https://github.com/sthsci/CytotoxicVision/actions/runs/52730754991>`_
passed, including Linux, macOS and Windows, native desktop windows, actual PyVista
rendering, browser workflows and Ultrack. Both Linux x86-64 and ARM64
`Docker checks <https://github.com/sthsci/CytotoxicVision/actions/runs/52730754902>`_
passed. The `documentation build <https://github.com/sthsci/CytotoxicVision/actions/runs/52730754863>`_
also passed.

The final local Python suite recorded **490 passed and 11 skipped**. Skips identify
platform-specific or optional-dependency checks; the actual scene renderer and
Windows file-sharing case were tested in their respective environments. The
`Windows regression run <https://github.com/sthsci/CytotoxicVision/actions/runs/52730635776>`_
passed ten atomic-publication tests and five repetitions of both workflow stopping
stages. The scene run recorded 31 passed and JavaScript recorded 52 passed.
These focused checks overlap the full suite.

The `release workflow <https://github.com/sthsci/CytotoxicVision/actions/runs/52733397040>`_
published identical wheel and source-distribution bytes to GitHub and PyPI.
The `Zenodo version archive <https://doi.org/10.5281/zenodo.25788966>`_ contains
all 222 tagged files, each verified byte-for-byte against the release commit.
The MIT licence, author order and link to concept DOI
``10.5281/zenodo.17011640`` were checked on the public record. The DOI was added
to current documentation in a later metadata commit; the release tag was not moved.

Version 3.0 development snapshots
-----------------------------------

The following checks were recorded during development on 29–30 December 2026.
They are snapshots, not a claim that every dependency, platform or release
artifact has passed. Later release checks must identify their exact commit
and distribution. Historical records below remain specific to their releases.

After adding scene export and fixing a worker-status inspection race, the local
Python suite recorded **481 passed and 10 skipped** with Python 3.12.7. Four of
those skips cover PyVista geometry/rendering in the base test environment; the
actual renderer was exercised separately with its optional dependencies.
The Studio scene check exported a PNG, opened the sandboxed HTML without external
requests, rotated its camera, retained visible scientific captions and stopped
playback with a frame request in flight. The existing contact/outcome browser
workflow also passed after the controls were added.

The focused export review recorded **16 passed**, covering revision changes,
original and selected-mask edits, failed rendering, late cancellation and serving
exactly the bytes checked against the export manifest. A separate worker and
scheduler run recorded **74 passed**, including deterministic completion and
cancellation races. These checks overlap the full suite and are not additional
independent test counts. Final renderer and cross-platform release evidence must
identify the source commit and built artifacts.

The final native scene run recorded **31 passed**, including 15 renderer checks
for pixel-mask
holes, anisotropic geometry, missing acquisition frames, confirmed versus proposed
links, transparent PNG and empty-frame rendering. Its independent browser check
passed at desktop, narrow and short viewport sizes with external requests blocked.
The container renderer also passed with networking disabled, a read-only root,
a non-root user and only a writable temporary directory. These are software
and display checks on generated masks, not validation on experimental cells.

The saved HTML was also opened directly from disk in a separate browser context.
Rendering and rotation passed, and its embedded content policy blocked external
resources independently of the Studio server.

The desktop scene follow-up recorded **4 passed** in the native Qt environment.
Target-blank links open a viewer sharing the existing profile while preserving
the main workspace. Closing the child, its parent or the local session cleans up
the appropriate windows. The scene browser check also passed in authenticated
server mode, including return navigation from a separate or shared window.

A subsequent Windows Python 3.11 run exposed a status-file sharing conflict.
The fourth targeted repetition reproduced ``WinError 5`` at the first worker
checkpoint while replacing an existing JSON snapshot. Atomic publication now
retries Windows sharing/access conflicts for at most two seconds, retaining the
previous file until replacement succeeds. Other errors still propagate.
Regression checks cover recovery, persistent denial, cleanup and a real Windows
read handle held across the first replacement attempt.

The earlier local release-candidate run recorded **450 passed and 6 skipped**
with Python 3.12.7. JavaScript recorded **52 passed**. The final coordinator
browser check again advanced one movie to contacts while its sibling awaited
mask review, and the Studio acquisition-to-review check passed. A fresh wheel
installation outside the checkout passed its public API, UI-resource, worker,
partial-timestamp and export checks. Both distribution archives passed Twine.

The overlapping final execution audit recorded **91 passed**, including the
separate actual Ultrack worker. It covers all-stage capability checks, missing
DINO dependencies, worker version/schema mismatch, portable saved paths,
Windows process handling and validated Apptainer cache/task mounts. The Windows
and Apptainer-specific branches still require their appropriate platform checks;
controlled command fixtures do not establish live cluster execution.

The first pull-request `Docker check <https://github.com/sthsci/CytotoxicVision/actions/runs/52503446660>`_
passed on both Linux x86-64 and ARM64, including saved review after restart,
offline cache reuse and a small synthetic-weight Cellpose training/reload check.
Final release checks must pass again on the final commit. Earlier overlapping
snapshots are retained below to distinguish development records from release evidence.

.. list-table:: Recorded development checks
   :header-rows: 1
   :widths: 24 44 32

   * - Check
     - Observed result
     - Interpretation and limit
   * - Main Python suite
     - Integration snapshot: 398 passed and 5 skipped on the local Python 3.12 environment.
     - Skips remain explicit. This is not a cross-platform release result.
   * - Masks, analysis and interactions
     - Subsequent focused run: 51 passed across selected masks, saved analysis, integration and interaction tests; 104 upstream btrack/Pydantic warnings.
     - These overlap the main suite and must not be added as independent test counts.
   * - Worker boundary and coordinator audit
     - Later focused snapshot: 61 passed and 1 skipped across worker, analysis jobs, candidate workflow, saved-analysis integration, selected masks and workflow runs; 112 upstream warnings.
     - Malformed arrays, geometry, settings and review claims are rejected even with matching hashes. Valid sibling jobs remain collectable. This run overlaps the suite above.
   * - Tracker integration
     - Real btrack and Trackpy calls, a real headless Fiji/TrackMate check, and four separate Ultrack checks in a compatible environment were recorded.
     - Synthetic inputs verify execution, topology and geometry constraints, not tracking accuracy in experimental movies.
   * - Browser workflow
     - Both the single-model btrack and actual multi-candidate Ultrack browser workflows passed. The complete workflow browser check also passed. Studio acquisition-to-review and grouped-dataset checks cover candidate selection, duplicate prevention, task counts and removal. Reporter review checks cover proposal inspection, saved observation state and export.
     - These checks use generated acquisitions and controlled reviews. They do not establish independent-user usability.
   * - Native macOS launcher
     - The application built, received an ad-hoc signature, passed its self-test and rendered on macOS.
     - This is not a notarised standalone distribution. Docker and platform details are recorded separately.
   * - Neural model smoke checks
     - Ten recorded executions cover ``cpsam``, ``cpsam_v2``, ``cpdino`` and ``cpdino-vitb`` on CPU and Apple MPS, plus StarDist ``2D_paper_dsb2018`` and ``2D_versatile_fluo`` on the available TensorFlow CPU device.
     - Exact versions, parameters and checkpoint hashes are recorded in ``docs/model-checks-3.0.json``. These synthetic executions do not measure segmentation accuracy or establish CUDA support.
   * - Scientific acceptance cases
     - Tests retain three simultaneous pair-specific episodes, one unique observed death, zero individual kill credits without attribution, and a reviewed zero-contact cell.
     - The observations are synthetic fixtures. No biological sensitivity, specificity or killing accuracy was measured.
   * - Selected boundaries
     - Saved/reopened corrections, alternative-contour undo, pixel locks, deleted-region protection, accepted split preservation in a real btrack rerun, stale comparison refusal and current-mask intensity traces passed.
     - Reruns cover the full field. New associations still need manual review.
   * - Export integrity
     - Calibrated TIFFs, original frame indices, histories and file hashes round-trip. A simulated write failure leaves no partial destination; stale masks or a changed analysis revision block export.
     - Validation concerns the recorded snapshots and test fixtures, not external data governance or every storage device.
   * - Remote execution
     - Local workers and controlled SSH/PBS/Slurm command fixtures exercise preparation, state, cancellation, retry and collection.
     - No live remote cluster validation is inferred from mocked scheduler commands. An authorised destination is needed for a live smoke check.

The tutorial generator also checks its three designed contact intervals against
the implemented mask-distance detector. Its reference shapes and reporter
transition are synthetic. A model availability report is not an inference test:
each Cellpose checkpoint, StarDist model and CPU/CUDA/MPS combination needs its
own executed result. See :doc:`docker` for the worker compatibility record.

Scientific validation protocol
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

No independent experimental contact or outcome ground truth was supplied for
these checks. Before drawing biological conclusions, calibrate on separate
movies or donors and evaluate on held-out material with independent annotations.
Measure boundary errors, identity switches, false and missed contacts, onset and
offset differences, death-observation disagreement and attribution disagreement.
Report the contributing movies, cells, frames and annotators, uncertainty and
denominators. Retain ambiguous cases and incomplete follow-up. The full protocol
and measurement definitions are in :doc:`interactions`.

Additional 3.0 checks
~~~~~~~~~~~~~~~~~~~~~~~

The complete workflows use actual optional backends when installed; absent
backends are reported or skipped rather than silently replaced. From a compatible
checkout environment:

.. code-block:: console

   python -m pytest -q tests/test_tracking.py tests/test_interactions.py
   python -m pytest -q tests/test_analysis.py tests/test_analysis_integration.py tests/test_selected_masks.py
   python -m pytest -q tests/test_worker.py tests/test_scheduler.py tests/test_analysis_jobs.py tests/test_candidate_workflow.py tests/test_workflow_runs.py
   python tests/run_analysis_checks.py
   python tests/run_studio_checks.py
   python tests/run_workflow_checks.py
   python examples/contact_tutorial.py new-synthetic-tutorial

The generated files go to the requested new directory or temporary test
workspaces. Browser artifacts use the ignored ``test-artifacts`` directory.
Real Fiji and Ultrack checks need their compatible installations. Follow
:doc:`docker` and :doc:`execution` for the exact worker setup.

Version 2.1.1
---------------

The `2.1.1 release commit <https://github.com/sthsci/CytotoxicVision/commit/0b3ba5794b87c2ceb3fa344b67f2afb3402cd6db>`_
passed the `editor and desktop checks <https://github.com/sthsci/CytotoxicVision/actions/runs/51093000260>`_
and `Docker checks on x86-64 and ARM64 <https://github.com/sthsci/CytotoxicVision/actions/runs/51093000353>`_.
The browser test downloaded both movies from PLOS, played the first,
switched to the second, compared six thresholds and opened the mask editor.

The :doc:`NK cell tutorial <demo>` uses two published MP4s. Both passed
the source checksum checks and decoded into 30 and 31 frames. We exported
masks for eight frames from each movie using the installed wheel.
The regression suite uses generated videos to check channel conversion, cancellation, offline
reuse, attribution and mask export. These checks do not measure accuracy.

Version 2.1.0
---------------

The `2.1.0 release commit <https://github.com/sthsci/CytotoxicVision/commit/cd414d34c3f1aefeeb6b770df2ae7d08e07d6a3a>`_
passed the `editor, tutorial and desktop checks <https://github.com/sthsci/CytotoxicVision/actions/runs/51082291557>`_
and the `Docker CPU checks <https://github.com/sthsci/CytotoxicVision/actions/runs/51082291607>`_
on both x86-64 and ARM64.

The acceptance checks below concern software behaviour. A lab adopting a
model still needs to assess its predictions against independent annotations
from its own instruments and specimens.

.. list-table::
   :header-rows: 1
   :widths: 22 43 35

   * - Stage
     - Evidence
     - Limit
   * - Acquisition
     - A local Nikon ND2 recording contained 101 time points and four
       channels. Three time points agreed with the ND2 reader. The copied
       file had the same checksum after processing. Generated OME-TIFF
       movies exercised grouping by donor and condition.
     - Zeiss CZI tests simulate multiple scenes and check that the reader
       imports. They do not cover real files from different microscopes.
   * - Image preparation
     - A synthetic intensity gradient with two equal bright objects tested
       the illumination estimate. Regression tests compare preview pixels
       with saved output and preserve the source image.
     - Shading correction is an estimate. Real gradients in fluorescence
       can resemble uneven illumination. Saturated pixels lose information.
   * - Segmentation and editing
     - Browser tests run watershed on three fields, open the original
       editor, save a review per donor and return to the catalogue. Tests
       also open the editor with empty labels. TIFF import checks preserve
       integer IDs above 65,535 and reject mismatched time axes.
     - The viewer handles 2D frames over time. A Z plane or projection must
       be selected. Object IDs do not establish tracks between frames.
   * - Model training
     - A two-epoch CPU test with cached Cellpose-SAM weights used three
       synthetic donors. It generated loss plots, compared the original and
       tuned checkpoints, verified the saved recipe and predicted one frame
       in each of three new fields without changing the reviewed projects.
     - The labels were synthetic workflow fixtures approved by the test
       script. Both models scored equally at the two IoU thresholds. This
       gives no estimate of the benefit of fine-tuning on experimental data.
   * - Installation
     - The Mac app ran in Docker. The model checks ran inference with
       Cellpose-SAM and StarDist on a test image.
       Tests exercise container sign-in, read-only input, saving a review,
       restarting, and reopening a standalone mask project.
     - The Mac launcher requires Docker Desktop and a local checkout.
       Container inference and training use the CPU.

Reproduce the checks
----------------------

From the project root, install the test extra in an isolated Python
environment. The browser checks also need Node.js and Chrome. The
``CV_BROWSER_CHANNEL=chromium`` environment setting selects a Playwright
Chromium installation instead.

.. code-block:: console

   python -m pip install -e ".[test,docs]"
   python -m pytest -q
   npm ci
   npm test
   python -m sphinx -W -b html docs/source build/site
   node tests/check_tutorial.cjs build/site/demo.html
   python tests/run_browser_checks.py
   python tests/run_studio_checks.py

Pass ``--nk-demo`` to ``tests/run_studio_checks.py`` to also test the
download and review workflow with the two PLOS movies. This option needs
internet access and stores the demo only in a temporary directory.

For a separate, resource-intensive check, install the Cellpose extra and
run the following command. The test can download the original SAM weights
and uses a temporary directory for its synthetic acquisitions and model.
It removes those temporary results when the run finishes.

.. code-block:: console

   python -m pip install -e ".[cellpose]"
   python tests/run_learning_checks.py

The Docker workflow tests CPU execution with synthetic weights, including
a training update and a checkpoint reload. The local test above exercises
pretrained weights. The two checks address different failure modes.

* `Browser and desktop tests <https://github.com/sthsci/CytotoxicVision/actions/workflows/tests.yml?query=branch%3Atest%2F2.1-studio>`_
* `Docker builds and smoke tests <https://github.com/sthsci/CytotoxicVision/actions/workflows/docker.yml>`_
