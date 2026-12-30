Execution profiles and recovery
===============================

Segmentation, tracking and interaction detection use the same headless task
format on a local computer, an SSH workstation, PBS or Slurm. A task contains
one population and one segmentation candidate, or one complete tracking or
interaction calculation. A scheduler submission may contain several tasks.

Keep raw acquisitions read-only. Prepared tasks contain only the selected
NumPy or JSON inputs and their SHA-256 checksums. Results are written to new
attempt directories. A failed attempt cannot replace a successful result.
An input revision check prevents an older calculation from being adopted over
newer corrections. Completed output remains available for comparison.

Complete saved workflows
------------------------

Studio's full-run controls assign candidate layers to populations A and B,
choose a pipeline and save a separate execution profile for each stage.
The preview counts computational tasks. Four movies with one candidate per
population require eight segmentation tasks, eight tracking tasks and four
interaction tasks. With two candidates per population, the combined pipeline
requires sixteen segmentation tasks, eight joint solves and four interaction
tasks. A scheduler array can contain several of these tasks.

``workflow_runs.prepare`` saves the plan without submitting it.
It checks every requested stage in its selected interpreter or container before
segmentation can start. These checks cover installed backend imports, DINO
dependencies, selected custom model files, writable output storage and the
CytotoxicVision version and task schema. Checks are repeated immediately before
the first submission. Stopping after masks omits checks for later stages.
Capability checks do not download weights or run inference; the response records
that distinction. Use the model verification control to test a checkpoint.
``workflow_runs.advance`` reconciles existing receipts, collects verified
outputs and submits eligible work. Studio runs these operations in a background
job and continues polling while work is active or its submission is unresolved.
After restarting Studio, select the saved run and continue reconciliation.
An existing receipt is inspected before any retry.

Each movie advances independently. In the review-first pipeline, tracking waits
for saved and approved mask revisions. In the combined pipeline, each
population's Ultrack solve starts when that population's candidates are
verified, even if the other population is still segmenting. Both track sets
must be approved before contact analysis starts. ``Approve and continue`` uses
the displayed analysis revision and rejects a concurrent editor's newer save.
Worker results enter the project as unreviewed results; submission and adoption
never approve masks, tracks or biological outcomes.

Choose ``stop_after="masks"`` or ``stop_after="tracks"`` to finish computation
at that stage. The result still requires scientific review. Existing single-stage
controls remain available. A review pause holds no compute allocation.
``collect(..., partial=True)`` retrieves only verified completed task outputs
while sibling tasks continue, including over SSH. Default collection still
requires a confirmed terminal state.

Local execution
---------------

The Python API below runs a threshold segmentation of a synthetic movie. It
requires ``cytotoxicvision[processing]`` in the selected Python environment.
The input must have explicit time, height and width axes (TYX).

.. code-block:: python

   from pathlib import Path
   import sys
   import numpy as np
   from cytotoxicvision import scheduler

   root = Path("synthetic-analysis").absolute()
   root.mkdir()
   images = np.zeros((4, 32, 32), dtype=np.uint16)
   images[:, 10:18, 12:20] = 200
   np.save(root / "images.npy", images)
   task = root / "segment-A"
   spec = scheduler.prepare_task(
       task, "segmentation", {"images": root / "images.npy"},
       options={"method": "threshold", "params": {"min_size": 1}},
       metadata={"input_revision": 1, "population": "A"},
       review_required=True,
   )
   profile = {"kind": "local", "python": sys.executable, "cpus": 2}
   print(scheduler.preview([task], profile, job_directory=root / "job"))
   receipt = scheduler.submit(root / "job", [task], profile)
   print(scheduler.status(root / "job")["state"])

Submission returns after starting a detached worker. Status and logs survive
closing the Studio or the submitting Python process. Poll ``status`` until the
job completes, then collect the checked result:

.. code-block:: python

   result = scheduler.collect(
       root / "job", current_revisions={spec["id"]: 1}
   )

The headless entry point is also available directly:

.. code-block:: console

   python -m cytotoxicvision.worker synthetic-analysis/segment-A

The worker checks a cancellation marker between segmentation frames and before
adopting a completed result. A model call or tracking solve already in progress
may need to finish before it reaches a safe cancellation point. Local CPU tasks
can run concurrently within the profile limit. Potential GPU inference is
queued on a workstation to avoid loading several models into one accelerator.

SSH workstations
----------------

Use an SSH host alias already configured on the computer that runs Studio.
The worker requires the same CytotoxicVision version and the selected optional
backend. Authentication stays with the host's SSH agent. Host verification is
mandatory: an unknown or changed host key stops submission. Keys, passphrases
and tokens are not stored in a profile or copied into an image.

.. code-block:: python

   profile = {
       "kind": "ssh", "host": "analysis-worker",
       "workdir": "/analysis/jobs", "python": "/opt/cv/bin/python",
       "cpus": 4, "memory_gb": 8, "max_concurrent": 2,
       "transfer": True,
   }
   plan = scheduler.preview([task], profile, job_directory=root / "remote-job")
   print(plan["files"])

