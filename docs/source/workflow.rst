Batch processing and session API
================================

A field is one image series or acquisition position. An editor project
represents one selection of time points from a field, with all source
channels and one or more editable mask layers.

Open a session
--------------

.. autofunction:: cytotoxicvision.ctc.create_ctc_demo

Use a dedicated directory for the two movies. Keep the catalogue, analysis
outputs and any local ZIP outside it. The importer checks the two movie
checksums against ``Fluo-N2DL-HeLa/provenance.json`` on reuse. An incomplete
import, modified movie or unrelated file can raise ``FileExistsError``.
Preserve your existing files and choose an empty destination if necessary.

After reading the :ref:`CTC conditions <ctc-source>`, you can use the
original training ZIP offline. This example assumes the ZIP is already in
the current directory. To download it from the organisers instead, omit
``archive``. A download failure raises ``OSError``. An invalid archive or
an incompatible frame raises ``ValueError``.

.. code-block:: python

   import cytotoxicvision as cv

   def report(event):
       if event["completed"] == event["total"] and event["total"]:
           print(event["stage"], event["completed"])

   root = cv.create_ctc_demo("raw", archive="Fluo-N2DL-HeLa.zip", progress=report)
   experiment = cv.open_experiment(root, workspace="raw-analysis", folder_levels=["dataset"])
   if not experiment.records:
       experiment.rescan()
   print(experiment.summary())
   session = cv.launch_studio(experiment, ctc_demo=True)

If Studio previously created an empty catalogue while waiting for a
download, call ``experiment.rescan()`` after importing the archive from
Python. The **Download movies** button performs this rescan automatically.

.. autofunction:: cytotoxicvision.studio.launch_studio

.. autoclass:: cytotoxicvision.studio.StudioSession
   :members:

A native session binds to a local loopback address. Use ``session.url``
to open a second view on the same machine. The server is intended for a
single user. Keep the session open while using the interface. Save changes
before calling ``session.close()``. In the Docker edition, use the local
address supplied by Compose or the Mac app's built-in window. The studio
and editor share one port.

For offline software tests, the following fixture generator creates a
small experiment with known folder labels. Its fields are artificial and
provide no evidence about segmentation accuracy.

.. autofunction:: cytotoxicvision.demo.create_demo_experiment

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
     - ``"watershed"`` (default), ``"threshold"``, ``"cellpose"``, ``"stardist"``, ``"manual"`` or ``"import"``. Manual creates an empty mask. Import reads separate TIFF labels.
   * - params
     - Dictionary of method-specific options described in :doc:`processing`. Omit for backend defaults.

Compare thresholds on one image
-------------------------------

The following example uses the first movie from :doc:`api`. It applies
percentile normalisation once and tests the same six algorithms as the
**Compare thresholds** button. The number of objects can increase when a
single nucleus breaks into fragments. Inspect the outlines at both ends
of the selected interval before committing to a method.

.. code-block:: python

   import cytotoxicvision as cv

   experiment = cv.load_experiment("raw-analysis")
   first, = experiment.select(path="Fluo-N2DL-HeLa/01.ome.tif", error=None)
   recipe = cv.Pipeline().normalize()
   for t in (0, 7):
       image = recipe.apply(experiment.read(first["id"], frame=t)[0])
       for algorithm in ("otsu", "yen", "li", "isodata", "triangle", "mean"):
           labels = cv.segment(image, method="threshold", algorithm=algorithm)
           print(t, algorithm, cv.quality(labels)["count"])

Use one layer per prediction method to review alternatives in a single
project. This example needs the Cellpose and StarDist extras. Both models
can download weights on first use. Open **Models** and choose **Test model**
to check that a backend can make a prediction. Assess accuracy separately
on reviewed examples.

.. code-block:: python

   layers = [
       dict(name="StarDist nuclei", channel="H2B-GFP", method="stardist",
            params={"model": "2D_versatile_fluo", "prob_thresh": 0.5}),
       dict(name="Cellpose nuclei", channel="H2B-GFP", method="cellpose",
            params={"device": "auto", "model": "cpsam"}),
   ]
   runs = cv.run_batch(experiment, [first], layers, frames=range(8))

Choose the method explicitly when moving between APIs. A standalone call
to ``cv.segment(image)`` uses Cellpose. A layer without a method in
``cv.run_batch`` uses watershed. The batch options ``manual`` and ``import``
operate on whole fields and are unavailable in ``cv.segment``.

For a movie with 100 frames, use ``frames=range(0, 100, 2)`` for every
second frame up to index 98. The corresponding **Batch frames** entry is
``0:100:2``. The tutorial uses ``0:8``, equivalent to ``frames=range(8)``.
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

Correct illumination before segmenting
--------------------------------------

In **Process & segment**, choose a source channel. **Even illumination**
replaces the current layer's recipe with illumination correction followed
by percentile normalisation. **Local contrast** uses normalisation followed
by adaptive histogram equalisation. **Denoise** uses normalisation followed
by Gaussian smoothing. Confirm the replacement if the layer already has
steps. Use **+ Add** to append an individual operation instead.

For a movie in which illumination falls off near the corners, compare the
raw and processed views in several fields. The two views have independent
display ranges. Check their histograms as well as the visual contrast.
Inspect dim cells, crowded areas and empty background before processing
the batch. With **Selected series**, include exactly one percentile or
min–max normalisation step. Each field supplies its own range. The
illumination estimate still changes from frame to frame.

