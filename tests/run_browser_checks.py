"""Exercise the installed editor on disposable synthetic data in real Chromium."""
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import numpy as np
from cytotoxicvision import create_project, create_demo, launch

ROOT = Path(__file__).resolve().parents[1]


def main():
    artifacts = ROOT / 'test-artifacts'
    artifacts.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix='cytotoxicvision-browser-') as temporary:
        collection = Path(temporary)
        demo = create_demo(collection / 'demo')
        for count in (1, 5):
            images = np.zeros((2, count, 64, 64), dtype=np.float32)
            images[:, :, 20:40, 20:40] = .7
            create_project(collection / f'scratch-{count}', images, axes='TCYX',
                           mask_names=[f'Layer {i+1}' for i in range(count)])
        with launch(demo, open_browser=False, discover=True) as editor:
            subprocess.run(['node', str(ROOT / 'tests/check_editor_browser.cjs'), editor.url,
                            str(artifacts / 'browser.json'), str(artifacts / 'editor.png')], check=True, cwd=ROOT)
            subprocess.run(['node', str(ROOT / 'tests/check_projects_browser.cjs'), editor.url,
                            str(artifacts / 'browser-projects.json')], check=True, cwd=ROOT)


if __name__ == '__main__':
    main()
