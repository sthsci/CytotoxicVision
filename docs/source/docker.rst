Run the complete application locally
====================================

The application image packages the experiment catalogue, preprocessing,
segmentation, mask review, tracking, interaction review, training and export.
The Mac app displays the workspace in its own WebKit window. Starting Compose
from a terminal gives you a private link for a local browser. The default
image uses CPU inference. Execution profiles can send selected tasks to an
authorised worker after the transfer list has been reviewed.
No Python installation is needed on the host for the default application.
The first build needs internet access and several gigabytes of free disk space.
The ARM64 build compiles the pinned Higra dependency because its upstream
release does not publish a Linux ARM64 wheel. The btrack native library is
compiled from its pinned 0.7.0 source with Eigen 3.3.9; the published ARM wheel
does not contain that library. Scientific source code is unchanged. The build
omits the upstream Makefile's x86-specific ``-m64`` flag, and preserves the
btrack and Eigen licences in the image. Each pretrained model can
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

The Dockerfile pins Cellpose 4.3, StarDist 0.9.2, scikit-image 0.26,
PyTorch, TensorFlow and readers for TIFF, ND2 and CZI. Tracking uses btrack
0.7.0, Trackpy 0.7, Ultrack 0.7.1 and the actual Fiji TrackMate 7.14.0 Java
classes. The headless TrackMate classpath comes from official Maven artefacts;
its source dependency list and hashes are stored in the image. Pandas 2.3.3
is pinned for compatibility with the validated Ultrack adapter. The original
Cellpose-SAM weights are named ``cpsam``. Select ``cpsam_v2`` in the model
field to test the second checkpoint. ``cpdino`` and ``cpdino-vitb`` select
the two DINO models. Their pinned DINOv3 implementation is packaged separately
from its model weights and retains its own licence. Test each requested
checkpoint and device explicitly. Verification of one checkpoint does not
verify another. Keep the original model as the reference if your question is
how fine-tuning changes its performance.

The four Cellpose checkpoint downloads measured for this release are listed
below. GB means 1,000,000,000 bytes. These files occupy 4.025 GB together;
Python packages, the container image, temporary downloads and analysis data
need additional space. Recorded SHA-256 checksums are in
`the model-check record <https://github.com/sthsci/CytotoxicVision/blob/v3.0.0/docs/model-checks-3.0.json>`_.

.. list-table:: Measured Cellpose checkpoint files
   :header-rows: 1

   * - Checkpoint
     - Bytes
     - GB, rounded
   * - ``cpsam``
     - 1,233,587,898
     - 1.234
   * - ``cpsam_v2``
     - 1,233,586,851
     - 1.234
   * - ``cpdino``
     - 1,213,987,717
     - 1.214
   * - ``cpdino-vitb``
     - 343,599,997
     - 0.344

The cached StarDist weights occupy 5,771,480 bytes for
``2D_versatile_fluo`` and 5,717,448 bytes for ``2D_paper_dsb2018``, plus small
configuration files. Their compressed download sizes can differ from these
extracted sizes. Upstream checkpoint changes may also change download sizes;
record the files used for each analysis.

The launcher and terminal use a Docker volume named
``cytotoxicvision-models``. To prepare all four Cellpose checkpoints and both
fluorescence StarDist models before going offline, run the following
command after building the image.

.. code-block:: console

   docker compose run --rm studio warmup

If a download fails, check access to the model host and retry. Avoid
removing the model volume when shutting down. Fine-tuned weights, loss
curves, comparison reports and manual corrections are stored in the
analysis workspace. Back it up separately. Use only trusted checkpoints.

For native Apple acceleration, use a Python environment with supported MPS
models. Docker Desktop does not expose Apple MPS to Linux containers. The
default Docker build uses CPU inference and training. A separate CUDA worker
build is provided for Linux hosts with a supported NVIDIA driver and the
NVIDIA Container Toolkit; it requires validation on that destination. Training can require several gigabytes
of memory for the model, optimiser and training examples. Start with a
small dataset, one image per batch and a checkpoint interval at least
as long as the run.

For native Cellpose-DINO, install into a separate Python 3.12 environment.
The tested macOS ARM64 combination used Python 3.12.7, Cellpose 4.3,
PyTorch 2.16.0, Torchvision 0.29.2 and the following DINOv3 source commit.
Git must be installed for the source dependency. The native environment
passed its package consistency check and a cached ``cpdino`` CPU prediction
with the dependency versions shown below.

.. code-block:: console

   python3.12 -m venv .venv-cv3
   .venv-cv3/bin/python -m pip install "cytotoxicvision[cellpose,tracking]==3.0.0" "cellpose==4.3" "torch==2.16.0" "torchvision==0.29.2" "omegaconf==2.4.0" \
     "dinov3 @ git+https://github.com/facebookresearch/dinov3.git@6876159a11b4df116f30f667f8c9888617df0751" \
     "ftfy==6.3.1" "regex==2025.11.3" "scikit-learn==1.8.0" "submitit==1.5.3" "termcolor==3.4.0" "torchmetrics==1.8.2"
   .venv-cv3/bin/python -m pip check
   .venv-cv3/bin/python -m cytotoxicvision studio /path/to/images --workspace /path/to/analysis --browser

Replace the two example paths with your raw-image and analysis folders.
All four Cellpose checkpoints completed synthetic inference on CPU and MPS
with those core versions. Select the intended device and run **Test model**
for each checkpoint on your machine. DINOv3 carries its own
`DINOv3 Licence <https://github.com/facebookresearch/dinov3/blob/6876159a11b4df116f30f667f8c9888617df0751/LICENSE.md>`_;
CytotoxicVision's MIT licence does not replace its terms. This native route
uses the same separate model downloads described above.

