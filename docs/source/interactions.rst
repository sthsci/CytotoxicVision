Contact detection and outcome review
======================================

The two populations can represent any pair of cell types. Start with
**Contacts only**. Choose **Contacts and outcomes** only when the experiment
supports a separate review of death and its possible attribution. A fluorescence
channel used to detect contact is distinct from an optional reporter channel.

Measurements describe apparent contact in one selected 2D plane or projection.
A projection can superimpose cells at different depths. Neither overlapping
masks nor fluorescence proximity establishes physical membrane contact or
cell killing.

Inputs and units
------------------

``detect`` accepts a time × population × Y × X integer mask array, with exactly
two population layers. Each nonzero frame-local label must have one tracked
detection. Track identifiers persist across frames and belong to population A
or B. Candidates from several segmentation methods are alternative boundaries
for a population, not additional populations.

The optional fluorescence and reporter arrays have time × Y × X axes. Use raw
quantitative intensities and record any preparation applied before measurement.
Do not pass display contrast, rendered movie colours or independently normalised
preview pixels as quantitative reporter measurements. Omit a missing channel;
do not replace it with a zero-valued array.

``pixel_size`` is a scalar or ``(Y, X)`` spacing in micrometres. Without spatial
calibration, distances are labelled ``px``. ``times`` contains acquisition times
in seconds, with ``None`` for unknown times. ``source_frames`` preserves the
original acquisition indices when only a subset was processed. A missing time
remains missing in the export.

Contact measures
------------------

Mask distance
~~~~~~~~~~~~~~~

The distance detector measures the shortest separation between foreground pixel
centres in the two masks. This is the discrete boundary-distance convention;
it does not subtract a half-pixel from each boundary. Anisotropic Y and X spacing
is applied before distance measurement. Intersecting masks have distance zero,
and their overlap is reported separately. The user sets a distance threshold
in the displayed units.

Pairwise fluorescence adaptation
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

For source cell A and target cell B, let ``D_B(p)`` be the calibrated distance
from pixel ``p`` to B. Let ``J(p) = max(I(p) - b, 0)``. The implemented score is

.. math::

   S_{AB} =
   \frac{\sum_{p\in A} J(p)\,\mathbf{1}[D_B(p)\leq R]
   /(1+D_B(p)/L)}{\sum_{p\in A}J(p)}.

``R`` is the candidate radius and ``L`` is the weighting length. The denominator
uses all pixels in A, including those outside the candidate radius. This
pair-specific, truncated inverse-distance score adapts the fluorescence contact
idea used in the reference imaging workflow. It is not the published TIMING
equation.

The default background ``b`` is the median raw intensity outside all A and B
masks in the frame. When a well is supplied, only its background pixels are
used. An explicit numerical background can be supplied. Background subtraction
is recorded; it does not change the saved raw images. A missing background,
nonfinite source signal or zero corrected source total produces a missing score.
It never produces evidence of separation. For valid nonnegative signal,
``S_AB`` lies between zero and one.

**Combined** proposes contact when distance or pairwise fluorescence meets its
threshold. Disagreement is retained as a flag. A missing fluorescence score
does not invalidate available geometric evidence.

TIMING ring score
~~~~~~~~~~~~~~~~~~~

`Merouane et al. (2015), section 2.6, equation 6
<https://doi.org/10.1093/bioinformatics/btv355>`_ defines a sum of normalised
effector fluorescence over distance rings, with weight ``1/k`` for ring ``k``.
The implementation uses Euclidean pixel distances and half-open rings
``k <= D < k+1`` for integer ``k >= 1``. Target-interior pixels are excluded.

.. math::

   \mathrm{CI} = \sum_{k=1}^{n}\frac{1}{k}
   \sum_{p\in W,\ k\leq D(p)<k+1} I_N(p).

The cited section does not specify the fluorescence normalising denominator.
CytotoxicVision records an explicit convention: ``total`` divides nonnegative,
background-corrected fluorescence by its sum within the selected well ``W``.
``provided`` instead uses a supplied nonnegative, already normalised signal
without further background subtraction. The denominator convention must be
matched to assay calibration before interpreting thresholds. The published
threshold is not a validated default for a new assay.

