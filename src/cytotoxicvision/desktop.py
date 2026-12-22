"""Run the existing correction editor in its own Qt window."""
from pathlib import Path
import sys

from PyQt6.QtCore import QEvent, QUrl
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
        self.setWindowTitle('CytotoxicVision · segmentation correction')
        self.resize(1440, 960)
        self.view = QWebEngineView(self)
        self.profile = QWebEngineProfile.defaultProfile()
        self.page = EditorPage(self.profile, self.view)
        self.view.setPage(self.page)
        self.setCentralWidget(self.view)
        self.profile.downloadRequested.connect(self.download)
        self.page.windowCloseRequested.connect(self.accept_close)
        self.view.setUrl(QUrl(session.url))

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
            self.session.close()
            event.accept()
        else:
            # RequestClose runs the editor's existing unsaved-change guard.
            event.ignore()
            self.page.triggerAction(QWebEnginePage.WebAction.RequestClose)


def run(project, *, studio=False, workspace=None, ctc_demo=False):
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
            session = launch_studio(project, workspace=workspace, open_browser=False, ctc_demo=ctc_demo)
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
