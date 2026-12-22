Run the complete application locally
====================================

CytotoxicVision 2.1.1 packages the experiment catalogue, preprocessing,
prediction, mask editor, training and evaluation in one Docker image. The
Mac app displays the workspace in its own WebKit window. Starting Compose
from a terminal gives you a private link for a local browser. Processing
runs on the local CPU.
No Python installation is needed on the host. The first build needs internet
access and several gigabytes of free disk space. Each pretrained model can
also download weights the first time it runs.

Download and extract the
`current source archive <https://github.com/sthsci/CytotoxicVision/archive/refs/heads/main.zip>`_.
Keep the folder containing ``compose.yaml`` and the ``macos`` directory together.
For a Python desktop installation without Docker, follow :doc:`demo`.

On a Mac
--------

Install and start Docker Desktop. If the checkout already contains
``local-data/CytotoxicVision.app``, double-click it in Finder. Leave it in
that directory so that it can find the accompanying Docker configuration.
For a fresh checkout with Apple's command line developer tools installed,
run ``bash macos/build.sh`` once from the repository root. This generates a
local app for that Mac. The project does not distribute a notarised installer.

* **Try demo** opens :doc:`the NK cell tutorial <demo>`. Review the
  :ref:`movie credits and licence <nk-source>` before choosing **Download
  movies · 1.5 MB**. The app stores the recordings in
  ``local-data/docker-demo/nk-demo`` and saves runs in
  ``local-data/docker-demo/nk-demo-analysis``. Reopen the demo to reuse them.
* **Open experiment** accepts a folder of raw acquisitions. The launcher
  mounts it read-only and creates a separate analysis folder under
  ``local-data/experiments``. A stable identifier distinguishes source folders
  with identical names. Reopening the same path selects the same workspace.
* **Open mask project** opens a previous correction project directly. Choose
  the directory that contains ``project.json``, ``images.npy`` and ``masks.npy``.
  This folder must be writable because corrections and exports belong to it.
* **Show output** reveals your analysis folder in Finder. Use **Project
  chooser** to return to the launcher and **Resume workspace** to return
  to the running session. Save edits and let active jobs finish before
  switching experiments. Choose **Stop** to shut down the local server.
  Closing the window leaves the container running.

Docker Desktop must have access to the selected folder. If an external drive
is unavailable, reconnect the drive before reopening its experiment.
Use **Import settings** to rescan when the contents change.

On other computers or from a terminal
-------------------------------------

Use Docker with the Compose plugin and Linux containers. Open a terminal
at the root of this checkout and start the demonstration.

.. code-block:: console

   docker compose up --build

Open the local sign-in link printed after startup. It contains a random
session credential. Keep the link private. The service binds to
``127.0.0.1:8765``. The Mac app uses a separate Compose project on
``127.0.0.1:8767``. Open a given analysis workspace in only one session
at a time so that two editors cannot overwrite one another's changes.
Stop with Ctrl+C. To resume, run the same command and use the new link.

For real data, choose a different analysis directory for **each** raw folder.
The following examples use placeholder paths. Create the output directory
first so that the container can save files under its owner's account.

.. code-block:: bash

   mkdir -p "$HOME/Analysis/Experiment-A"
   CV_DATA="$HOME/Microscopy/Experiment-A" \
   CV_WORKSPACE="$HOME/Analysis/Experiment-A" docker compose up --build

In Windows PowerShell, set the same environment variables before starting
Compose. Use a new terminal when returning to the demo.

.. code-block:: powershell

   $env:CV_DATA = "D:\Microscopy\Experiment-A"
   $env:CV_WORKSPACE = "D:\Analysis\Experiment-A"
   New-Item -ItemType Directory -Force $env:CV_WORKSPACE
   docker compose up --build

The browser displays the container paths ``/data`` and ``/workspace``.
They refer to those two folders on your computer. Without these variables
the terminal demo opens the :doc:`NK cell tutorial <demo>`. After you
choose **Download movies · 1.5 MB**, it stores the recordings in
``local-data/docker/nk-demo`` and analysis in ``local-data/docker/nk-demo-analysis``.
To open a standalone editor
project, set ``CV_MODE=editor`` and ``CV_WORKSPACE`` to its directory, leaving
``CV_DATA`` unset. The terminal and Mac demo have separate project directories.

Check the models
----------------

Open **Models** in the header. An installed package can still lack its
pretrained weights. **Test model** runs a default prediction on a generated
image. The check can take longer on first use. It does not use any
experimental image. **Verified** means this prediction completed in the
current session. Inspect an actual frame in **Process & segment** before
running the whole experiment.

The Docker build includes Cellpose 4.3, StarDist 0.9.2, scikit-image 0.26,
PyTorch, TensorFlow and readers for TIFF, ND2 and CZI. The original
Cellpose-SAM weights are named ``cpsam``. Select ``cpsam_v2`` in the model
field to test the second checkpoint. Keep the original model as the
reference if your question is how fine-tuning changes its performance.

The launcher and terminal use a Docker volume named
``cytotoxicvision-models``. To prepare both SAM checkpoints and both
fluorescence StarDist models before going offline, run the following
command after building the image.

.. code-block:: console

   docker compose run --rm studio warmup

If a download fails, check access to the model host and retry. Avoid
removing the model volume when shutting down. Fine-tuned weights, loss
curves, comparison reports and manual corrections are stored in the
analysis workspace. Back it up separately. Use only trusted checkpoints.

For acceleration, use a native Python installation compatible with the
computer's hardware. The Docker build uses CPU inference and training on
both Intel/AMD and ARM machines. Training can require several gigabytes
of memory for the model, optimiser and training examples. Start with a
small dataset, one image per batch and a checkpoint interval at least
as long as the run.

See :doc:`demo` for the complete exercise and :doc:`learning` for a
donor-level split, loss interpretation and model comparison.