See :doc:`demo` for the complete exercise and :doc:`learning` for a
donor-level split, loss interpretation and model comparison.

PNG and interactive scene exports
----------------------------------

The application image includes PyVista scene export. After approving current
tracks for both populations, export a PNG and a self-contained HTML snapshot
from the analysis view. The HTML viewer supports rotation, panning and zooming
without a server or network connection. The bundle also contains VTK geometry,
calibration, review state, software versions and file checksums. See
:doc:`scenes` for the export controls and interpretation limits.

Cell footprints preserve the measured XY masks. Their constant display
thickness does not measure cell depth. Contact proposals remain labelled as
proposals; exporting a figure does not approve them.

The base Python library does not install VTK. Add rendering to a native Python
environment with:

.. code-block:: console

   python -m pip install "cytotoxicvision[visualization]"

The ``all`` extra includes these packages. The container pins PyVista 0.49.3,
VTK 9.7.3, trame 4.0.0, trame-pyvista 0.3.8 and trame-vtk 2.11.17, along with
the synchronous export dependency ``nest-asyncio2`` 1.7.4. It uses Mesa EGL
software rendering without an X server or GPU. A native Linux installation
also needs EGL and Mesa runtime libraries; on Debian or Ubuntu these are
``libegl1``, ``libegl-mesa0`` and ``libgl1-mesa-dri``. The macOS application
uses the packaged Linux renderer through Docker.

Headless worker images
----------------------

The application and worker use the same scientific functions. Build the
application first, then the CPU worker from that exact local image:

.. code-block:: console

   docker compose build studio
   docker compose -f compose.yaml -f compose.workers.yaml --profile workers build worker-cpu
   docker compose -f compose.yaml -f compose.workers.yaml --profile workers run --rm worker-cpu /workspace/tasks/example

Use the actual prepared task path in place of ``/workspace/tasks/example``.
The task directory must contain its checked ``task.json`` and selected inputs.
Set ``CV_UID`` and ``CV_GID`` to your host user and group IDs on Linux, for example
``export CV_UID=$(id -u) CV_GID=$(id -g)``. Workers default to UID and GID 1000
and do not run as root. ``CV_MODELS_VOLUME`` selects a separate cache volume
when testing; its default is ``cytotoxicvision-models``.
The workspace remains writable, while the container filesystem is read-only.
The worker has no published port and no Docker socket. The image includes the
same backend versions as Studio, so stages can be moved without changing their
numerical implementation. See :doc:`execution` for task and profile settings.

The local image tags are ``cytotoxicvision:3.0.0`` and
``cytotoxicvision-worker:3.0.0-cpu``. Use an immutable tested release tag or
image digest for a reproducible analysis. These local build commands do not
publish an image to a registry.

On a compatible NVIDIA host, build and run ``worker-cuda`` with the ``cuda``
Compose profile. This target installs the CUDA 12.8 PyTorch 2.10.0 wheels.
The variant is configured separately from the default CPU worker. Do not use
it on a Mac or infer CUDA availability from a successful CPU image build.

.. code-block:: console

   docker compose -f compose.yaml -f compose.workers.yaml --profile cuda build worker-cuda
   docker compose -f compose.yaml -f compose.workers.yaml --profile cuda run --rm worker-cuda /workspace/tasks/example

For a cluster that uses Apptainer, create a SIF from the tested worker image on
an authorised build host. The following example uses the local Docker daemon;
the worker itself never receives access to its socket:

.. code-block:: console

   apptainer build cytotoxicvision-worker.sif docker-daemon://cytotoxicvision-worker:3.0.0-cpu

Set the profile's ``model_cache`` to a dedicated writable host directory,
for example ``/analysis/models``. The worker binds this persistent cache to
``/models`` for Cellpose and StarDist weights. Local task directories are
explicitly mounted alongside the job manifest; cached weights stay outside
the read-only SIF image.

Record the image hash alongside the analysis. Select the SIF in a PBS or Slurm
execution profile and run a short smoke job before a full analysis. The cluster
must permit the selected runtime, filesystem mounts and resource request.

SSH from a container
--------------------

Native Python Studio uses the host's existing SSH configuration and agent.
To use an agent from Docker, add the optional ``compose.ssh.yaml`` file. Set
``SSH_AUTH_SOCK`` to the host agent socket, ``CV_SSH_CONFIG`` to an explicitly
selected host-alias configuration, and ``CV_SSH_KNOWN_HOSTS`` to the verified
known-hosts file. The configuration must identify the same trusted destination
as the saved execution profile.

.. code-block:: console

   docker compose -f compose.yaml -f compose.ssh.yaml up --build

This mounts the selected configuration read-only and forwards the agent socket.
It does not copy a private key into the container, workspace or image. Host-key
verification remains enabled. A missing socket, configuration or host key
stops the request. Docker Desktop may require its documented SSH-agent socket
path instead of the shell's socket path; check that path on the chosen host.

Build and validation checks
----------------------------

The image build performs offline synthetic checks of import, thresholding,
StarDist construction, all four real trackers and the Ultrack candidate route.
It also reopens a completed headless task and verifies its output checksums.
The scene check renders a real PNG and interactive HTML with networking
disabled, reopens the VTK geometry and verifies the exported checksums.
These checks do not download research data or pretrained model weights.
The Docker workflow runs on Linux x86-64 and ARM64 runners when triggered,
then exercises review persistence across a container restart. Consult the
release validation record for workflow runs that actually passed.

Pretrained-model inference, CUDA, live SSH, PBS, Slurm and Apptainer need their
own checks. Successful script generation is not a live scheduler validation.
The scientific limits and required independent annotations are documented in
:doc:`checks`.