.. code-block:: python

   import cytotoxicvision as cv

   experiment = cv.load_experiment("raw-analysis")
   movies = experiment.select(dataset="Fluo-N2DL-HeLa", error=None)
   recipe = cv.Pipeline().illumination_correction(sigma=40, max_gain=2).normalize()
   layer = dict(name="Nuclei", channel="H2B-GFP", steps=recipe.steps,
                scope="series", method="watershed", params={"min_distance": 6})
   frames = [0, 2]
   raw, processed, labels = cv.preview(experiment, movies[0], layer,
                                       frame=2, frames=frames)
   print(cv.quality(labels))
   projects = cv.run_batch(experiment, movies, [layer], frames=frames)

For a direct correction on a single plane, use
``cv.illumination_correction(raw, sigma=40, max_gain=2)``. This returns
the corrected intensities before percentile scaling. See
:func:`~cytotoxicvision.preprocessing.illumination_correction` for the
assumptions and parameter units.

.. _import-label-tiff:

Import masks predicted elsewhere
--------------------------------

An existing segmentation can enter the same correction and training
workflow as a new prediction. Each cell needs its own positive integer
label within a frame. Background is zero. Use a TIFF of integer IDs in
the range 0 to 4,294,967,295. Probability maps, rendered outlines and
Cellpose ``_seg.npy`` dictionaries require conversion first. A binary TIFF
containing only 0 and 1 assigns every foreground pixel to the same object.

#. Put the label TIFF in the indexed source tree. For a read-only source,
   prepare a separate folder containing copies of the image and labels.
   Use **Import settings** and **Rescan** to index newly added files.
#. In **Experiment**, click the acquisition filename. Under **Current
   field**, choose **Import existing masks**. This selects a single source
   acquisition. Choose the source image channel used to assess the masks.
#. In **Process & segment**, select **Import label TIFF** if necessary.
   Choose the **Label TIFF** and **Label channel**. The label channel is
   independent of the source image channel.
#. Select **Preview masks**. Verify frame order, orientation, registration
   and the Z selection against the raw image. Confirm that contours
   surround the intended population. Matching image dimensions alone
   cannot establish alignment.
#. Choose **Import & edit masks** to create a new project and open it
   in the editor. The input TIFF remains unchanged. See :doc:`editor` for
   the review and export procedure.

The Python example below assumes one series each in two matching files.
The files are in a source directory named ``paired``. Each contains two
or more time points. For an ambiguous stack, first assign TIFF axes as
described in :doc:`import`.

.. code-block:: python

   import cytotoxicvision as cv

   experiment = cv.open_experiment("paired")
   movie, = experiment.select(path="D01/control/movie.ome.tif", series=0, error=None)
   masks, = experiment.select(path="D01/control/labels.ome.tif", series=0, error=None)
   layer = dict(
       name="Nuclei",
       channel=0,
       method="import",
       params={"source": masks["id"], "channel": 0},
   )
   raw, processed, labels = cv.preview(experiment, movie, layer, frame=1)
   print(cv.quality(labels))
   project, = cv.run_batch(experiment, [movie], [layer], frames=[0, 1])
   editor = cv.launch(project)

Pass the source record's ``id`` under ``params["source"]``. The outer
``channel`` refers to the acquisition. The inner ``channel`` selects
an integer mask channel and defaults to zero. The raw and label series
must match in total frame count and spatial dimensions, even for a subset
of frames. A label stack with multiple Z planes must match the source
depth and use the same integer Z index. For a mean or maximum projection,
provide a single label plane per time point aligned to the projection.
CytotoxicVision never projects instance IDs.

Import one acquisition per call. For several populations, add one layer
per label channel. Preprocessing applies to the image channel only. The
project records the label path, series and checksum alongside the image
provenance. A later run creates a new project with its own review history.

Compare models on matched fields
--------------------------------

A comparison needs approved examples from at least three independent
groups. The two CTC recordings provide training and validation groups
only. In a study with several wells per donor, group by donor to evaluate
transfer to other donors. Use the validation split for
model selection and reserve the test split for the final comparison.
The :doc:`learning` guide describes how to create the dataset and
fine-tune a model.

In **Compare & apply**, choose the dataset and its tuned model. Set
**Reference model** to the original weights used for fine-tuning, then
choose **Evaluate test split**. Inspect the same field and frame in all
four panels. The input may already be preprocessed. **Show errors** uses
the first intersection-over-union threshold. Check **By group** for
differences across fields, donors or conditions.

The following example uses ``pairs``, the directory returned by
``cv.training_dataset``, and ``run``, the dictionary returned by
``cv.train_cellpose``. Use a fresh output directory for every comparison.

.. code-block:: python

   comparison = cv.evaluate(
       pairs,
       {"original": run["base_model"], "tuned": run["weights"]},
       pairs / "evaluation" / "matched",
       normalize=run["normalize"],
       iou_thresholds=(0.5, 0.75),
   )
   for row in comparison["groups"]:
       print(row["group"], row["model"], row["threshold"], row["ap"])

Both models receive the same frozen input images and inference settings.
Compare the scores at the same threshold within each group. A change in
pooled performance can be dominated by a large field. Report the number
of independent groups alongside the number of frames. If only one donor
was held out, the comparison describes that donor and cannot establish
the range of performance between donors.

To apply the chosen model, select raw fields in **Experiment** and choose
**Use tuned model on selection** in **Compare & apply**. A shared training
recipe restores the source channel, Z selection, preprocessing steps and
scope. Check the batch frame range and model-specific thresholds again.
The model's normalisation setting is restored separately. If the dataset
contains conflicting recipes, configure the inputs manually and inspect a
preview. **Apply to remaining fields** requires a shared training recipe
and selects unprocessed fields across the catalogue. Check for unrelated
TIFFs, especially unused label files, before running the batch.
