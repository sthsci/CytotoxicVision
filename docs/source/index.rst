CytotoxicVision
===============

CytotoxicVision helps microscopy users organise time-lapse experiments,
segment cells, correct individual masks and evaluate a model on held-out
fields. All analysis runs on the machine that opens the images.

**New to the software?** Open the app with :doc:`docker` and follow
:doc:`studio` to segment and review HeLa nuclei in a time-lapse movie.
For an existing set of masks, go directly to :doc:`editor`. Python users
can start with the :doc:`api` and the
`example notebook <https://github.com/sthsci/CytotoxicVision/blob/main/notebooks/experiment.ipynb>`_.

.. toctree::
   :maxdepth: 2

   docker
   studio
   import
   editor
   api
   reproducibility
   checks

The software uses a separate image for each time point. Individual labels
identify objects within one frame. This release does not track cells across
frames or infer biological events.

* `Source and issue tracker <https://github.com/sthsci/CytotoxicVision>`_
* `Release notes <https://github.com/sthsci/CytotoxicVision/releases>`_
* `Cite version 2.0.0 <https://doi.org/10.5281/zenodo.25527218>`_
* `All archived versions <https://doi.org/10.5281/zenodo.17011640>`_
