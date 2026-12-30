CytotoxicVision
=================

CytotoxicVision connects segmentation, tracking and interaction review for two
named cell populations. Correct the masks and trajectories, inspect pair-specific
contact intervals, and export reviewed histories with their provenance.

Choose **Review masks first** when approved boundaries should stay fixed during
tracking. Choose **Combine masks with Ultrack** when several aligned predictions
should contribute candidate boundaries. Both routes continue through the same
contact review. **Contacts only** is the default; death observations and attribution
are separate, optional decisions.

* Follow the :doc:`two worked tutorials <pipelines>` for the complete routes.
* Use :doc:`studio` to prepare an experiment and :doc:`editor` to correct masks.
* See :doc:`interactions` for formulas, units, missing data and outcome semantics.
* Export a figure or rotatable HTML presentation with :doc:`scenes`.
* Use :doc:`execution` for local, SSH, PBS and Slurm jobs, or :doc:`api` for Python.
* Watch the :ref:`3.0 Cellpose and review recording <review-first-recording>`.
  The :ref:`2.1.1 recording <screen-recording>` and :doc:`NK cell tutorial <demo>`
  remain available for annotation practice.

.. toctree::
   :maxdepth: 2

   Install and workers <docker>
   Two worked pipelines <pipelines>
   Studio <studio>
   Mask editor <editor>
   Interaction methods and exports <interactions>
   Images and interactive scenes <scenes>
   Execution and recovery <execution>
   Python API <api>
   Import <import>
   Reproducibility <reproducibility>
   Migration and storage <migration>
   Methods and citations <methods>
   Validation <checks>
   NK cell annotation demo <demo>

Measurements describe apparent contact in a selected 2D plane or projection.
Projection can superimpose cells at different depths. Proximity, lost tracks and
reporter changes do not by themselves establish cell death or its cause. Software
tests and biological validation are recorded separately in :doc:`checks`.

Processing can run locally or on a destination selected through an execution
profile. Remote execution may transfer the files shown in the job preview.
Review that list before starting a remote job.

* `Source and issue tracker <https://github.com/sthsci/CytotoxicVision>`_
* `Release notes <https://github.com/sthsci/CytotoxicVision/releases>`_
* `Published CytotoxicVision 2.1.1 <https://doi.org/10.5281/zenodo.25532747>`_
  · `All versions <https://doi.org/10.5281/zenodo.17011640>`_
* `Preserved 2025 prototype and citation <https://github.com/sthsci/CytotoxicVision/blob/main/README-legacy.md>`_
