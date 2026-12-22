Fine-tune Cellpose and compare models
=====================================

Does a model trained on corrected masks recognise cells in a new donor?
The answer depends on which images the model saw during training. Adjacent
frames often show the same cells. Holding out a few frames from a training
movie can make a model appear more accurate than it is on an unseen donor.

This guide uses one mask layer and its mapped image channel. Each example
is a two-dimensional image paired with an integer instance mask. The workflow
accepts corrected predictions from any segmentation method. Fine-tuning
and paired model comparison use Cellpose 4.

To practise with the :doc:`NK cell tutorial <demo>`, approve examples from
both movies and enter ``file`` in **Group by**. One movie shows CHP134
targets and the other shows K562 targets. Each cell line appears in only one recording,
so the effects of cell line and recording cannot be separated. These
movies lack donor labels and leave no independent test group. To compare the tuned and
original models, use an experiment with at least three independent groups.

Prepare the environment
-----------------------

Install the Cellpose extra in the environment that runs CytotoxicVision.
For the desktop interface, install both extras from the project root.

.. code-block:: bash

   python -m pip install ".[desktop,cellpose]"

Pretrained weights may download on first use. Only open local weights from
a trusted source. The training and validation images and their flow fields
must fit in memory. Model checkpoints can occupy several gigabytes each.
For a first run, use a small representative subset and set the checkpoint
interval at least as high as the number of epochs to retain only final weights.

Curate the reference masks
--------------------------

#. In **Mask editor**, inspect each candidate frame with the relevant image channel
   visible. Correct missed cells, merged instances, false detections and split
   cells. An object must have a distinct positive integer ID. Zero is background.
#. Set the status to **Looks correct** if the original prediction is acceptable or
   **Corrected** after making changes. Resolve any uncertain or incorrect object
   flags before saving. A genuinely empty frame is a useful negative example.
   Never approve an empty mask when cells are visible.
#. Select the runs in **Mask editor** and choose **Use selected runs**. In **Train**,
   enter a dataset name and select a common mask layer. Check that it
   describes the same population in every run. Choose only one reviewed
   version of each source frame.
#. Select the grouping variable and choose **Create dataset**. Check the three
   counts and expand **Dataset membership** before training. Save a new dataset
   after subsequent corrections. Earlier snapshots retain the labels used by
   their models.

Only the most recent saved revision of a frame and layer determines its
eligibility. Unsaved edits and the statuses *Unreviewed* and *Needs correction*
are excluded. The general-purpose export_training function can include
unreviewed frames, so its exports do not substitute for the curated dataset.

Choose the independent unit
---------------------------

.. list-table::
   :header-rows: 1
   :widths: 22 40 38

   * - Group by
     - What stays together
     - Question addressed
   * - donor
     - All fields and conditions for each donor
     - Does performance transfer to unseen donors?
   * - experiment
     - All fields sharing an experiment label
     - Does performance transfer to new acquisitions?
   * - file
     - Positions from the same source path
     - Does performance transfer to another source file?
   * - fov
     - All selected frames of one source field
     - Does performance transfer between fields?
   * - frame
     - Each frame separately
     - Suitable for exploratory checks only. Cells can recur across splits.

The donor and experiment options require matching group names in the run's
provenance. Group values refer to the acquisition metadata recorded at the time
of segmentation. Use unique identifiers across sessions. The batch workflow checks
source hashes and series numbers to identify exact copies. Re-encoding a
movie can change its hash. Verify the acquisition identities before splitting.

The **Split seed** controls group assignment. It does not guarantee identical
weights across hardware, library versions or repeat training runs. With three
or more groups, the automatic split reserves approximately one fifth of groups
for validation and one fifth for testing, with a minimum of one group in each.
Groups can contain different numbers of images. With two groups, one is used for
training and one for validation. An independent test comparison then requires
additional data.

Under **Manual assignments**, assign entire groups to training, validation or
testing. One practical design with four donors is shown below. The paths refer
to existing reviewed projects. The destination must be new.