Select a complete nanowell mask explicitly. The ring distance remains in pixels,
even when physical calibration is available for the separate geometric measure.
The signal is pooled over the well. If several A cells are present, the score is
retained as a diagnostic and does not propose a pair-specific contact. Use the
pairwise adaptation when individual tracked partners must be distinguished.

The deterministic ring test places intensities 2, 4 and 6 at distances 1, 2 and
3 pixels. With total-signal normalisation, the score is
``2/12 + 4/(12*2) + 6/(12*3) = 0.5``. This checks the equation and the documented
normalisation convention, not biological contact-detection accuracy.

Settings and their consequences
---------------------------------

.. list-table::
   :header-rows: 1
   :widths: 25 25 50

   * - Setting
     - Units or choices
     - Effect and interpretation
   * - Distance threshold
     - Micrometres or pixels
     - Increasing it admits more separated masks. Coarse segmentation can bias the measurement.
   * - Candidate radius
     - Same units as distance
     - Increasing it includes more source fluorescence in the pairwise numerator. It must be at least the distance threshold.
   * - Weighting length
     - Same units as distance
     - Increasing it reduces the penalty for distant fluorescence. It can increase scores without changing cell geometry.
   * - Fluorescence threshold
     - Score between 0 and 1
     - Increasing it requires a greater weighted fraction of A's signal near B. Dim or missing signal remains uncertain.
   * - Minimum samples
     - Positive integer
     - The default three-sample rule flags shorter proposals. Short contacts remain available for review.
   * - Gap policy
     - Split or bridge missing observations
     - Splitting preserves separate intervals around unobserved material. Bridging retains an explicit missing-observation flag and never bridges an observed separation.
   * - Maximum gap
     - Missing acquisition frames
     - Applies only to bridging. Selected frame subsets count as missing acquisition frames.
   * - Follow-up
     - Acquisition frames, or seconds when specified
     - A non-lethal decision requires a reviewed survival observation and enough continuous target observations after the contact.
   * - Reporter threshold
     - Background-corrected raw intensity
     - Optionally proposes a reporter-positive interval. It never records a death automatically.

These are assay settings, not universal calibrations. Save the selected values
with the source movie, channels, masks and track revisions.

Intervals, gaps and overlapping partners
------------------------------------------

Each pair can produce multiple episodes. Every simultaneous partner is retained.
An episode stores its first and last observed contact, the last observed
separation before it, and the first observed separation afterwards. Missing
boundary observations are flagged. The elapsed span between contact samples
is not exact continuous contact duration.

Irregular timestamps are used directly. Missing detections cannot establish
separation, survival or death. Default splitting also separates contact samples
when intermediate acquisition frames were not selected. Explicit bridging can
join those samples, but the missing interval stays visible.

The synthetic acceptance example contains A07 with B12 in frames 2–8, A07 with
B03 in frames 5–11, and A09 with B12 in frames 7–10. B12 is observed dead in frame
12. The export retains three contact episodes, one unique death and zero
individually attributed kills unless additional reviewed evidence resolves
attribution. A separate reviewed cell with no contacts receives an explicit
zero-contact history. An unreviewed cell never receives that conclusion.

Review decisions
------------------

Contact proposals and reviewed records remain distinguishable. Confirm, reject
or mark an episode uncertain; add a missed episode; adjust its bounds; or change
its partner. Both endpoints must correspond to observed detections. The original
automatic proposal and each previous decision remain in the correction history.
Overlapping episodes for the same pair must be resolved rather than counted twice.

A death observation is independent of a contact outcome. It records the target,
observed frame, evidence basis, reviewer, confidence and notes. The basis can be
manual or reporter-supported. Reporter support requires an actual measurement
for that target and frame. Overlap with another population is shown because the
reporter signal may belong to another cell.

Studio shows boundary distance separately from the target reporter trace. The
reporter trace contains raw mean and background-corrected intensity. A configured
reporter threshold proposes an observation frame; **Inspect proposal** moves to
that frame and starts with **Uncertain**. Save an **Observed**, **Uncertain** or
**Rejected** observation explicitly, together with evidence and confidence. A
proposal does not automatically record death or resolve a contact outcome.

