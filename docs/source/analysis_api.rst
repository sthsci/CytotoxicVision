Tracking and analysis API
===========================

The Python API uses the same tracking, contact and revision code as Studio.
An image-only or single-layer project remains usable in the mask editor. The
analysis workstation requires two configured populations. See :doc:`pipelines`
for complete interactive examples and :doc:`interactions` for measurement
semantics and exported table columns.

Track one population
----------------------

.. code-block:: python

   import cytotoxicvision as cv

   # approved_masks is an integer T,Y,X array for one population.
   result = cv.track([approved_masks], method="btrack", max_distance=30,
                     memory=0, divisions=False, preserve_masks=True)
   assert (result["masks"] == approved_masks).all()
   nodes = result["nodes"]

Each nonzero frame-local mask label corresponds to one detection record with
``frame``, ``label``, ``track``, ``x``, ``y`` and optional ``parent``. Centroids
and maximum displacement use pixel coordinates. Motion models operate on
observation indices rather than continuous elapsed time. Calibrated contact
measurements use the saved acquisition times separately.

``btrack``, ``trackpy``, ``trackmate`` and ``ultrack`` call their respective
packages or the headless Fiji integration. ``nearest`` is an explicitly named
greedy distance baseline. Missing dependencies fail with an installation message.
Multiple candidate stacks require Ultrack and ``preserve_masks=False``. Provide
``candidate_metadata`` for each stack to verify source, frames, population,
calibration and Z alignment. Exact duplicate content is recorded and deduplicated.

Returned fields include selected masks, nodes, method, version, settings,
geometry preservation, candidate provenance, solver status, quality flags and
an optional detection graph. Ultrack with ``preserve_masks=True`` rejects any
result that changes approved geometry. Ultrack 0.7 requires ``memory=0`` here;
missing intervals must be reviewed explicitly.

.. autofunction:: cytotoxicvision.tracking.track

.. autofunction:: cytotoxicvision.tracking.backend_info

.. autofunction:: cytotoxicvision.tracking.edit_tracks

.. autofunction:: cytotoxicvision.tracking.endpoint_suggestions

.. autofunction:: cytotoxicvision.tracking.validate_nodes

Saved analysis and review gates
---------------------------------

``AnalysisStore`` opens an existing schema-1 project and adds a separate
analysis sidecar. It does not rewrite the imported project arrays. Every
mutation supplies the current ``base_revision`` and a reviewer name. A
concurrent save or changed input raises ``cytotoxicvision.common.Conflict``;
reload and inspect the current state before retrying.

The example starts after both mask layers have been reviewed and saved in the
editor. Approval is a reviewer decision, not a substitute for inspecting masks.

.. code-block:: python

   import cytotoxicvision as cv

   with cv.AnalysisStore("my-project") as store:
       state = store.state()
       populations = state["populations"]
       populations[0].update(name="T cells", mask_layer=0, candidates=[0])
       populations[1].update(name="Presenting cells", mask_layer=1, candidates=[1])
       state = store.configure(populations, route="review_first", mode="contacts",
                               base_revision=state["revision"], reviewer="Reviewer")
       state = store.approve_masks(base_revision=state["revision"], reviewer="Reviewer")
       state = store.run_tracking(method="btrack", options={"max_distance": 30, "memory": 0},
                                  base_revision=state["revision"], reviewer="Reviewer")
       # Inspect and correct the saved trajectories in Studio before approving.
       print(state["revision"], state["tracks"]["A"]["quality"])

Population settings also accept optional ``fluorescence_channel`` and
``reporter_channel`` indices and a boolean ``divisions`` setting. Missing signal
channels are ``None``. For the combined route, use ``route="combine"``, give
each population its own candidate layer list, and run ``method="ultrack"``.
Population candidates must not overlap between A and B.

After manual trajectory review, ``approve_tracks`` permits contact detection.
``detect_contacts`` takes detector settings under ``options``; it derives masks,
raw channels, times, spacing, names and provenance from the saved project.
``review_contact`` accepts the review actions documented below and saves a new
revision. The standalone ``cv.detect_contacts`` and ``cv.review_contacts``
functions instead operate on arrays and JSON snapshots without a journal.

.. list-table:: Interaction review actions
   :header-rows: 1
   :widths: 20 80

   * - Action
     - Required or relevant fields
   * - ``contact``
     - ``episode_id``; ``contact`` decision; optional ``start_frame``, ``end_frame``, ``cell_a`` or ``cell_b`` changes.
   * - ``add_contact``
     - Both cell IDs and inclusive local frame bounds. An optional ``contact`` sets the initial decision.
   * - ``death``
     - ``cell_b``, observed ``frame``, ``evidence``; optional ``status``, ``confidence`` and ``basis`` (``manual`` or ``reporter-supported``).
   * - ``outcome``
     - ``episode_id``, ``outcome``, ``evidence``; ``death_id`` for lethal; ``follow_up_end_frame`` and ``follow_up_observed=True`` for non-lethal.
   * - ``attribute``
     - ``death_id``, ``attribution``, ``contributors`` and ``evidence``. Individual or shared contributions require linked reviewed lethal contacts.
   * - ``cell``
     - ``cell_id`` and optional ``status``. Completing review requires all its proposed contacts to have a current decision.
   * - ``invalidate``
     - Optional ``cell_ids`` and ``reason``. Old records remain in history while dependent conclusions need review.

