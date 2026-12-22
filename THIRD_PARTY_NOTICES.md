# Source and attribution

The editor was adapted from the author's `Imaging_Analysis` module in the
Orca/Barracuda research project. The editing engine, cache, display functions,
interaction handlers, review journal and regression tests were copied into this
repository on 21 December 2026. Their development continues here independently.
No research images, annotations, model weights, result folders or credentials
are included.

The imported project code carries the MIT license, copyright (c) 2025 Elephes
Sung. The original CytotoxicVision authors and license remain in [LICENSE](LICENSE).

Earlier editor comments credit CBX1 and rerio/zebrafish development work for
interaction and display ideas. The copied source history is recorded in
`docs/editor-source.json`; this development snapshot does not bundle either
application or their datasets. NumPy, tifffile, and optional napari/Qt components
retain their own licenses. Installing these dependencies does not relicense them.

## NK-cell tutorial movies

The application can download two supplementary movies from PLOS ONE.
The package contains no copies of the movies. Their licence is
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), separate from
the MIT software licence.

© 2015 Srinivas S. Somanchi, Kelsey J. McCulley, Anitha Somanchi,
Leo L. Chan and Dean A. Lee.
[A Novel Method for Assessment of Natural Killer Cell Cytotoxicity Using Image Cytometry](https://doi.org/10.1371/journal.pone.0141074).
PLOS ONE 10(10), e0141074.

- [Movie S1, CHP134 targets](https://doi.org/10.1371/journal.pone.0141074.s001)
- [Movie S2, K562 targets](https://doi.org/10.1371/journal.pone.0141074.s002)

The authors cropped the recordings. CytotoxicVision decodes their MP4
overlays into 8-bit OME-TIFF stacks in video order. It derives Green excess
as `max(G - max(R, B), 0)` and retains the red component for context.
The Studio preview combines them into a green overlay on a grey background.
These conversions have no physical calibration. Keep the authors, source,
licence link and description of changes with any copies or adaptations.
The authors and PLOS have not endorsed this software.

The processing extra uses imageio-ffmpeg. Its Python wrapper and the FFmpeg
executable it supplies retain their respective licences.
