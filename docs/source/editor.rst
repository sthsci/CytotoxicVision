Review and export masks
=======================

Choose the entry point that matches the data already available.

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Starting point
     - How to open the editor
   * - A completed Studio run
     - In **Mask editor**, select **Edit masks** for the desired run. The
       matching control in **Experiment** opens the latest run for the field.
   * - An acquisition without masks
     - Under **Current field**, select **Annotate from scratch**. Check the
       image channel and time range, then choose **Create & edit masks**.
   * - A separate label TIFF
     - Select **Import existing masks** for the acquisition and follow
       :ref:`import-label-tiff`.
   * - A self-contained editor project
     - Open the directory containing ``project.json`` with ``cv.launch``.
       Studio also lists project directories under
       ``<workspace>/projects/`` in **Existing editor projects**.

Studio runs appear in the table used to assemble a training dataset.
An independent project opened under **Existing editor projects** has a
separate review journal. To assemble a dataset from such projects, pass
their paths directly to :func:`~cytotoxicvision.training.training_dataset`
and supply a suitable grouping variable.

Create an independent project
-----------------------------

The following example expects a four-dimensional image TIFF and a
three-dimensional label TIFF. Set ``axes`` and ``mask_axes`` to match the
actual file layout. Both files must contain the same number of time points.

.. code-block:: python

   import cytotoxicvision as cv

   project = cv.create_project(
       "field-review", "images.tif", "labels.tif",
       axes="TCYX", mask_axes="TYX",
       channel_names=["Nuclear stain", "Cytoplasm"],
       mask_names=["Nuclei"], image_channels=[0],
       pixel_size_um=0.45,
   )
   session = cv.launch(project)

Supply distinct positive integer IDs for different objects, with zero for
background. The example expects two image channels and one label plane per
time point. The editor checks time and spatial correspondence. Specify
timestamps in seconds, one per frame. To import raw microscopy acquisitions
with automatic calibration, use :doc:`import`.

Review one frame and layer
--------------------------

#. Check the selected channel and mask layer. Adjust the display or switch
   between raw and processed pixels. Display changes leave model inputs intact.
#. Select a mask to modify its boundary. Split touching instances, merge
   fragments, remove false positives or draw missing cells. Review frames with
   no predicted cells as carefully as populated frames.
#. Toggle **Show starting masks** to inspect the initial segmentation.
   **Highlight edited pixels in yellow** shows which pixels changed.
   Hold **Alt** or **Option** to inspect the underlying image without masks.
#. Enter a reviewer name. In **Frame/channel review**, select **Looks
   correct** for a verified prediction or **Corrected** for an edited result.
   Choose **Needs correction** when the frame still requires work. Check
   each flagged object and choose **Save changes** before navigating away.
   Unsaved edits never enter exported training data.
#. Export corrected masks for downstream analysis. Retain the accompanying
   manifest and history. The integer label for a cell can change between
   consecutive frames.

From a Studio session, choose **Review runs** to return to the run table.
The approved count includes all mask layers. **Select reviewed fields**
selects one run per field with an approved example. Check the run dates
and layer names before choosing **Use selected runs**. The training
selector requires a common layer name at the same index in each project.
An unresolved **Cell incorrect** or **Uncertain** flag excludes the frame
and layer from the curated dataset even when its frame status is approved.

The `illustrated editor guide <https://github.com/sthsci/CytotoxicVision/blob/main/docs/editor.md>`_
describes tools, shortcuts and recovery. The
`napari plugin guide <https://github.com/sthsci/CytotoxicVision/blob/main/docs/napari-plugin.md>`_
covers installation and the distinction between editing and viewing.

Project and launcher API
------------------------

.. autofunction:: cytotoxicvision.project.create_project

   Returns a pathlib.Path to a new project. Existing directories raise
   FileExistsError. Invalid shapes, duplicate names, unsupported dtypes and
   ambiguous axes raise ValueError. The optional processed array must have
   the same layout after conversion to TCYX. Use provenance for a JSON
   dictionary of acquisition and processing information.

   ``channel_names`` labels the intensity channels. ``mask_names`` labels the
   editable layers. Pass one zero-based intensity index per mask layer in
   ``image_channels``. For instance, ``image_channels=[1, 1]`` maps both
   layers to the second image channel. Omitting ``masks`` creates empty
   layers. Specify ``mask_names`` to choose how many layers to create.

   ``processed`` can hold an aligned copy of the model input. Use
   ``processed_axes`` when its axis order differs from the raw image.
   ``timestamps_s`` must be finite and non-decreasing. Supply
   ``pixel_size_um`` only for square pixels. Project creation copies the
   selected arrays. Ensure enough space for the images, labels and any
   processed copy.

.. autofunction:: cytotoxicvision.demo.create_demo

.. autofunction:: cytotoxicvision.launch.launch

   Returns a running EditorSession. Call its close method after saving.
   The optional discover flag lists projects in sibling directories.

.. autofunction:: cytotoxicvision.launch.launch_desktop

.. autofunction:: cytotoxicvision.launch.open_napari

Export API
----------

.. autofunction:: cytotoxicvision.exports.export_masks

   Returns a dictionary containing ``directory``, ``mask``, ``manifest``,
   ``export_id``, ``frames`` and ``all_source_frames``. The export directory
   also contains the correction logs and edit history. The compressed
   BigTIFF uses TCYX axes, where C indexes mask layers. Each plane is a
   complete replacement labelled image. An intentional deletion remains
   background in the export. Untouched planes keep their starting labels.

.. autofunction:: cytotoxicvision.exports.export_training

   Returns the new directory of pairs. This low-level export uses the
   mapped raw image channel and includes unreviewed frames by default.
   Pass project-local indices in ``frames``. For example, if the acquisition
   frames were 10 and 20, the corresponding project indices are 0 and 1. Use
   :func:`~cytotoxicvision.training.training_dataset` to restrict training
   to approved, grouped examples.

.. code-block:: python

   session.close()
   exported = cv.export_masks(project)
   print(exported["directory"])
   cv.export_training(project, "example-pairs", mask_layer=0, frames=[0])