.. code-block:: python

   from pathlib import Path
   from cytotoxicvision.training import training_dataset, train_cellpose
   from cytotoxicvision.evaluation import evaluate

   workspace = Path("CytotoxicVision")
   runs = [workspace / "segmentations" / name
           for name in ("run-01", "run-02", "run-03", "run-04")]
   pairs = training_dataset(
       runs, workspace / "training" / "annotations-01",
       group_by="donor", mask_layer=0,
       assignments={"D01": "train", "D02": "train",
                    "D03": "validation", "D04": "test"},
   )

The dataset contains TIFF pairs and a manifest. The manifest records the
original field, acquisition frame, editor revision, group, split, mapped
channel and file checksums. The default image source follows the preprocessing
choice for the selected mask layer. Display brightness and colour adjustments
do not alter these pixels.

Train and interpret the curves
------------------------------

In **Train**, select the dataset and give the model a new name. Choose
the same pretrained weights used for the baseline comparison. The example
below uses the original Cellpose-SAM model. Choose **Start training**.
Use **Show history** to reopen an earlier run.

.. code-block:: python

   run = train_cellpose(
       pairs, base_model="cpsam", name="cells-01",
       epochs=100, batch_size=1, learning_rate=1e-5,
       weight_decay=0.1, save_every=100, device="auto",
       normalize=True, progress=print,
   )

A training pass uses only the training split for gradient updates. CytotoxicVision
passes the validation split to Cellpose's test_data argument to measure loss
during fitting. The independent test split remains separate. If a preprocessing
recipe already sets the desired intensity scale, decide whether Cellpose should
normalise the image again. Use the same choice for training and inference.

The live chart shows interval-averaged training loss and sampled validation
loss when Cellpose emits progress logs. The saved history uses the returned
per-epoch training losses. Validation and learning rate measurements may be
sparse. Missing measurements appear as null in JSON and empty fields in CSV.
Cellpose can start with a zero learning rate during warm-up. A single epoch
therefore provides a limited check of the installation.

Falling training loss alongside rising validation loss can indicate overfitting.
Inspect the validation masks and repeat training with a different epoch count
if needed. Compare candidate settings using the validation data. After choosing
a model, evaluate it once on the independent test split. Repeatedly adjusting
parameters in response to test scores makes that split part of model selection.

Each completed run saves the following files under the dataset's
**models** directory, inside a subdirectory named after the model.

* **history.json** stores the base model, dataset identity, parameters, saved
  weights path, weights checksum, Cellpose version, loss measurements and
  the shared image preparation settings when available.