**Lethal** associates a confirmed contact with a separately observed target death.
It does not automatically identify a killer. **Non-lethal** requires an explicit
reviewed observation of survival, an observed contact offset, sufficient
follow-up and no conflicting observed death. **Unresolved** retains incomplete
or ambiguous evidence. **Unreviewed** means that no outcome decision has been
made.

Attribution is reviewed separately as unresolved, individual or shared. An
individual attribution requires one named contributor and recorded evidence.
Shared attribution requires at least two named contributors. Each contributor
must have a reviewed lethal contact linked to the same unique death. A shared
death is counted once and contributes zero individually attributed kills.

Completing a cell history requires review of every proposed contact for that
cell. Uncertain contacts remain explicit in the history. A later contact,
identity, mask or evidence edit marks affected history reviews as needing
review and withdraws dependent attribution. Studio stores immutable revisions;
the Python ``review`` function returns a new snapshot without changing its input.

Python example
----------------

The following uses already aligned masks and approved tracking detections.
``nodes`` contains one dictionary per observed detection, including
``population``, ``frame``, ``label``, ``track``, ``x`` and ``y``.

.. code-block:: python

   from cytotoxicvision.interactions import detect, review, export_tables

   contacts = detect(
       masks, nodes, times=timestamps_s, pixel_size=(0.6, 0.4),
       source_frames=acquisition_indices,
       population_names=["T cells", "Antigen-presenting cells"],
       method="distance", distance_threshold=0.8,
       candidate_radius=4.0, minimum_samples=3,
   )
   event = contacts["episodes"][0]
   reviewed = review(
       contacts, episode_id=event["id"], contact="confirmed",
       reviewer="Reviewer", notes="Both boundaries inspected in the movie",
   )
   export_tables(reviewed, "reviewed-contact-export")
   export_tables(reviewed, "diagnostic-contact-export", reviewed_only=False)

To complete a cell's history, call ``review`` with ``action="cell"`` and its
``cell_id``, such as ``"A:7"``. This can be done for a zero-contact cell after
reviewing its whole observed trajectory. Omit ``outcomes`` or set it to false
for contacts-only analysis.

.. _export-tables:

Export tables and provenance
------------------------------

Exports refuse an existing destination. Empty CSV fields represent missing
values. Lists and objects use JSON within a field. Spreadsheet formula prefixes
in reviewer-provided text are escaped. The default reviewed export includes
confirmed current contacts and completed cell histories. The diagnostic export
also retains rejected, uncertain, unreviewed and non-contact measurements.

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - File
     - Content
   * - ``tracks.csv``
     - Original acquisition frame, selected local frame, frame-local label, persistent population-specific track, time, centroid and parent. Pixel coordinates and calibrated coordinates have separate columns.
   * - ``contacts.csv``
     - One row per pair and episode; original and local bounds, observed span, review state, uncertainty, simultaneous partners and original proposal.
   * - ``measurements.csv``
     - Per-frame pair distance, overlap, pairwise fluorescence, TIMING diagnostic, background, detector decisions and disagreement flags.
   * - ``signals.csv``
     - Per-target raw reporter mean, background, corrected signal, overlap and pooled TIMING score.
   * - ``outcomes.csv``
     - Optional contact outcome, evidence basis, unique death link, attribution state and follow-up observation.
   * - ``deaths.csv``
     - Optional unique target death observations, confidence, evidence, attribution and contributors.
   * - ``cell_history.csv``
     - Cell review state, confirmed episode IDs, concurrent episodes, unresolved contacts, explicit reviewed zero-contact observations and individually attributed kills.
   * - ``manifest.json``
     - Schema, software version, settings, input content hashes, selected cells, timestamps, acquisition indices, file checksums and measurement conventions.
   * - ``correction_history.json`` and ``lineage.json``
     - Interaction decision history and population-specific parent relationships.

Studio adds corrected-mask and track-labelled TIFF stacks and the saved analysis
revision. Each stack uses time × population × Y × X axes. Standalone
``export_tables`` writes the numerical tables; it does not recreate masks from
trajectory coordinates. Studio also retains ``analysis_history.json``,
``trajectory_correction_history.json``, ``mask_correction_history.json`` and,
when used, ``selected_mask_correction_history.json``. The trajectory audit stores
old and new detection identities, lineage and review fields for each change,
with local/source frames, source identity and reviewer. Initial tracking provides
the baseline; later changes and restores can be replayed. ``analysis_manifest.json`` records
all assembled files and the active source, geometry and review dependencies.

Annotated example rows
~~~~~~~~~~~~~~~~~~~~~~~~

These abbreviated rows illustrate the synthetic tutorial after review. Columns
not shown are still present in the actual tables; their complete names appear
in ``manifest.json`` under ``table_columns``. Episode IDs ``e1`` and death ID
``d1`` stand in for generated stable identifiers. Track IDs here use the
reference correspondence, which may differ from a tracker's assigned numbers.

.. code-block:: text

   tracks.csv
   cell_id,population,frame,local_frame,label,track,parent,time_s,x,y,x_um,y_um
   A:7,A,2,2,7,7,,120,20,20,10,10

   contacts.csv
   id,cell_a,cell_b,start_frame,end_frame,source_start_frame,source_end_frame,observed_span_s,contact,outcome
   e1,A:7,B:12,2,8,2,8,360,confirmed,unreviewed

   measurements.csv
   frame,source_frame,time_s,cell_a,cell_b,distance,distance_units,fluorescence_score
   2,2,120,A:7,B:12,0.5,um,

   signals.csv
   frame,source_frame,time_s,cell_b,reporter_mean,reporter_background,reporter_signal,timing_score
   12,12,720,B:12,1010,10,1000,

   outcomes.csv
   id,cell_a,cell_b,outcome,death_id,attribution
   e1,A:7,B:12,unreviewed,,unresolved

   deaths.csv
   id,cell_b,frame,source_frame,time_s,status,basis,evidence,attribution,contributors
   d1,B:12,12,12,720,observed,manual,Synthetic annotation,unresolved,[]

   cell_history.csv
   cell_id,review_status,observed_contacts,zero_contact_confirmed,individually_attributed_kills
   A:7,reviewed,2,False,0
   A:2,reviewed,0,True,0

The example fluorescence score is missing because this illustration omits the
optional contact-signal measurement. Missing is distinct from zero. The reporter
row illustrates a supplied raw channel; its change still requires a separate
death decision. An unreviewed outcome can coexist with a confirmed contact and
a separately observed death. Neither produces an individual attribution.

``tracks.csv.frame`` is the original acquisition index; its ``local_frame`` is
the stored array index. In contact and measurement records, local and source
frame fields are explicitly separate. Interval bounds are inclusive. Coordinates
``x`` and ``y`` are pixels, while ``x_um`` and ``y_um`` use axis-specific spacing.
The observed span of frames 2–8 is 360 s for 60 s sampling; contact may have begun
or ended between observations. Concurrent episode IDs remain JSON lists rather
than being artificially ordered into a single-partner history.

Scientific validation before use
----------------------------------

The automated tests check mathematical examples, missing values, timing,
review constraints and the shared-death acceptance case. They do not estimate
sensitivity, specificity, segmentation accuracy or attribution agreement in
experimental recordings.

Calibrate thresholds on movies separate from the evaluation set. Where donor
labels are available, hold out complete donors to avoid sharing closely related
samples between calibration and evaluation. Ask independent reviewers to label
contact episodes, their bounds, identity changes and outcome evidence without
seeing automatic decisions. Retain disagreements and adjudication records.

Report movie and cell counts, false and missed contacts, onset and offset
errors, identity switches, segmentation boundary errors, and disagreements in
death observation and attribution. Stratify by missing signal, overlap,
concurrent partners and incomplete follow-up. Report the denominator and units
for each measure. Keep the acquisition sampling uncertainty visible when
comparing temporal boundaries. No suitable independent experimental annotations
were supplied for the deterministic checks described here.

API reference
---------------

.. autofunction:: cytotoxicvision.interactions.detect

.. autofunction:: cytotoxicvision.interactions.review

.. autofunction:: cytotoxicvision.interactions.timing_score

.. autofunction:: cytotoxicvision.interactions.pairwise_score

.. autofunction:: cytotoxicvision.interactions.cell_histories

.. autofunction:: cytotoxicvision.interactions.export_tables
