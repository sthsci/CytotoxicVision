"""Run the existing correction editor in its own Qt window."""
from pathlib import Path
import sys

from PyQt6.QtCore import QEvent, QTimer, Qt, QUrl
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication, QFileDialog, QMainWindow, QMessageBox
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PyQt6.QtWebEngineWidgets import QWebEngineView

from .launch import launch


class EditorPage(QWebEnginePage):
    def javaScriptConfirm(self, origin, message):
        answer = QMessageBox.question(
            self.parent(), 'CytotoxicVision', message,
            QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        return answer == QMessageBox.StandardButton.Ok


class EditorWindow(QMainWindow):
    def __init__(self, session):
        super().__init__()
        self.session = session
        self._close_accepted = False
        self._viewers = set()
        self._viewer_check = QTimer(self)
        self._viewer_check.setInterval(250)
        self._viewer_check.timeout.connect(self.check_viewers)
        self.setWindowTitle('CytotoxicVision · segmentation correction')
        self.resize(1440, 960)
        self.view = QWebEngineView(self)
        self.profile = QWebEngineProfile.defaultProfile()
        self.page = EditorPage(self.profile, self.view)
        self.view.setPage(self.page)
        self.setCentralWidget(self.view)
        self.profile.downloadRequested.connect(self.download)
        self.page.windowCloseRequested.connect(self.accept_close)
        self.page.newWindowRequested.connect(self.open_viewer)
        self.view.setUrl(QUrl(session.url))

    def open_viewer(self, request):
        if self._close_accepted or not self.session.thread.is_alive():
            return
        viewer = QWebEngineView(self)
        viewer.setWindowFlag(Qt.WindowType.Window)
        viewer.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        viewer.setWindowTitle('CytotoxicVision · Interactive scene')
        viewer.resize(1200, 900)
        page = EditorPage(self.profile, viewer)
        viewer.setPage(page)
        page.newWindowRequested.connect(self.open_viewer)
        page.windowCloseRequested.connect(viewer.close)
        viewer.destroyed.connect(lambda: self._viewers.discard(viewer))
        self._viewers.add(viewer)
        self._viewer_check.start()
        request.openIn(page)
        viewer.show()

    def close_viewers(self):
        self._viewer_check.stop()
        for viewer in tuple(self._viewers):
            viewer.close()
        self._viewers.clear()

    def check_viewers(self):
        if not self._viewers:
            self._viewer_check.stop()
        elif not self.session.thread.is_alive():
            self.close_viewers()

    def download(self, request):
        filename, _ = QFileDialog.getSaveFileName(
            self, 'Save exported file', request.suggestedFileName(),
        )
        if not filename:
            request.cancel()
            return
        path = Path(filename)
        request.setDownloadDirectory(str(path.parent))
        request.setDownloadFileName(path.name)
        request.accept()

    def accept_close(self):
        self._close_accepted = True
        self.close()

    def closeEvent(self, event):
        if self._close_accepted:
            self.close_viewers()
            self.session.close()
            event.accept()
        else:
            # RequestClose runs the editor's existing unsaved-change guard.
            event.ignore()
            self.page.triggerAction(QWebEnginePage.WebAction.RequestClose)


def run(project, *, studio=False, workspace=None, nk_demo=False):
    app = QApplication(sys.argv[:1])
    app.setApplicationName('CytotoxicVision')
    # The application-wide icon also identifies this process in the macOS Dock.
    app.setWindowIcon(QIcon(str(Path(__file__).resolve().with_name('icon.png'))))
    if studio:
        from .studio import launch_studio
        if not project:
            project = QFileDialog.getExistingDirectory(None, "Open an experiment, saved workspace or mask project")
            if not project:
                return
        folder = Path(project)
        if (folder / 'project.json').is_file():
            studio = False
            session = launch(folder, open_browser=False)
        else:
            if (folder / 'experiment.json').is_file():
                from .experiment import load_experiment
                project = load_experiment(folder)
            session = launch_studio(project, workspace=workspace, open_browser=False, nk_demo=nk_demo)
    else:
        session = launch(project, open_browser=False)
    with session:
        window = EditorWindow(session)
        if studio:
            window.setWindowTitle("CytotoxicVision · Experiment studio")
        window.show()
        app.exec()
        window.deleteLater()
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
