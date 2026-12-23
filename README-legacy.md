[**Current README**](README.md) · **Legacy README (2025)**

# CytotoxicVision — Legacy pipeline (2025)

This page preserves the original notebook-based software for analysing NK–target cell interactions, before the current mask editor. It restores the workflow, pipeline schematic and GIF from the [31 August 2025 README](https://github.com/sthsci/CytotoxicVision/blob/e0433dd/README.md). The legacy scripts, tutorial and figures remain in this repository.

For the current software and installation instructions, see the [main README](README.md).

## Overview

The original pipeline analyses time-lapse fluorescence microscopy data of NK cell interactions with 721.221 target cells. It combines cell segmentation, tracking, fluorescence quantification and contact analysis using Cellpose, CellDetective and btrack to extract features at the single-cell and population level. The visualisations and population-level statistics are at a **demonstration stage**.

## Original pipeline schematic

![Original CytotoxicVision pipeline schematic](Figures/Cyto_Visual.jpg)

The pipeline begins by importing multi-channel time-lapse microscopy images, including NK cells (Calcein Red-Orange), 721.221 target cells (Calcein Green), and a death reporter (TO-PRO-3). Pre-processing involves channel unmixing and temporal normalisation, followed by single-cell segmentation with Cellpose to generate per-channel masks. Target cell masks are then merged with death reporter masks using CellDetective. Using btrack, segmented cells are tracked over time to extract trajectories, while regional features such as per-cell fluorescence intensities are quantified to distinguish live from dead targets. Finally, the masks, fluorescence data, and trajectories are integrated to study NK–target interactions, migration dynamics, and temporal fluorescence changes.

## Original GIF: single-cell dynamics

![Animated example of tumour-cell fluorescence, migration and contact behaviour](Figures/animation_Tu_12.gif)

This animated example demonstrates the temporal progression of fluorescence intensity, migration and contact behaviour of an individual tumour cell.

## Getting started with the legacy software

The original analysis scripts are in [`Cyto-Visual/`](Cyto-Visual/), and [`tutorial.ipynb`](tutorial.ipynb) provides the notebook workflow. The original dependency list is preserved in [`requirements.txt`](requirements.txt).

From the repository root, the original installation command is:

```bash
pip install -r requirements.txt
```

Then open [`tutorial.ipynb`](tutorial.ipynb) in Jupyter and follow its analysis steps.

## Demonstration notebook figures

The demonstration figures were stripped from the GitHub version of [`tutorial.ipynb`](tutorial.ipynb) because of file size limitations.

The original README also provided a [full notebook with figures for Imperial College London users](https://imperiallondon-my.sharepoint.com/:u:/g/personal/eu23_ic_ac_uk/EaBoyv_kXF1GnC3aIKC4hHMBvxxCVeOU45U2emkjyaiJdg?e=0Tg4NM). That historical link was restricted to Imperial College London accounts.

## Original 2025 citation

The original README supplied this citation for the legacy software:

> Elephes Sung, Cathal Hosty, Daniel O'Halon, & Ruben Perez-Carrasco. (2025). *CytotoxicVision*. Zenodo. https://doi.org/10.5281/zenodo.17011641

<details>
<summary><strong>BibTeX</strong></summary>

```bibtex
@software{cytotoxicvision_2025,
  author       = {Elephes Sung and Cathal Hosty and Daniel O'Halon and Ruben Perez-Carrasco},
  title        = {CytotoxicVision: A Pipeline for Single-Cell Tracking and Fluorescence Analysis},
  year         = 2025,
  publisher    = {Zenodo},
  doi          = {10.5281/zenodo.17011641},
  url          = {https://doi.org/10.5281/zenodo.17011641}
}
```

</details>
