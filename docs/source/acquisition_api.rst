Experiment catalogue API
========================

The catalogue separates instrument metadata from experimental group labels.
For a worked example of folder mapping, calibration and import settings, see
:doc:`import`.

.. currentmodule:: cytotoxicvision.experiment

Create and reopen
-----------------

.. autofunction:: open_experiment

   The initial scan stores ``experiment.json`` in the workspace. The
   catalogue lock uses ``catalogue.sqlite``. Reopening with another source
   root raises a conflict. Use :meth:`Experiment.relink` to reconnect a
   relocated copy. A failed individual read is recorded on the corresponding
   row, so other acquisitions remain available.

.. autofunction:: load_experiment

   Accepts a directory or the full path to its ``experiment.json``.
   Raises ``FileNotFoundError`` if the catalogue is missing and
   ``ValueError`` for an unsupported schema.

Record format
-------------

.. list-table:: Fields returned by :meth:`Experiment.record`
   :header-rows: 1
   :widths: 26 74

   * - Key
     - Value
   * - ``id``
     - Opaque string derived from the relative path, series and sequence
       mode. Renaming a file can change this identifier.
   * - ``path``, ``series``
     - Relative source path and integer TIFF series, ND2 position or CZI
       scene. A numbered sequence uses the path of its first member.
   * - ``groups``
     - Dictionary mapping user-defined experimental variables to strings.
   * - ``shape``
     - Five integers in TCZYX order. Absent dimensions have length one.
   * - ``source_axes``, ``dtype``
     - Interpreted axis order and pixel type before projection.
   * - ``channels``
     - Distinct names in zero-based channel order. Missing names receive
       numbered labels.
   * - ``timestamps_s``
     - Non-decreasing elapsed seconds with ``None`` for unknown samples. Valid known samples are preserved alongside missing values. An absent or invalid timing series remains ``None``.
   * - ``pixel_size_um``
     - Positive sampling interval in micrometres for square pixels,
       otherwise ``None``.
   * - ``metadata``
     - Format-specific acquisition settings and ``spacing_um`` keyed by X,
       Y and Z. A missing spacing has value ``None``.
   * - ``size_bytes``, ``stats``
     - Total file size and per-file pairs of byte count and modification
       time in nanoseconds.
   * - ``sequence``
     - Ordered list of relative filenames. Only present for grouped TIFFs.
   * - ``error``
     - Diagnostic message for a failed or missing acquisition, otherwise
       ``None``. Check this field before relying on the dimensions.

Catalogue methods
-----------------

.. autoclass:: Experiment
   :members:
   :member-order: bysource

Selection and group assignment
------------------------------

``select`` returns a list of record dictionaries in catalogue order. Each
keyword must match. Within one keyword, a list, tuple or set accepts any
of its values. A scalar compares by equality. An absent key compares as
``None``. Group labels take precedence over record fields with the same name,
so use distinct variable names such as ``donor``, ``replicate`` and ``well``.
The names ``id``, ``path`` and ``series`` are reserved.

.. code-block:: python

   import cytotoxicvision as cv

   experiment = cv.load_experiment("analysis/run-01")
   metadata = experiment.summary()
   print(metadata["groups"], metadata["readable"], metadata["errors"])
   fields = experiment.select(donor=["D01", "D02"], condition="control", error=None)
   for row in fields:
       experiment.update_groups(row["id"], {"acquisition_day": "day-1"})
   day_one = experiment.select(acquisition_day="day-1")

The returned list is a snapshot. Repeat the selection after group changes
or a rescan. Editing a dictionary in memory bypasses catalogue validation.
Use ``update_groups`` for individual changes or ``import_csv`` for a table.
The catalogue stores labels as strings. Import returns the number of rows
processed. Export returns the path to the new CSV and refuses to replace
an existing file.

``experiment.import_settings`` reports the current folder level names under
``levels``, along with ``axes`` and ``sequences``. The corresponding
``rescan`` argument is named ``folder_levels``. Confirm the arguments before
applying them to another experiment.

Reading conventions
-------------------

Pass a row's string ``id`` to :meth:`Experiment.read`. Both ``frame`` and
integer ``z`` start at zero. A frame outside the series raises
``IndexError``. An invalid plane or failed acquisition raises
``ValueError``. Unknown identifiers raise ``KeyError``. An edited source or
a conflicting catalogue write raises ``cytotoxicvision.common.Conflict``.

.. code-block:: python

   from cytotoxicvision.experiment import load_experiment

   experiment = load_experiment("analysis/run-01")
   for row in experiment.select(condition="control"):
       if row["error"]:
           print(row["path"], row["error"])
           continue
       image = experiment.read(row["id"], frame=0, z="mean")
       _, channels, _, height, width = row["shape"]
       assert image.shape == (channels, height, width)

The project carries original frame indices and the selected Z operation into
analysis provenance. Y and X spacing are retained separately for anisotropic
contact measurements; a missing scalar square-pixel value does not imply that
both axis calibrations are unavailable.

Plane and maximum reads retain source intensity units. A mean projection
returns floating-point intensities. The catalogue does not perform display
normalisation. The reader streams Z planes for projections, so the output
requires memory proportional to a single multichannel field rather than
the full acquisition.
