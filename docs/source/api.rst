Python API reference
====================

Import the public interface with ``import cytotoxicvision as cv``. The
desktop and browser interfaces call the same analysis functions. A Python
script can continue from a saved experiment or a corrected project without
opening a graphical session.

.. toctree::
   :maxdepth: 2

   acquisition_api
   analysis_api
   processing
   workflow
   learning

Choose a starting point
-----------------------

.. list-table::
   :header-rows: 1
   :widths: 32 68

   * - Task
     - Entry points
   * - Organise local data
     - :func:`~cytotoxicvision.experiment.open_experiment`,
       :func:`~cytotoxicvision.experiment.load_experiment`,
       :class:`~cytotoxicvision.experiment.Experiment`
   * - Try the graphical workflow
     - :func:`~cytotoxicvision.nk.create_nk_demo`,
       :func:`~cytotoxicvision.demo.create_demo_experiment`,
       :func:`~cytotoxicvision.studio.launch_studio`
   * - Transform a channel
     - :class:`~cytotoxicvision.preprocessing.Pipeline`,
       :func:`~cytotoxicvision.preprocessing.normalize`,
       :func:`~cytotoxicvision.preprocessing.illumination_correction`,
       :func:`~cytotoxicvision.preprocessing.unmix_channels`
   * - Predict instances
     - :func:`~cytotoxicvision.segmentation.backend_info`,
       :func:`~cytotoxicvision.segmentation.segment`,
       :func:`~cytotoxicvision.segmentation.clear_model_cache`
   * - Measure predicted objects
     - :func:`~cytotoxicvision.segmentation.quality`,
       :func:`~cytotoxicvision.segmentation.objects`
   * - Repeat over time and fields
     - :func:`~cytotoxicvision.workflow.preview`,
       :func:`~cytotoxicvision.workflow.run_batch`
   * - Import predictions from another program
     - :ref:`import-label-tiff` for a field in the catalogue, or
       :func:`~cytotoxicvision.project.create_project` for independent image and label arrays
   * - Review an existing sequence
     - :func:`~cytotoxicvision.demo.create_demo`,
       :func:`~cytotoxicvision.project.create_project`,
       :func:`~cytotoxicvision.launch.launch`,
       :func:`~cytotoxicvision.launch.launch_desktop`,
       :func:`~cytotoxicvision.launch.open_napari`
   * - Track cells and review interactions
     - :class:`~cytotoxicvision.analysis.AnalysisStore`,
       :func:`~cytotoxicvision.tracking.track`,
       :func:`~cytotoxicvision.interactions.detect`,
       :func:`~cytotoxicvision.interactions.review`; see :doc:`analysis_api`.
   * - Run a prepared stage elsewhere
     - :doc:`execution` describes the shared task, scheduler and worker APIs.
   * - Retrieve edited masks
     - :func:`~cytotoxicvision.exports.export_masks`,
       :func:`~cytotoxicvision.exports.export_training`
   * - Create a model
     - :func:`~cytotoxicvision.training.training_dataset`,
       :func:`~cytotoxicvision.training.train_cellpose`
   * - Compare with a reference
     - :func:`~cytotoxicvision.evaluation.instance_metrics`,
       :func:`~cytotoxicvision.evaluation.evaluate`

A first analysis
----------------

This example repeats the :doc:`NK cell tutorial <demo>` from Python.
Run ``python -m pip install ".[processing]"`` in the project root.
The first call downloads two :ref:`CC BY 4.0 movies <nk-source>` from
PLOS (about 1.5 MB) and converts them into OME-TIFF stacks. To use
local MP4 files instead, see :doc:`workflow`.

.. code-block:: python

   import cytotoxicvision as cv

   root = cv.create_nk_demo("nk-demo")
   experiment = cv.open_experiment(root, workspace="nk-demo-analysis", folder_levels=["dataset"])
   if not experiment.records:
       experiment.rescan()
   first, second = experiment.select(error=None)
   print(first["shape"], first["channels"])
   targets = dict(name="Targets", channel="Green excess", steps=cv.Pipeline().normalize().steps,
                  method="threshold", params={"algorithm": "otsu"})
   raw, processed, labels = cv.preview(experiment, first, targets, frame=0)
   print(cv.quality(labels))
   project, = cv.run_batch(experiment, [first], [targets], frames=range(8))
   editor = cv.launch(project)

Call ``editor.close()`` after saving corrections. A script must stay
running until review is complete. In a notebook, retain the session
handle. For your own images, call ``cv.open_experiment("path/to/images")``
and inspect ``experiment.records`` before choosing the channel, file and
frame range. Each call to ``cv.run_batch`` creates new projects.
