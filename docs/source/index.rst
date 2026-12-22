CytotoxicVision
===============

Use CytotoxicVision to segment microscopy images, correct masks and
export the results. The images and edits stay on your computer.

* :ref:`Watch the Cellpose recording <screen-recording>` or follow the
  :doc:`NK cell tutorial <demo>` to separate four targets that share a mask.
* Open :doc:`studio` to process your own images or go straight to the
  :doc:`editor` if you already have masks.
* For Python, see the :doc:`api` and the
  `example notebook <https://github.com/sthsci/CytotoxicVision/blob/main/notebooks/experiment.ipynb>`_.

.. toctree::
   :maxdepth: 2

   NK cell demo <demo>
   Install <docker>
   Studio <studio>
   Mask editor <editor>
   Python API <api>
   Import <import>
   Reproducibility <reproducibility>
   Validation <checks>

The software uses a separate image for each time point. Individual labels
identify objects within one frame. This release does not track cells across
frames or infer biological events.

* `Source and issue tracker <https://github.com/sthsci/CytotoxicVision>`_
* `Release notes <https://github.com/sthsci/CytotoxicVision/releases>`_
* `Cite CytotoxicVision 2.1.1 <https://doi.org/10.5281/zenodo.25532747>`_
  · `All versions <https://doi.org/10.5281/zenodo.17011640>`_
