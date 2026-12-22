"""Run the browser workflow against three synthetic microscopy acquisitions."""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
import tifffile

from cytotoxicvision.studio import launch_studio

ROOT = Path(__file__).resolve().parents[1]


def acquisitions(root):
    y, x = np.indices((192, 192))
    for donor in range(1, 4):
        folder = root / f'D0{donor}' / 'control'
        folder.mkdir(parents=True)
        frames = []
        for t in range(2):
            image = np.zeros(x.shape, np.float32)
            for i in (34, 96, 158):
                for j in (34, 96, 158):
                    r2 = (x - i - 2 * t) ** 2 + (y - j - donor) ** 2
                    image += 36000 * np.exp(-r2 / 180)
            frames.append(image.astype(np.uint16))
        tifffile.imwrite(folder / 'field.ome.tif', np.stack(frames), photometric='minisblack',
                         metadata={'axes': 'TYX', 'Channel': {'Name': ['Nuclei']}, 'TimeIncrement': 15})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--nk-demo", action="store_true", help="Also download and review the CC BY 4.0 PLOS movies")
    args = parser.parse_args()
    artifacts = ROOT / 'test-artifacts'
    artifacts.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix='cytotoxicvision-studio-') as tmp:
        source = Path(tmp) / 'Microscopy'
        workspace = Path(tmp) / 'Analysis'
        acquisitions(source)
        with launch_studio(source, workspace=workspace, open_browser=False) as studio:
            subprocess.run(['node', str(ROOT / 'tests/check_studio_browser.cjs'), studio.url,
                            str(artifacts)], check=True, cwd=ROOT)
        manifest = json.loads((workspace / 'training' / 'curated' / 'manifest.json').read_text())
        assert manifest['counts'] == {'train': 1, 'validation': 1, 'test': 1}
        assert {r['group'] for r in manifest['records']} == {'D01', 'D02', 'D03'}
        assert all(r['frame'] == 0 and r['status'] == 'correct' for r in manifest['records'])
        assert len(list(source.rglob('*tif'))) == 3
        if args.nk_demo:
            demo = Path(tmp) / "nk-demo"
            demo.mkdir()
            with launch_studio(demo, workspace=Path(tmp) / "nk-demo-analysis",
                               open_browser=False, nk_demo=True) as studio:
                subprocess.run(["node", str(ROOT / "tests/check_nk_browser.cjs"), studio.url],
                               check=True, cwd=ROOT)


if __name__ == '__main__':
    main()
