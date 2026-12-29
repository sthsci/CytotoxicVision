Storage and reproducibility
=============================

The catalogue points to the original acquisitions. For a standard Python
experiment, the default output is
a new **CytotoxicVision** directory under the selected folder. To keep
even the catalogue outside the acquisition directory, specify a separate
workspace on the first and subsequent launches.

.. code-block:: console

   cytotoxicvision studio /data/images --workspace /analysis/run1

The native ``studio --demo raw`` command instead uses ``raw-analysis``
beside the dedicated tutorial directory. Keep ``provenance.json`` next to
the converted movies. It records the source URL, credit, conditions,
conversion time, frame counts and checksums. See :doc:`docker` for the
locations used by the Mac app and Compose.

The catalogue stores paths and annotations in the selected workspace. A local
execution profile keeps processing on that machine. An SSH, PBS or Slurm profile
can transfer the selected inputs listed in its preview to the configured worker.
Inspect that list before submission; model downloads are separate from data
transfer. See :doc:`execution` for authentication and recovery.

The catalogue stores paths and annotations locally. Treat any copied
workspace as potentially identifiable research data. Do not distribute
donor labels, file paths or raw images without appropriate permission.

.. list-table:: What to retain
   :header-rows: 1
   :widths: 34 66

   * - Location
     - Contents
   * - experiment.json
     - Source directory, group labels, field IDs, import settings, file sizes and modification times.
   * - catalogue.sqlite
     - Lock used when updating the catalogue. Refresh or reopen after another writer changes the catalogue.
   * - recipes
     - Saved layer choices, preprocessing parameters and backend options.
   * - segmentations
     - Independent project directories with source checksums, frame indices, selected Z, fitted recipe, software versions, starting masks and a review journal.
   * - analysis within a project
     - Frozen masks, tracking results, immutable analysis revisions, interaction reviews, optional selected-mask review projects and stage-job receipts.
   * - training
     - Frozen TIFF pairs, split membership and file checksums. Each dataset can contain multiple named models and evaluations.
   * - models and evaluation inside a dataset
     - Weights, loss histories, figures, prediction TIFFs, error maps and metric tables.

Record the software release, backend versions, model identity, preprocessing
settings, channel, projection, held-out groups and review criteria when
reporting results. A split seed reproduces the allocation for an unchanged
set of groups. It does not make neural training deterministic across devices.

Existing 1.x projects remain accessible through the editor. See the
`project format <https://github.com/sthsci/CytotoxicVision/blob/main/docs/data-format.md>`_
for array order, revision handling and export details.

Trace an edited mask to the acquisition
-----------------------------------------

The editor numbers stored frames from zero. A run using acquisition frames
10, 20 and 30 displays them at indices 0, 1 and 2. The example below
retrieves the original frame number and identifiers for the first exported
plane of a Studio run. Use the project path returned by
:func:`~cytotoxicvision.workflow.run_batch`.

.. code-block:: python

   import json
   from pathlib import Path
   import cytotoxicvision as cv

   project = projects[0]
   exported = cv.export_masks(project)
   manifest = json.loads(Path(exported["manifest"]).read_text(encoding="utf-8"))
   source = manifest["prediction_source"]["details"]
   stored = manifest["source_frame_indices"][0]
   print(source["source_path"], source["series"], source["source_frames"][stored])
   print(source["source_sha256"], manifest["mask_sha256"])

The project records the selected Z plane or projection and the original
layer configuration. When series normalisation is enabled,
``fitted_steps`` records the intensity limits measured for this particular
field. The original recipe retains the percentile choices for subsequent
fields. For imported masks, ``imported_masks`` records the TIFF path,
series and checksum. Independent editor projects can have different
provenance fields, depending on what the caller supplied.

Plan the model comparison
---------------------------

* Record the biological unit used for splitting. When comparing transfer
  to new donors, keep all fields, treatments and technical replicates from
  the same donor together.
* Freeze the approved examples before fitting. Preserve the dataset
  manifest and the referenced image and mask TIFFs together. Later
  corrections require a new dataset to affect a future training run.
* Compare the reference and tuned models on identical held-out images
  using the same normalisation and thresholds. Keep the validation curve
  separate from the final test results. Report the number of donors,
  fields, frames and annotated instances contributing to the comparison.
* Retain the weight files as well as the model names. Moving a workspace
  can invalidate absolute file paths in historical metadata. Check that
  saved checksums match the intended files before reusing a model.

See :doc:`learning` for the grouped split, the saved training curves and
the per-frame, per-group and pooled comparison tables.


Retain identity and interaction provenance
--------------------------------------------

Keep the original mask journal, analysis journal and selected-mask journal with
their referenced immutable arrays. Track IDs are population-specific and distinct
from segmentation labels. Store the correction decisions that changed a link or
boundary, not only the final coloured overlay.

For contact analyses, retain the exact detector formula and settings, raw signal
channel, background convention, calibration, acquisition indices and timestamp
availability. Report the review criteria for death, follow-up and attribution.
Concurrent episodes and missing boundaries remain part of the measurement.
A reviewed zero-contact history is different from an unreviewed history.

``analysis_manifest.json`` hashes the assembled export and records its source
revision. ``manifest.json`` specifies interaction-table columns and conventions.
Track-only exports intentionally omit contact and outcome conclusions. See
:doc:`interactions` for annotated table rows and :doc:`migration` for backup and
compatibility guidance.
