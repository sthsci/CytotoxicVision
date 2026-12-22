Validation record
=================

Version 2.1.1
-------------

The `2.1.1 release commit <https://github.com/sthsci/CytotoxicVision/commit/0b3ba5794b87c2ceb3fa344b67f2afb3402cd6db>`_
passed the `editor and desktop checks <https://github.com/sthsci/CytotoxicVision/actions/runs/51093000260>`_
and `Docker checks on x86-64 and ARM64 <https://github.com/sthsci/CytotoxicVision/actions/runs/51093000353>`_.
The browser test downloaded both movies from PLOS, played the first,
switched to the second, compared six thresholds and opened the mask editor.

The :doc:`NK-cell tutorial <demo>` uses two published MP4s. Both passed
the source checksum checks and decoded into 30 and 31 frames. We exported
eight-frame mask stacks from both movies using the installed wheel.
The regression suite
uses generated videos to check channel conversion, cancellation, offline
reuse, attribution and mask export. These checks do not measure accuracy.

Version 2.1.0
-------------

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
--------------------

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
