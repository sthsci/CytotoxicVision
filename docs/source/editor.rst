Review and export masks
=======================

Open a run from **Review** or start with a 2D image and integer instance masks.
The example below creates an independent annotation project.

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

#. Check the selected channel and mask layer. Adjust the display or switch
   between raw and processed pixels. Display changes leave model inputs intact.
#. Select a mask to modify its boundary. Split touching instances, merge
   fragments, remove false positives or draw missing cells. Review frames with
   no predicted cells as carefully as populated frames.
#. Enter a reviewer name. Mark a verified prediction **Correct** or an edited
   result **Corrected**. Resolve outstanding object flags. Save the changes.
   Unsaved edits never enter exported training data.
#. Export corrected masks for downstream analysis. Retain the accompanying
   manifest and history. The integer label for a cell can change between
   consecutive frames.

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

.. autofunction:: cytotoxicvision.demo.create_demo

.. autofunction:: cytotoxicvision.launch.launch

   Returns a running EditorSession. Call its close method after saving.
   The optional discover flag lists projects in sibling directories.

.. autofunction:: cytotoxicvision.launch.launch_desktop

.. autofunction:: cytotoxicvision.launch.open_napari

Export API
----------

.. autofunction:: cytotoxicvision.exports.export_masks

   Returns a dictionary with the export directory and paths to the label
   TIFF, manifest and audit files. Every saved layer is included.

.. autofunction:: cytotoxicvision.exports.export_training

   Returns the new directory of pairs. This low-level export includes
   unreviewed frames by default. Use
   :func:`~cytotoxicvision.training.training_dataset` to restrict training
   to approved, grouped examples.

.. code-block:: python

   session.close()
   exported = cv.export_masks(project)
   print(exported["directory"])
   cv.export_training(project, "example-pairs", mask_layer=0, frames=[0])