* **history.csv** stores one row per epoch. Epoch numbering begins at one.
* **loss.png** and **loss.svg** show training and validation loss.
* **models/** contains the final weights and any intermediate checkpoints.

Compare the same held-out images
--------------------------------

In **Compare & apply**, choose the dataset, trained weights and reference model.
Enter a new report name and choose **Evaluate test split**. Inspect each
**Test image** with **Show errors** enabled. The image shown for comparison
is the frozen model input, which may already be preprocessed.

.. code-block:: python

   report = evaluate(
       pairs,
       {"original": run["base_model"], "tuned": run["weights"]},
       pairs / "evaluation" / "comparison-01",
       iou_thresholds=(0.50, 0.75),
       normalize=run["normalize"],
   )
   for row in report["summary"]:
       print(row["model"], row["threshold"], row["ap"], row["fn"])

For each image, CytotoxicVision matches a prediction to at most one annotated
object. A match requires the area of intersection divided by the area of
union (IoU) to meet the threshold. At IoU 0.75, a greater fraction of the two
regions must coincide than at IoU 0.50.

The summary pools true positives (TP), false positives (FP) and false
negatives (FN) over the test images. Cellpose-style AP at a chosen threshold
is the fraction of successful matches among matches, extra predictions and
missed objects.

.. math::

   \mathrm{AP}_{\tau} = \frac{\mathrm{TP}_{\tau}}
   {\mathrm{TP}_{\tau} + \mathrm{FP}_{\tau} + \mathrm{FN}_{\tau}}.

Precision measures the fraction of predictions that matched. Recall measures
the fraction of annotated cells recovered. F1 is their harmonic mean when
defined. If both masks are empty, the frame contributes no counts and its rates
are undefined. These statistics assess segmentation agreement. They do not
measure tracking accuracy or cytotoxicity.

The report directory contains **comparison.json**, prediction and error TIFFs,
and four CSV tables. Inspect **summary.csv** for pooled performance,
**groups.csv** for the chosen split variable, **factors.csv** for each recorded
experimental variable and field, and **scores.csv** for individual images.
Large fields can dominate pooled results. Check donor-level results as well
when the aim is to generalise across donors.

Error overlays use the first IoU threshold. A potential split or merge is
flagged whenever a label overlaps pixels in multiple labels in the other mask. Even one shared
pixel can trigger a flag. Adjacent edges with no shared pixels do not. Inspect the outlines before acting.
Verify the name under **Tuned model** against the saved report.
Choose **Use tuned model on selection** for a specific group of fields.
**Apply to remaining fields** selects readable acquisitions without a saved
run, excluding known imported mask sources. A field with a run on just one
frame counts as processed. Select that field explicitly to segment the whole
movie. Check the list when images and labels share a directory.

CytotoxicVision checks the stored dataset and checkpoint against their
recorded checksums. It restores a shared channel, recipe, Z selection and
model normalisation when available. The automatic option stops if these
settings are ambiguous. In that case select the fields explicitly and review
the input configuration. Test a representative frame before **Run selection**.
Each new run retains a separate copy of its starting labels.

Reusing the training inputs on new fields
-----------------------------------------

The input channel, projection and preprocessing can change the prediction
even when the model weights stay the same. Check these settings against
the training data before processing the rest of an experiment.

When all contributing projects share a recipe, the dataset's
``manifest.json`` and the model's ``history.json`` store the same
``inference`` object. It contains the mask name (``name``), acquisition
channel (``channel_name``), Z plane or projection (``z``), normalisation
scope (``scope``) and ordered preprocessing operations (``steps``).
If several mask layers used the same channel, this name refers to the
original acquisition channel. The model's own ``normalize`` setting is
recorded separately in the history.

With series normalisation, the recipe preserves the percentile settings.
Each new field supplies its own intensity limits over the selected frames.
Use the same frame selection policy across fields. Fixed intensity limits
remain unchanged. If the training dataset was created with
``processed=False``, the saved list of operations is empty.

Older datasets can lack this information. If a recipe cannot be established
or contributing runs disagree, ``inference`` is null. Inspect the original
projects and verify the correct input manually before proceeding.

The example below uses the training result ``run`` from the previous example.
Replace ``D05`` with a donor in your own experiment. Inspect the first field
before running the same layer on more fields.

.. code-block:: python

   from cytotoxicvision import load_experiment, preview, run_batch

   experiment = load_experiment(workspace)
   recipe = run.get("inference")
   if not recipe:
       raise ValueError("Check the channel and preprocessing in the source projects")
   fields = experiment.select(donor="D05", error=None)
   if not fields:
       raise ValueError("No readable fields matched this donor")
   layer = {
       "name": recipe["name"],
       "channel": recipe["channel_name"],
       "steps": recipe["steps"],
       "scope": recipe["scope"],
       "method": "cellpose",
       "params": {"model": run["weights"], "normalize": run["normalize"]},
   }
   raw, processed, labels = preview(experiment, fields[0], layer, z=recipe["z"])

Once the preview is satisfactory, create new correction projects.
Earlier predictions and their saved edits remain available.

.. code-block:: python

   projects = run_batch(experiment, fields, [layer], z=recipe["z"])

Python API
----------

.. autofunction:: cytotoxicvision.training.training_dataset

.. autofunction:: cytotoxicvision.training.train_cellpose

.. autofunction:: cytotoxicvision.evaluation.instance_metrics

.. autofunction:: cytotoxicvision.evaluation.evaluate

Further reading
---------------

* `Cellpose training guide <https://cellpose.readthedocs.io/en/latest/train.html>`_
* `Cellpose Python API <https://cellpose.readthedocs.io/en/latest/api.html>`_
* `Cellpose training implementation <https://cellpose.readthedocs.io/en/latest/_modules/cellpose/train.html>`_
* `SciPy sparse bipartite matching <https://docs.scipy.org/doc/scipy/reference/generated/scipy.sparse.csgraph.maximum_bipartite_matching.html>`_
