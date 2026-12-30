"""Terminal entry point for project import and local review."""
import argparse
import json
import os
from pathlib import Path
import secrets
import time
from urllib.parse import quote
from . import create_project, create_demo, launch, open_napari, export_masks


def _serve(session, label, password=None):
    with session:
        url = session.url
        if password and not os.environ.get('CV_PASSWORD'):
            url += '/login/' + quote(password, safe='')
        print(f'{label}: {url}\nPress Ctrl+C to stop.', flush=True)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass


def main():
    parser = argparse.ArgumentParser(description='CytotoxicVision local mask editor')
    sub = parser.add_subparsers(dest='command', required=True)
    studio = sub.add_parser('studio', help='Open an experiment in a desktop window or local browser')
    studio.add_argument('root', nargs='?', help='Image folder. Omit for a desktop folder picker.')
    studio.add_argument('--workspace', help='Analysis directory outside the raw data, if desired')
    studio.add_argument('--browser', action='store_true', help='Use the default browser instead of Qt')
    studio.add_argument('--demo', action='store_true', help='Open the NK cell tutorial and local movie cache')
    demo = sub.add_parser('demo', help='Create synthetic data without opening the editor')
    demo.add_argument('project')
    demo.add_argument('--scratch', action='store_true')
    create = sub.add_parser('create', help='Copy TIFF images and optional integer masks into a new project')
    create.add_argument('project')
    create.add_argument('--images', required=True)
    create.add_argument('--masks')
    create.add_argument('--axes', help='Explicit image dimensions, e.g. TYX or TCYX')
    create.add_argument('--mask-axes')
    create.add_argument('--channel-names', nargs='+')
    create.add_argument('--mask-names', nargs='+')
    create.add_argument('--image-channels', type=int, nargs='+')
    edit = sub.add_parser('edit', help='Open the editor in a local browser')
    edit.add_argument('project')
    for command in (studio, edit):
        command.add_argument('--port', type=int, default=0, help='Local HTTP port (default: auto, 8765 in Docker)')
        command.add_argument('--no-browser', action='store_true', help='Serve without opening a browser')
        command.add_argument('--container', action='store_true', help='Serve inside Docker with local sign-in')
    edit.add_argument('--discover', action='store_true', help='List sibling CytotoxicVision projects')
    desktop = sub.add_parser('desktop', help='Open the correction editor in a separate desktop window')
    desktop.add_argument('project')
    companion = sub.add_parser('napari', help='Inspect original images and saved mask snapshots')
    companion.add_argument('project')
    export = sub.add_parser('export', help='Export all saved masks and their audit trail')
    export.add_argument('project')
    analyse = sub.add_parser('analysis', help='Inspect saved analysis revisions or export reviewed results')
    analyse.add_argument('project')
    analyse.add_argument('--history', action='store_true')
    analyse.add_argument('--export', metavar='NEW_DIRECTORY')
    analyse.add_argument('--stage', choices=('tracking', 'interactions'), default='interactions', help='Export approved tracks alone or reviewed interactions')
    analyse.add_argument('--diagnostic', action='store_true', help='Include unreviewed diagnostic records in the export')
    scene = sub.add_parser('scene', help='Export approved masks and tracks as PNG and interactive HTML')
    scene.add_argument('project')
    scene.add_argument('destination', help='New output directory')
    scene.add_argument('--frame', type=int, default=0, help='Zero-based local frame')
    scene.add_argument('--view', choices=('top', 'oblique'), default='oblique')
    scene.add_argument('--width', type=int, default=1600)
    scene.add_argument('--height', type=int, default=1200)
    scene.add_argument('--transparent', action='store_true', help='Transparent PNG background')
    work = sub.add_parser('worker', help='Execute a validated immutable stage task')
    work.add_argument('task')
    job = sub.add_parser('job', help='Inspect, cancel, collect or retry a saved stage job')
    job.add_argument('action', choices=('status', 'cancel', 'collect', 'retry'))
    job.add_argument('directory')
    args = parser.parse_args()
    password = None
    if getattr(args, 'container', False):
        if not (Path('/.dockerenv').exists() or Path('/run/.containerenv').exists() or os.getenv('CV_CONTAINER') == '1'):
            parser.error('--container is only for use inside a container. Use --no-browser on the host.')
        password = os.environ.get('CV_PASSWORD') or secrets.token_urlsafe(32)
        if len(password) < 16:
            parser.error('CV_PASSWORD must have at least 16 characters.')
        args.port = args.port or 8765
        args.no_browser = True
    if hasattr(args, 'port') and not 0 <= args.port <= 65535:
        parser.error('Choose a port between 0 and 65535.')
    if args.command == 'studio':
        from . import launch_studio
        if not args.root and (args.demo or args.browser or args.no_browser):
            parser.error('Specify a source folder for this mode.')
        if args.demo:
            root = Path(args.root).expanduser().absolute()
            root.mkdir(exist_ok=True, parents=True)
            from .nk import check_demo_folder
            try:
                check_demo_folder(root)
            except FileExistsError as exc:
                parser.error(str(exc))
            args.root = root
            args.workspace = args.workspace or root.with_name(root.name + '-analysis')
        if password:
            from .experiment import open_experiment
            from .studio import StudioSession
            exp = open_experiment(args.root, workspace=args.workspace, folder_levels=['dataset'] if args.demo else None)
            return _serve(StudioSession(exp, args.port, password=password, nk_demo=args.demo), 'Experiment', password)
        if not (args.browser or args.no_browser):
            from .desktop import run
            return run(args.root, studio=True, workspace=args.workspace, nk_demo=args.demo)
        _serve(launch_studio(args.root, workspace=args.workspace, port=args.port, open_browser=not args.no_browser,
                             nk_demo=args.demo), 'Experiment')
    elif args.command == 'analysis':
        from .analysis import AnalysisStore
        with AnalysisStore(args.project) as store:
            result = store.export(args.export, reviewed_only=not args.diagnostic, stage=args.stage) if args.export else store.history() if args.history else store.state()
            print(json.dumps(result, indent=2, allow_nan=False))
    elif args.command == 'scene':
        from .analysis import AnalysisStore
        with AnalysisStore(args.project) as store:
            result = store.export_scene(args.destination, frame=args.frame, view=args.view,
                                        width=args.width, height=args.height, transparent=args.transparent)
            print(json.dumps(result, indent=2, allow_nan=False))
    elif args.command == 'worker':
        from .worker import run
        print(json.dumps(run(args.task), indent=2, allow_nan=False))
    elif args.command == 'job':
        from . import scheduler
        print(json.dumps(getattr(scheduler, args.action)(args.directory), indent=2, allow_nan=False))
    elif args.command == 'demo':
        print(create_demo(args.project, scratch=args.scratch))
    elif args.command == 'create':
        print(create_project(args.project, args.images, args.masks, axes=args.axes, mask_axes=args.mask_axes,
                             channel_names=args.channel_names, mask_names=args.mask_names, image_channels=args.image_channels))
    elif args.command == 'export':
        print(export_masks(args.project)['directory'])
    elif args.command == 'desktop':
        from .desktop import run
        run(args.project)
    elif args.command == 'napari':
        open_napari(args.project)
        import napari
        napari.run()
    elif password:
        from .launch import EditorSession
        from .project import Dataset
        from .review import ReviewRuns, ReviewStore, make_server
        dataset = Dataset(args.project)
        store = ReviewStore(dataset, dataset.run / 'review')
        runs = ReviewRuns(store, discover=args.discover)
        server = make_server(store, args.port, runs, password=password)
        _serve(EditorSession(server, runs), 'Editor', password)
    else:
        _serve(launch(args.project, port=args.port, open_browser=not args.no_browser, discover=args.discover), 'Editor')


if __name__ == '__main__':
    main()
