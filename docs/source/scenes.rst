Export images and interactive scenes
=======================================

Scene export saves the selected frame as a PNG and a standalone interactive
HTML scene. It uses the approved masks and persistent cell identities from the
saved analysis. Both populations need current approved trajectories. If an
existing contact analysis is stale, update and review it before exporting.
Contact analysis is optional when exporting masks and tracks alone.

.. figure:: ../images/scene-3.0.png
   :alt: Synthetic masks, trajectory trails and confirmed or proposed contact links in a PyVista export.
   :width: 900px

   Generated mask shapes illustrate calibrated XY geometry and separate contact
   review states. The raised display thickness is cosmetic.

Install the rendering extra in the Python environment running Studio:

.. code-block:: console

   python -m pip install "cytotoxicvision[visualization]"

For a container or Mac launcher installation, follow :doc:`docker`. Rendering
runs on the machine hosting Studio, so its environment needs the rendering
dependencies. Opening the exported HTML later requires a browser with JavaScript
and WebGL support.

Export from Studio
--------------------

#. Open the saved analysis in **Tracking** or **Interactions**. Review both
   populations and choose **Approve tracks**. If contacts are present, inspect
   their current review states.
#. Select the frame to illustrate. Expand **PyVista image and interactive
   scene** in the analysis controls.
#. Enter a new folder name. Choose **Top view** or **Oblique presentation**,
   select the image size and optionally enable **Transparent PNG background**.
#. Choose **Export PNG and interactive HTML**. Studio displays the PNG preview
   and links to **Download PNG**, **Open interactive scene**, **Save interactive
   HTML** and **Export metadata**.

The export captures one selected frame, with trajectory trails leading up to
that frame. Open ``scene.html`` in a browser to rotate, pan and zoom. The file
is self-contained and works offline independently of Studio. Use the PNG for
a fixed view in a figure or slide; its transparency option applies to the PNG.
A scene opened from Studio includes **Return to Studio**. In the Qt desktop
application it opens in a separate viewer window.

A new export needs a new destination. If masks, tracks or analysis decisions
change during rendering, reload the current revision and export again. Review
the changed inputs before approving them.

Command line and Python
--------------------------

``--frame`` is a zero-based local frame index: ``2`` selects the third stored
frame. The export also records its original acquisition index. For example:

.. code-block:: console

   cytotoxicvision scene my-project scene-frame-002 --frame 2 --view oblique --width 2400 --height 1800 --transparent

The Python API uses the same saved inputs and revision checks:

.. code-block:: python

   from cytotoxicvision import AnalysisStore

   with AnalysisStore("my-project") as store:
       state = store.state()
       result = store.export_scene(
           "scene-frame-002", frame=2, base_revision=state["revision"],
           view="top", width=2400, height=1800, transparent=True,
       )
       print(result["directory"])

Image width and height each accept 256–4096 pixels. Choosing a larger output
increases the image dimensions; it does not add acquisition detail. See
:doc:`analysis_api` for track review and numerical table exports.

Read the scene and retain its provenance
------------------------------------------

The footprints represent the actual selected 2D mask pixels, including holes.
Known Y/X spacing sets the horizontal scale independently along each axis;
without spatial calibration, the coordinates use pixels. Cell labels retain
population-specific track IDs. Trails follow saved centroids and break at
missing detections or gaps in original acquisition frames.

Contact links refer to episodes active at the selected frame, with both partners
visible. Confirmed links carry the reviewed state. Unreviewed or uncertain links
are labelled accordingly and require contact evidence at that frame. Rejected
or outdated decisions are omitted. A line between partners is an annotation,
not a rendered membrane junction or an independent measurement of contact.

.. list-table:: Exported files
   :header-rows: 1
   :widths: 28 72

   * - File
     - Contents
   * - ``scene.png``
     - Fixed image at the requested dimensions and view.
   * - ``scene.html``
     - Interactive presentation of the same selected frame.
   * - ``scene.vtm`` and ``scene/``
     - VTK geometry for scenes containing cells or trails. Keep these files together.
   * - ``render_metadata.json``
     - Renderer settings, versions and geometry description.
   * - ``scene_manifest.json``
     - Analysis revision, source identity, population mappings, mask signatures,
       local/source frames, timestamps, calibration, display settings and
       output file hashes.

Retain the complete export folder with its manifest. The numerical analysis
remains available through the reviewed table and mask exports described in
:doc:`interactions`.

Geometry and interpretation
-----------------------------

All mask depth is a constant cosmetic extrusion of the 2D footprint. Rotating
an oblique scene changes its presentation; it does not reveal measured Z
positions, cell volume or 3D morphology. The selected plane or projection remains
the source of the analysis. Projection can superimpose cells at different depths.

Known acquisition times are retained; missing times remain missing. A scene
contains no inferred playback interval or elapsed time. Reporter observations,
contact outcomes and death attribution still require the separate review
process in :doc:`interactions`. The rendering is not evidence of biological
accuracy or causal killing.
