Methods and citations
=======================

Cite CytotoxicVision and the methods actually used in an analysis. Retain the
software version, model checkpoint checksum, worker package versions, device,
preprocessing, tracking settings and review criteria. The export records these
where supplied by the worker. A package name alone does not identify weights
or establish that a model is appropriate for the specimen.

Segmentation
--------------

The `Cellpose model documentation
<https://cellpose.readthedocs.io/en/latest/models.html>`_ distinguishes ``cpsam``,
``cpsam_v2``, ``cpdino`` and ``cpdino-vitb``. CytotoxicVision exposes supported
checkpoint choices for the installed worker and records the requested and
actual device. It does not silently replace a missing checkpoint. Refer to
the `Cellpose citation guidance <https://github.com/MouseLand/cellpose#citation>`_
for the relevant model or training publication. DINO checkpoints require their
own inference dependency and weight checks. Successful execution of ``cpsam``
does not validate the other models.

StarDist 2D uses its supported fluorescence checkpoints in this integration.
Cite Schmidt, Weigert, Broaddus and Myers (2018), the 2D method identified in
`StarDist's citation instructions <https://github.com/stardist/stardist>`_.
Inspect nuclear and whole-cell boundaries separately; a nuclear model should
not be described as a validated cell-membrane segmentation method.

Thresholding and watershed are explicit non-neural alternatives. Report the
threshold rule, preprocessing, size limits, connectivity and watershed peak
settings rather than referring to them only as automatic segmentation.

Tracking
----------

* **BayesianTracker (btrack)** uses the real Bayesian tracker and optimisation
  package. See Ulicna, Vallardi, Charras and Lowe (2021),
  `doi:10.3389/fcomp.2021.734559 <https://doi.org/10.3389/fcomp.2021.734559>`_,
  and the `package citation guidance <https://github.com/quantumjot/btrack#citation>`_.
* **Trackpy** links the supplied detections. Cite the installed version using
  its `versioned citation guidance
  <https://soft-matter.github.io/trackpy/v0.7/introduction.html#citing-trackpy>`_.
* **TrackMate** runs in headless Fiji/Java with existing detections. The adapter
  does not replace it with a Python distance linker. See Tinevez et al. (2017),
  `doi:10.1016/j.ymeth.2016.09.016 <https://doi.org/10.1016/j.ymeth.2016.09.016>`_,
  and the `TrackMate citation page <https://imagej.net/plugins/trackmate/>`_.
* **Ultrack** constructs and selects segmentation candidates jointly with
  trajectories. Cite Bragantini et al. (2025),
  `doi:10.1038/s41592-025-02778-0 <https://doi.org/10.1038/s41592-025-02778-0>`_.
  The integration converts labels to foreground and contours, builds the
  hierarchy, links candidates, solves and exports. The relevant entry points
  are described in the `Ultrack API <https://royerlab.github.io/ultrack/api.html>`_.
* **Nearest-distance baseline** is a greedy diagnostic linker. It is labelled
  separately and is not a substitute for any named tracker above.

Tracking settings are expressed in pixels and observation indices. Contact
measurements can use anisotropic physical calibration and irregular timestamps.
Automatic division hypotheses and manually reviewed lineage remain distinct
from an accidental segmentation split. Full volumetric editing and calibrated
3D contact measurement are outside this release's analysis workflow.

Contact, death and attribution
--------------------------------

TIMING is attributed to Merouane et al. (2015),
`doi:10.1093/bioinformatics/btv355 <https://doi.org/10.1093/bioinformatics/btv355>`_.
:doc:`interactions` gives the implemented ring equation and explicitly identifies
the normalisation convention that must be calibrated for a particular assay.
The pairwise fluorescence score is an adaptation for individual tracked
partners. Its truncated distance weighting and per-cell denominator differ
from the pooled-well TIMING measure.

Revision handling, selected-mask correction and pairwise interaction review
were developed with an existing imaging-analysis workflow as a read-only design
reference. This distribution contains the general implementation and synthetic
fixtures, not its private movies, server configuration or experimental results.
The equations, review rules and source hashes are documented independently.

A geometric or fluorescence contact proposal does not establish cell death.
An observed death does not identify which prior contact caused it. Individual
and shared attribution require separate evidence and reviewer decisions. The
software retains unresolved involvement and counts each observed target death
once. It does not fit a Bayesian killing model.

Software and example credits
------------------------------

The original 2025 CytotoxicVision citation and author order are preserved in the
`legacy README <https://github.com/sthsci/CytotoxicVision/blob/main/README-legacy.md>`_.
The published 2.1.1 archive has DOI
`10.5281/zenodo.25532747 <https://doi.org/10.5281/zenodo.25532747>`_; it must not
be assigned to a later release. The
`concept DOI <https://doi.org/10.5281/zenodo.17011640>`_ groups versions.

The contact tutorials contain synthetic images. The older NK cell annotation
tutorial uses licensed, rendered PLOS movies, with authors and licences listed
in :ref:`nk-source`. Their converted colour values are unsuitable for raw
quantitative fluorescence measurement. Consult the third-party notices for
package and model licensing; the application licence does not replace upstream
weight or data terms.
