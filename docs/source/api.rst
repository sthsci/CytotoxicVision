Python API reference
====================

Import the public interface with ``import cytotoxicvision as cv``. Each
entry below links to its signature, defaults, units and examples. The
desktop and browser interfaces call the same Python functions.

.. toctree::
   :maxdepth: 2

   acquisition_api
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
     - :func:`~cytotoxicvision.demo.create_demo_experiment`,
       :func:`~cytotoxicvision.studio.launch_studio`
   * - Transform a channel
     - :class:`~cytotoxicvision.preprocessing.Pipeline`,
       :func:`~cytotoxicvision.preprocessing.normalize`,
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
   * - Review an existing sequence
     - :func:`~cytotoxicvision.demo.create_demo`,
       :func:`~cytotoxicvision.project.create_project`,
       :func:`~cytotoxicvision.launch.launch`,
       :func:`~cytotoxicvision.launch.launch_desktop`,
       :func:`~cytotoxicvision.launch.open_napari`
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

.. code-block:: python

   import cytotoxicvision as cv

   root = cv.create_demo_experiment("microscopy-demo")
   experiment = cv.open_experiment(root)
   print(experiment.summary())
   records = experiment.select(condition="Control")
   recipe = cv.Pipeline().normalize().gaussian(sigma=1)
   cells = dict(name="Cells", channel="Blue", steps=recipe.steps,
                method="watershed", params={"min_distance": 6})
   raw, input_image, labels = cv.preview(experiment, records[0], cells, frame=0)
   print(cv.quality(labels))
   projects = cv.run_batch(experiment, records, [cells], frames=[0, 1])
   editor = cv.launch(projects[0])

Call ``editor.close()`` after saving your corrections. In a script,
keep the process running until review is complete. In a notebook, retain the
session handle. To work with real acquisitions, replace the first two lines
after the import with ``experiment = cv.open_experiment("path/to/images")``
and inspect ``experiment.records`` before choosing the channel and condition.
