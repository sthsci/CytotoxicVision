Organise an experiment
======================

An experiment groups related acquisitions in a local catalogue. Each row
represents a field of view. One file can produce several rows, for example
when a Nikon acquisition contains multiple stage positions. Multiple
numbered TIFFs can also form a single time series.

Choose an image folder
----------------------

Suppose a lab uses the following paths for two donors and two conditions.

.. code-block:: text

   run-01/
       D01/control/site01.ome.tif
       D01/treated/site01.ome.tif
       D02/control/site01.ome.tif
       D02/treated/site01.ome.tif

Open the folder **run-01** in the experiment manager. In **Experiment**,
select **Import settings**. Enter ``donor, condition`` as the group names
and select **Rescan**. Check the resulting labels in **Field details**.
The first folder under the source directory supplies the donor and the
second supplies the condition. A lab that groups samples by treatment
first would enter ``condition, donor`` instead.

The Python equivalent is:

.. code-block:: python

   from cytotoxicvision.experiment import open_experiment
   from cytotoxicvision.studio import launch_studio

   experiment = open_experiment(
       "run-01",
       workspace="analysis/run-01",
       folder_levels=["donor", "condition"],
   )
   print(experiment.summary())
   session = launch_studio(experiment)

Keep the Python process running while the interface is open. Call
``session.close()`` when finished. Use a separate workspace for each
experiment. Omitting ``workspace`` places the catalogue in a
``CytotoxicVision`` subdirectory of the source folder. Specify a writable
location elsewhere when an acquisition drive is read-only.

The catalogue stores paths and metadata. Import leaves raw files in place.
The scanner skips hidden files, symbolic links, the analysis workspace,
other folders containing ``experiment.json`` and directories named
``local-data``. Keep unrelated masks, exports and calibration files outside
the image tree to prevent accidental inclusion.

Check the catalogue
-------------------

#. Use **Thumbnails** to review the first frame, first channel and first Z
   plane. Select **Errors** to inspect unsupported dimensions, missing
   readers or missing files. Repair the source or settings and rescan.
#. Select a field and expand **Acquisition metadata**. Check the time,
   channel, Z and spatial dimensions against the acquisition software.
   Confirm that physical units and channel names are plausible. Folder
   labels describe the experiment and can be edited independently.
#. Add a missing variable with **+ Variable**, for example ``well`` or
   ``replicate``. Choose **Save groups**. Explicit assignments take precedence
   over the corresponding folder labels on a rescan.
#. Search for a donor or treatment, select the relevant fields, then
   choose **Process selection**. Confirm the input channel and Z selection
   with **Preview images** before running segmentation.

Use a CSV for bulk changes
--------------------------

Expand **Transfer groups by CSV** and export a new file in the analysis
workspace. Open it as UTF-8 text. Treat identifiers as strings so that a
spreadsheet preserves leading zeros. Keep the ``id``, ``path`` and
``series`` columns intact. Add or change the remaining columns and
import the edited file. A CSV entry changes catalogue labels only.

.. code-block:: python

   sheet = experiment.export_csv(experiment.workspace / "groups.csv")
   # Edit the group columns, then import the saved CSV.
   count = experiment.import_csv(sheet)
   print(count, "rows imported")

The importer also accepts a partial table containing ``id`` and the
columns to update. Exclude a column to leave it unchanged. An empty cell
can clear an existing value. Each identifier must exist and occur only
once. Exports protect formula-like strings with a leading apostrophe and
the importer restores those strings.

Choose a reader and check calibration
-------------------------------------

Install the optional microscopy readers in the Python environment that
runs CytotoxicVision.

.. code-block:: bash

   python -m pip install "cytotoxicvision[io]"

.. list-table:: File support
   :header-rows: 1
   :widths: 20 24 56

   * - Source
     - Reader
     - Interpretation
   * - TIFF and OME-TIFF
     - `tifffile <https://pypi.org/project/tifffile/>`_
     - One row per series. The reader decodes the requested pages.
       Use single-file series. Multi-file OME references are disabled.
   * - Nikon ND2
     - `nd2 <https://talleylambert.com/nd2/>`_
     - One row per position. The reader selects a frame by acquisition
       loop order. It supports scalar channels and T, Z and P loops.
   * - Zeiss CZI
     - `pylibCZIrw <https://zeiss.github.io/pylibczirw/>`_
     - One row per scene, or the full rectangle if scenes are absent.
       The reader selects the scene and its bounding rectangle. Supported
       intensity formats are Gray8, Gray16 and Gray32Float.
   * - PNG and JPEG
     - `Pillow <https://pillow.readthedocs.io/>`_
     - A single image per file. Each component becomes a channel.
       Indexed-colour images are converted to RGB. JPEG compression can
       change pixel intensities.

