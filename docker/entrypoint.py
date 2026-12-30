"""Launch the selected local-only server or populate the persistent model cache."""
import os
from pathlib import Path
import sys


def arguments(mode, data, workspace, port):
    flags = ['--container', '--port', str(port)]
    if mode == 'editor':
        if not (workspace / 'project.json').is_file():
            raise SystemExit('Set CV_WORKSPACE to an existing editor project containing project.json.')
        return ['edit', str(workspace), '--no-browser', *flags]
    if mode != 'studio':
        raise SystemExit('Choose CV_MODE=studio or CV_MODE=editor.')
    if (workspace / 'project.json').exists():
        raise SystemExit('This is an editor project. Use CV_MODE=editor to open it.')
    if data:
        if not data.is_dir() or data.samefile(workspace):
            raise SystemExit('Mount a separate read-only image folder at /data.')
        return ['studio', str(data), '--workspace', str(workspace), *flags]
    return ['studio', str(workspace / 'nk-demo'), '--demo',
            '--workspace', str(workspace / 'nk-demo-analysis'), *flags]


def warmup():
    import numpy as np
    from cytotoxicvision import clear_model_cache, segment

    y, x = np.ogrid[:128, :128]
    image = np.exp(-((y-64)**2 + (x-64)**2) / 250).astype('float32')
    for method, name in [('cellpose', 'cpsam'), ('cellpose', 'cpsam_v2'),
                         ('cellpose', 'cpdino'), ('cellpose', 'cpdino-vitb'),
                         ('stardist', '2D_versatile_fluo'),
                         ('stardist', '2D_paper_dsb2018')]:
        print(f'Preparing {name}…', flush=True)
        labels = segment(image, method=method, model=name)
        if labels.shape != image.shape:
            raise RuntimeError(f'{name} failed the inference check')
        clear_model_cache()
    print('Model weights cached and test predictions complete.')


def main():
    workspace = Path('/workspace')
    owner = workspace.stat()
    if os.getuid() == 0 and owner.st_uid != 0:
        os.setgroups([])
        os.setgid(owner.st_gid)
        os.setuid(owner.st_uid)
    # Keras otherwise redirects downloads to ephemeral /tmp on a cache permission error.
    for key in ('KERAS_HOME', 'CELLPOSE_LOCAL_MODELS_PATH'):
        path = Path(os.environ[key])
        if path.exists() and not os.access(path, os.W_OK):
            path = path.with_name(f'{path.name}-{os.getuid()}')
            os.environ[key] = str(path)
        path.mkdir(exist_ok=True)
        if not os.access(path, os.W_OK):
            raise SystemExit(f'Cannot write to {path}. Check Docker model volume permissions.')
    if sys.argv[1:] == ['warmup']:
        warmup()
        return
    if sys.argv[1:] not in ([], ['data']):
        raise SystemExit('Expected no arguments, data or warmup.')
    data = Path('/data') if sys.argv[1:] or os.environ.get('CV_INPUT') else None
    if data and not os.statvfs(data).f_flag & os.ST_RDONLY:
        raise SystemExit('Mount the raw image directory read-only, e.g. -v /path/to/images:/data:ro.')
    command = arguments(os.getenv('CV_MODE', 'studio'), data, workspace, os.getenv('CV_PORT', '8765'))
    os.execvp('cytotoxicvision', ['cytotoxicvision', *command])


if __name__ == '__main__':
    main()
