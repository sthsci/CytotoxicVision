# Moving from 2.1.1 to the 3.0 workflow

Existing editor projects remain schema 1. Opening one in the new application
does not rewrite `project.json`, `images.npy`, `masks.npy` or the saved mask
journal. Tracking and interactions use an additive `analysis/` sidecar.
An existing single-layer project still opens in the mask editor; the analysis
workstation requires two configured populations with separate candidate layers.

1. Close the older application and copy the complete project or workspace to a
   separate backup. Include journals, not just exported TIFFs.
2. Install the new application in a separate environment or use its matching
   worker image. Keep a record of the old environment for historical analyses.
3. Open the same experiment and workspace. Inspect acquisition identity, channel
   order, original frame indices, timing, calibration and selected Z. Unknown
   metadata remains unknown; the new workflow does not infer missing seconds.
4. Review existing saved masks. Choose the two populations and optional raw
   signal channels in Tracking. A candidate segmentation is not another population.
5. Choose **Review masks first** for one approved layer per population, or
   **Combine masks with Ultrack** for aligned alternatives. Correct and approve
   trajectories before interaction analysis. Old frame-local labels do not
   automatically become persistent cell identities.
6. Export to a new destination. Preserve the old export as the result of its
   original software and review revision.

Analysis revisions are append-only. Restoring an earlier revision adds another
revision; it does not delete intervening decisions. A mask, identity, population
or signal change marks dependent work as needing review. Reload after a concurrent
save rather than retrying an old revision automatically.

Selected-boundary correction creates `analysis/selected-<id>/`, a separate editor
project. Its saved geometry must be rerun, compared and adopted before the tracks
can be approved again. The rerun covers the full field, preserves corrected
pixels and does not reconstruct deleted detections. Keep this directory with
the parent project when moving or backing it up.

The older editor can continue to read the unchanged original masks and its own
review journal, but it cannot display the new tracking and interaction sidecars.
Do not treat a mask-only export from the older application as a complete 3.0
analysis export. Do not edit one project concurrently in different versions.

Local execution is still available. A remote profile may transfer the files
listed in its preview to the configured destination. Existing remote data can
be referenced without transferring the acquisition again. Credentials remain in
host-side authentication, not in project settings or worker images.

The [project format](data-format.md), [worked tutorials](source/pipelines.rst)
and [analysis API](source/analysis_api.rst) describe the saved fields and commands.