Every action accepts reviewer and notes. Stable cell IDs use ``A:7`` or ``B:12``;
integer track IDs alone are insufficient across populations. See
:doc:`interactions` for decision constraints and missing-follow-up rules.

Selected masks and comparison
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``create_selected_review(base_revision=..., reviewer=...)`` returns a derived
project directory, review ID and new analysis revision. Open that directory in
the existing mask editor. After saving changes, call
``prepare_selected_tracking`` with the current revision, reviewer, tracker and
options. The result contains ``selected_review.pending.comparison`` and proposed
tracks. ``adopt_selected_tracking`` adopts that pending result only if its
sources and saved mask signature are unchanged.

``replace_selected_contour`` takes ``population``, local ``frame``, selected
``label``, ``candidate_layer`` and ``candidate_label`` plus revision, reviewer
and notes. It uses the same mask journal and undo mechanism. Cross-population
candidates, overlapping masks and changes to already corrected pixels are
rejected. A full-field rerun preserves saved geometry and accepted identities
for surviving detections. It does not automatically join new detections into
accepted trajectories. Review them before approving the new tracks.

Export only the stage needed
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``store.export("new-results", stage="tracking")`` writes current approved
tracks, lineage, corrected masks, track labels and histories without requiring
interaction analysis. The default ``stage="interactions"`` also requires a
current contact snapshot. ``reviewed_only=False`` includes diagnostic records;
``cv.export_tables(..., cell_ids=[...])`` can select a subset of cell histories
in the standalone table API. All export destinations must be new.

Each saved-analysis export includes ``trajectory_correction_history.json`` with
old and new node values for tracking changes and restores. It records original
and local frame indices, revision, reviewer, notes, source identity and mask
hashes. Unchanged contact-review revisions are omitted from this compact audit.

.. autoclass:: cytotoxicvision.analysis.AnalysisStore
   :members: state, history, configure, approve_masks, run_tracking, edit_track, approve_tracks, create_selected_review, replace_selected_contour, prepare_selected_tracking, adopt_selected_tracking, detect_contacts, review_contact, restore, save_preset, frame, trace, export
   :undoc-members:

Command-line access
---------------------

Existing ``studio``, ``create``, ``edit``, ``desktop``, ``napari``, ``demo`` and
mask ``export`` commands remain available. Analysis commands read the same
saved sidecars:

.. code-block:: console

   cytotoxicvision analysis my-project
   cytotoxicvision analysis my-project --history
   cytotoxicvision analysis my-project --export reviewed-results
   cytotoxicvision analysis my-project --export track-results --stage tracking
   cytotoxicvision analysis my-project --export diagnostic-results --diagnostic
   cytotoxicvision worker prepared-task
   cytotoxicvision job status saved-job
   cytotoxicvision job collect saved-job

The worker consumes a validated prepared task, not arbitrary Python or shell
text. Job preparation, submission, cancellation, collection and retry APIs are
covered in :doc:`execution`.


Complete workflow coordinator
-------------------------------

``cytotoxicvision.workflow_runs`` connects candidate preparation, tracking and
interaction jobs without bypassing human review. ``describe`` calculates task
counts; ``prepare`` freezes a run without submitting it. ``advance`` reconciles
workers once and releases each movie's ready stages. The browser calls it again
while Studio is active. Closing Studio does not stop detached workers, but
subsequent stage transitions require another ``advance`` call or **Resume and
refresh**. ``status`` and ``plans`` read saved state without starting work. ``operate`` accepts ``status``, ``advance``, ``cancel`` and ``retry``.

.. code-block:: python

   from cytotoxicvision import workflow_runs

   # experiment, records and named layer recipes come from the catalogue.
   populations = [
       dict(id="A", name="T cells", mask_layer=0, candidates=[0]),
       dict(id="B", name="Presenting cells", mask_layer=1, candidates=[1]),
   ]
   print(workflow_runs.describe(records, layers, populations))
   run = workflow_runs.prepare(
       experiment, records, layers, populations, reviewer="Reviewer",
       route="review_first", mode="contacts", stop_after="interactions",
       profiles={"segmentation": {"kind": "local"},
                 "tracking": {"kind": "local"},
                 "interactions": {"kind": "local"}},
       tracking_options={"method": "btrack", "max_distance": 30, "memory": 0},
       interaction_options={"method": "distance", "distance_threshold": 1},
   )
   run = workflow_runs.advance(experiment, run["name"])
   print(run["state"], run["fields"])

A caller should reconcile at a reasonable interval rather than busy-polling.
When a field is ``awaiting_review``, open its project and inspect the indicated
masks or trajectories. ``approve_and_continue`` takes the run name, source field
ID, stage (``masks`` or ``tracks``), reviewed ``base_revision`` and reviewer. It
records the explicit approval and advances the run. It never invents a contact
review or outcome decision. ``stop_after`` can be ``masks``, ``tracks`` or
``interactions``; a completed run may still contain ``review_pending`` material.

The run is stored under ``workflow-runs/<id>/plan.json``. Each movie retains its
project, stage job IDs, current revision, state and error. Worker receipts remain
with the candidate or analysis task. In the combined route, each population's
Ultrack job starts after its own candidate outputs pass validation. The two
results are adopted together only while the original project revision and
masks remain current. A process restart can recover an analysis
commit that completed before the workflow receipt was updated. Unknown remote
submission state must be reconciled before retrying.

.. automodule:: cytotoxicvision.workflow_runs
   :members: describe, prepare, advance, status, plans, approve_and_continue, operate
   :undoc-members:
