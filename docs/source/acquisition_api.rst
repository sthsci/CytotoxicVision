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
     - Non-decreasing elapsed seconds or ``None`` when unknown or incomplete.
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

Plane and maximum reads retain source intensity units. A mean projection
returns floating-point intensities. The catalogue does not perform display
normalisation. The reader streams Z planes for projections, so the output
requires memory proportional to a single multichannel field rather than
the full acquisition.
