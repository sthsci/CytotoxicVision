"""Launch the existing browser editor and an optional napari viewing companion."""
from __future__ import annotations
import atexit
import importlib.util
import subprocess
import sys
from pathlib import Path
import threading
import webbrowser
import numpy as np

from .project import Dataset
from .review import ReviewStore, ReviewRuns, make_server


class EditorSession:
    """A running localhost editor. Keep this handle and call close() when finished."""
    def __init__(self, server, runs):
        self.server, self.runs = server, runs
        self.url = f"http://127.0.0.1:{server.server_port}"
        self.thread = threading.Thread(target=server.serve_forever, daemon=True)
        self.thread.start()
        self.closed = False
        atexit.register(self.close)

    def close(self):
        if not self.closed:
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(timeout=5)
            for dataset in self.runs.datasets.values():
                dataset.close()
            self.closed = True
            atexit.unregister(self.close)

    def _repr_html_(self):
        return f'<a href="{self.url}" target="_blank" rel="noopener">Open CytotoxicVision mask editor</a>'

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def launch(project, *, port=0, open_browser=True, discover=False):
    """Start a non-blocking local editor; images stay on this machine.

    In Jupyter, display the returned session to open the editor in a browser tab.
    Set discover=True to list sibling CytotoxicVision projects in its selector.
    An explicitly created project is required; research folders are not scanned.
    """
    dataset = Dataset(project)
    store = ReviewStore(dataset, dataset.run / 'review')
    runs = ReviewRuns(store, discover=discover)
    session = EditorSession(make_server(store, port, runs=runs), runs)
    if open_browser:
        webbrowser.open(session.url)
    return session


def launch_desktop(project):
    """Open the full editor in a separate desktop process and return its handle.

    Install the desktop extra in this Python environment. In Jupyter, no Qt
    event-loop magic is needed. Save and close through the editor window;
    terminating the returned process would discard any unsaved edits.
    """
    project = Path(project).expanduser().resolve()
    dataset = Dataset(project)
    dataset.close()
    try:
        available = importlib.util.find_spec('PyQt6.QtWebEngineWidgets') is not None
    except ModuleNotFoundError:
        available = False
    if not available:
        raise ImportError('Install desktop support: python -m pip install "cytotoxicvision[desktop]"')
    # Detach notebook output pipes; Qt startup errors remain in the project log.
    review = project / 'review'
    review.mkdir(exist_ok=True)
    with (review / 'desktop.log').open('ab') as log:
        return subprocess.Popen(
            [sys.executable, '-m', 'cytotoxicvision', 'desktop', str(project)],
            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            start_new_session=True,
        )


def open_napari(project):
    """Open original images and saved masks in an optional, read-only napari view.

    Use ``%gui qt`` first in a local Jupyter kernel. The native window uses the
    same machine as the kernel. Reopen it to refresh newly saved corrections.
    Use the correction editor to keep changes in its revision journal.
    """
    try:
        import napari
    except ImportError as exc:
        raise ImportError('Install the companion with: python -m pip install ".[napari]"') from exc
    dataset = Dataset(project)
    store = ReviewStore(dataset, dataset.run / 'review')
    viewer = napari.Viewer(title='CytotoxicVision · saved-mask companion')
    raw = dataset.arrays['images']
    for c, name in enumerate(dataset.metadata['channel_names']):
        viewer.add_image(raw[:, c], name=name, blending='additive')
    with store.connect() as db:
        db.execute('BEGIN')
        for c, name in enumerate(dataset.channels):
            labels = np.stack([store.plane(dataset.predictions('image', t)[c], store.latest(db, 'image', t, c))
                               for t in dataset.frames['image']])
            layer = viewer.add_labels(labels, name=name + ' · saved snapshot')
            layer.editable = False
    viewer.dims.axis_labels = ('Frame', 'Y', 'X')
    return viewer