The host and paths above are placeholders. Review the file list before enabling
``transfer``. Only the listed files and task scripts are sent. Each transfer is
verified at the destination. Existing different files are preserved, and the
transfer fails. A reconnect can reuse identical files.

To use data already available on the remote host, set ``data_root`` and map
``task-ID/input-name`` to its absolute remote filename in ``remote_inputs``.
The remote file must match the prepared input checksum. The source is read
without modification and copied into the remote task. The data root and every
workspace path reject symlinks that could escape their selected directory.

``collect`` retrieves completed numerical outputs and checks their hashes
before making them available locally. It does not replace current review
state. Pass the current input revision for each task when adopting results.
If the revision changed, the result is marked stale and is retained remotely.

PBS and Slurm
-------------

Profiles accept ``account``, PBS ``queue`` or Slurm ``partition``,
``walltime_minutes``, ``cpus``, ``memory_gb``, ``gpus``, ``max_concurrent`` and
an optional writable ``scratch`` directory. Set ``host`` for submission through
SSH, or omit it when Studio runs on an authorised submission host. Profile
values are validated separately from generated commands. Arbitrary shell
commands and additional scheduler directives are not accepted.

.. code-block:: python

   profile = {
       "kind": "slurm", "host": "cluster-login",
       "workdir": "/analysis/jobs", "python": "/opt/cv/bin/python",
       "partition": "cpu", "cpus": 4, "memory_gb": 8,
       "walltime_minutes": 30, "max_concurrent": 2, "transfer": True,
   }
   plan = scheduler.preview([task], profile, job_directory=root / "cluster-job")
   print(plan["script"])
   print(plan["argv"])

PBS uses ``qsub``, ``qstat`` and ``qdel``. Slurm uses ``sbatch``, ``squeue``,
``sacct`` and ``scancel``. Jobs use one-based array indices and a bounded number
of concurrent tasks. ``scheduler_dependencies`` accepts verified scheduler job
IDs and generates an ``afterok`` dependency. The relevant command interfaces
are documented in the `Slurm sbatch manual <https://slurm.schedmd.com/sbatch.html>`_
and `OpenPBS documentation <https://www.openpbs.org/Documentation.aspx>`_.

PBS and Slurm Apptainer profiles use ``runtime="apptainer"`` and an absolute path to a
versioned ``.sif`` image. The image must contain CytotoxicVision and the selected
backend. Supply an absolute ``model_cache`` path, for example
``/analysis/models``. The host control worker checks and prepares that cache,
then binds it to ``/models`` with explicit Cellpose and Keras cache settings.
This allows weights to persist outside a read-only SIF image. Symlinks and
Apptainer mount separators in cache paths are rejected.

The job directory and each local task directory are bound into the container;
``--nv`` is used for an allocated GPU task. Hardware checks are deferred on a
PBS or Slurm login host and run inside the allocated worker before processing.
Local and SSH workstation checks use the actual destination hardware.
Obtain the image from a tested OCI worker build using
``apptainer pull`` before submitting tasks. No Docker socket is mounted.
The login host also needs a minimal CytotoxicVision installation for checked
file transfer and status queries. ``python`` selects that host interpreter;
``worker_python`` selects the interpreter inside the image (default ``python3``).

Review gates and restart rules
------------------------------

A task may list prerequisite task IDs in ``dependencies``. Include those task
directories when previewing or submitting the next stage. Completed tasks are
skipped. A dependency with ``review_required=True`` also needs
``approve_task(directory, reviewer)`` after its outputs have been inspected.
Approval records refer to the exact input and output hashes. Tracking should
depend on the approved mask tasks in the review-first route. Interactions
should depend on both approved population track sets. A compute allocation
never waits for a reviewer: blocked tasks are not submitted.

``cancel(job_directory)`` records cancellation locally or invokes the native
scheduler command. ``retry(job_directory)`` is allowed only after a confirmed
failed or cancelled state. Verified successful tasks are preserved. Failed
attempts and their logs remain available.

An interrupted submission can leave an uncertain receipt. The next status
check queries the scheduler by its recorded job ID, or by the unique job name
when the reply was lost. Absence from the queue is insufficient evidence that
submission failed. Slurm accounting and PBS history must include every array
element before retry is allowed. If history is unavailable, retain the receipt
and ask the cluster operator to identify the job. Do not submit a duplicate.

The visible states are planned, submitted, running, ready to collect, awaiting
review, completed, failed, cancelled, stale and unknown. ``unknown`` preserves
an unresolved submission or connection failure; it is not a failure receipt.

Validation scope
----------------

The automated fixtures exercise a real local worker process, checked transfer
and collection through a controlled local substitute for SSH, cancellation,
retry, review gates, stale inputs, unsafe paths and simulated scheduler replies.
These tests do not establish compatibility with a particular cluster policy,
SSH installation, queue configuration, GPU or Apptainer installation. Run a
small authorised smoke task on each destination before a full analysis.
No biological accuracy estimate follows from the execution tests.
