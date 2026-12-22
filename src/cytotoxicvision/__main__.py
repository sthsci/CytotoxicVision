"""Terminal entry point for project import and local review."""
import argparse
import time
from . import create_project, create_demo, launch, open_napari, export_masks


def main():
    parser = argparse.ArgumentParser(description='CytotoxicVision local mask editor')
    sub = parser.add_subparsers(dest='command', required=True)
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
    edit.add_argument('--port', type=int, default=0)
    edit.add_argument('--no-browser', action='store_true')
    edit.add_argument('--discover', action='store_true', help='List sibling CytotoxicVision projects')
    desktop = sub.add_parser('desktop', help='Open the correction editor in a separate desktop window')
    desktop.add_argument('project')
    companion = sub.add_parser('napari', help='Inspect original images and saved mask snapshots')
    companion.add_argument('project')
    export = sub.add_parser('export', help='Export all saved masks and their audit trail')
    export.add_argument('project')
    args = parser.parse_args()
    if args.command == 'demo':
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
    else:
        with launch(args.project, port=args.port, open_browser=not args.no_browser, discover=args.discover) as session:
            print(f'Editor: {session.url}\nPress Ctrl+C to stop.', flush=True)
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                pass


if __name__ == '__main__':
    main()
