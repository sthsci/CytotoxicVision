Storage and reproducibility
===========================

The catalogue points to the original acquisitions. The default output is
a new **CytotoxicVision** directory under the selected folder. To keep
even the catalogue outside the acquisition directory, specify a separate
workspace on the first and subsequent launches.

.. code-block:: console

   cytotoxicvision studio /data/images --workspace /analysis/run1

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