OME metadata can supply channel names, wavelengths, the first recorded
exposure per channel, spatial sampling and elapsed time. Where available,
the reader uses the elapsed time from the first channel and first Z plane
for each frame. Otherwise it uses the declared time increment. ImageJ
TIFFs can supply pixel spacing and a frame interval in seconds.

For ND2, the reader extracts calibrated voxel dimensions, channel names,
excitation and emission wavelengths, the objective and the first channel's
relative time at Z index zero when available. CZI metadata can supply
channel attributes, scale, acquisition date and a regular time interval.
A time series derived from an interval assumes uniform sampling. Check
the source instrument log before using these times to estimate intervals
between biological events.

Missing calibration is recorded as unknown. A scalar ``pixel_size_um``
is provided only for square pixels. For anisotropic pixels inspect
``metadata["spacing_um"]`` and retain the X and Y values separately.
Vendor metadata coverage varies by acquisition software. Keep the
original file for instrument settings outside the catalogue.

Resolve ambiguous axes
----------------------

A TIFF stack with a generic page axis might represent time, depth or
channels. Confirm the interpretation from the original acquisition before
setting **Override TIFF axes**. Use ``TYX`` for a time series and ``ZYX`` for
a depth stack. An override in the interface applies to all TIFFs. For
mixed layouts, specify only the ambiguous files in Python.

.. code-block:: python

   experiment.rescan(axes={"D01/control/site01.tif": "TYX"})
   experiment.rescan(axes={})  # Restore automatic interpretation.

An override changes the meaning of axes in their existing order. It
does not physically reorder or resample the source file. TIFF pages must
contain both spatial axes. Convert unsupported layouts to an explicit
single-file OME-TIFF before importing.

Import numbered TIFF sequences
------------------------------

Select **Group numbered TIFF sequences** only when terminal numbers
indicate time. For example, ``cell1.tif``, ``cell2.tif`` and ``cell10.tif``
become frames 0, 1 and 2 in numeric order. No missing frames or acquisition
times are inferred. Each member must contain one series and one time
point. Members must have matching dimensions, axes, channel names, dtype
and scalar pixel calibration.

.. warning::

   The example paths at the start of this guide use numbers for field
   identity. Leave sequence grouping off for such datasets. Combining
   unrelated fields into a time series would invalidate temporal analysis.

Read a time point and a Z projection
------------------------------------

.. code-block:: python

   fields = experiment.select(donor=["D01", "D02"], condition="control")
   field = fields[0]
   print(field["shape"], field["channels"])
   plane = experiment.read(field["id"], frame=0, z=0)
   projection = experiment.read(field["id"], frame=0, z="max")
   first_channel = projection[0]

The catalogue reports ``T, C, Z, Y, X``. A read returns ``C, Y, X``, even
for a single channel. ``z="mean"`` averages all planes using double
precision. A maximum projection can merge cells at different depths.
Check that the projected plane is appropriate for the 2D editor.

Reopen, rescan or move data
---------------------------

.. code-block:: python

   from cytotoxicvision.experiment import load_experiment

   experiment = load_experiment("analysis/run-01")
   experiment.rescan()
   for ids in experiment.duplicates():
       print([experiment.record(key)["path"] for key in ids])

Reopening uses saved settings. Rescanning discovers new files and flags
missing acquisitions. The reader checks file size and modification time
before decoding. If a source changes, check the reason before rescanning.
Duplicate detection reads matching-size candidates to compare SHA-256
digests. On a remote filesystem this can take time.

After moving the entire source tree, call
``experiment.relink("new-location/run-01")`` and rescan. Relinking checks
relative filenames and file sizes. Verify checksums separately when the
identity of a copy matters. Retain the original catalogue and analysis
results when replacing acquisitions with another experiment.

See :doc:`acquisition_api` for the complete catalogue interface.
