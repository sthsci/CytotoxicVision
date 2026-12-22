CytotoxicVision
===============

CytotoxicVision helps microscopy users organise time-lapse experiments,
segment cells, correct individual masks and evaluate a model on held-out
fields. All analysis runs on the machine that opens the images.

**Start with the** :doc:`HeLa time-lapse tutorial <demo>`. Segment eight
frames, inspect the outlines and export a corrected label image. To work
with your own experiment, open :doc:`studio`.
For an existing set of masks, go directly to :doc:`editor`. Python users
can start with the :doc:`api` and the
`example notebook <https://github.com/sthsci/CytotoxicVision/blob/main/notebooks/experiment.ipynb>`_.

.. toctree::
   :maxdepth: 2

   HeLa demo <demo>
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
* `Cite version 2.1.0 <https://doi.org/10.5281/zenodo.25530910>`_
* `All archived versions <https://doi.org/10.5281/zenodo.17011640>`_
