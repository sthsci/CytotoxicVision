Migration and saved data
==========================

Existing schema-1 editor projects remain readable. Tracking and interactions
add a separate analysis journal and immutable arrays without rewriting imported
pixels. Single-layer projects remain useful for mask review; two configured
populations are needed for interaction analysis.

Close the application and back up the whole project before changing its software
environment. Keep acquisition files, the workspace, original and selected-mask
journals, analysis revisions and job receipts together. A TIFF export is a
snapshot, not a replacement for the editable project.

* `Migration from 2.1.1 <https://github.com/sthsci/CytotoxicVision/blob/main/docs/migration-3.0.md>`_
  covers opening existing projects, review gates and older-version limits.
* `Project and sidecar format <https://github.com/sthsci/CytotoxicVision/blob/main/docs/data-format.md>`_
  describes stored axes, calibration, immutable revisions and job inputs.
* :doc:`interactions` specifies every exported table and its missing-value rules.
* :doc:`analysis_api` documents commands for approved track-only exports and
  reviewed or diagnostic interaction exports.
* :doc:`execution` covers durable jobs and collection after interruptions.

The original 2025 notebook pipeline and its citation remain separate historical
material. A new software release or archive DOI is not evidence of biological
validation. See :doc:`checks` for the executed checks and remaining limits.
