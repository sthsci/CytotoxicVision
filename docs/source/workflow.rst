Batch processing and session API
================================

A field is one image series or acquisition position. An editor project
represents one selection of time points from a field, with all source
channels and one or more editable mask layers.

Open a session
--------------

.. autofunction:: cytotoxicvision.demo.create_demo_experiment

.. autofunction:: cytotoxicvision.studio.launch_studio

.. autoclass:: cytotoxicvision.studio.StudioSession
   :members:

The session binds to a local loopback address. A remote notebook requires
a browser on the same host or a correctly configured notebook connection.
The built-in server is intended for a single user. Do not expose it as a
public service.

Specify the input to each mask layer
------------------------------------

.. list-table::
   :header-rows: 1
   :widths: 22 78

   * - Key
     - Meaning
   * - name
     - Unique layer label, such as ``"Nuclei"``. Defaults to Layer 1, Layer 2, etc.
   * - channel
     - Exact channel name or zero-based integer. Defaults to 0. A name is useful when channel order varies between files.
   * - steps
     - Ordered list of operations from ``Pipeline.steps``. An empty list uses the selected pixels directly.
   * - scope
     - ``"frame"`` uses the recipe independently on each frame. ``"series"`` fits one normalisation range on the selected time points within each field.
   * - method
     - ``"watershed"`` (default), ``"cellpose"``, ``"stardist"`` or ``"manual"``. Manual creates an empty mask.
   * - params
     - Dictionary of method-specific options described in :doc:`processing`. Omit for backend defaults.

.. code-block:: python

   layers = [
       dict(name="Nuclei", channel="Blue", method="stardist",
            params={"model": "2D_versatile_fluo", "prob_thresh": 0.5}),
       dict(name="Cells", channel="Green", method="cellpose",
            params={"device": "auto", "model": "cpsam"}),
   ]
   runs = cv.run_batch(experiment, experiment.select(donor="D01"), layers)

Use ``frames=range(0, 100, 2)`` for every second frame up to index 98.
Choose ``z=0`` for the first optical section, ``z="max"`` for a maximum
intensity projection or ``z="mean"`` for a mean projection. In a projected
project the raw view contains the projection. The acquisition retains all
original sections. Array coordinates use rows then columns. The editor can
display at most 16,777,216 pixels per plane.

.. autofunction:: cytotoxicvision.workflow.preview

   The three arrays use the same grid. The label array is zero when
   prediction is disabled. The selected frame can be outside the calibration
   range. Use the same frame list for calibration and the subsequent run.

.. autofunction:: cytotoxicvision.workflow.run_batch

   The result is a list of paths in selection order. Each directory
   contains ``project.json``, source pixels, starting labels, optional
   processed images and ``quality.json``. Progress events contain
   ``stage``, ``completed`` and ``total``. Counts restart in each field.
   Invalid input axes, channel names and frame ranges raise ValueError.
   A changed acquisition raises a conflict. Rescan it before writing a new run.
