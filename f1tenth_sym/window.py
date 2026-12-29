"""The GUI in a window of its own. Started as a separate process by app.py or web_node.

Exits with 0 only when the user closes the window. Whoever starts it keeps our stdin open for as
long as it lives, so the window also disappears if that crashes or is killed.
"""
import json
import os
import signal
import subprocess
import sys

from PyQt5.QtCore import QSocketNotifier, Qt, QUrl
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWebEngineWidgets import QWebEngineProfile, QWebEngineView
from PyQt5.QtWidgets import QApplication, QMainWindow, QShortcut


def desktop_is_dark():
    """Qt 5 does not pass the desktop's dark mode on to web pages."""
    try:
        return 'dark' in subprocess.run(
            ['gsettings', 'get', 'org.gnome.desktop.interface', 'color-scheme'],
            capture_output=True, text=True, timeout=2.0).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False


def bag_path(mime):
    """The dropped rosbag folder or file, or None for anything else."""
    for url in mime.urls():
        path = url.toLocalFile()
        if os.path.isdir(path) or path.endswith(('.db3', '.mcap')):
            return path
    return None


class View(QWebEngineView):
    """A page only gets the contents of a dropped folder. Here its path is known, so the bag
    is read where it is instead of being copied through the page."""

    def dragEnterEvent(self, event):
        if bag_path(event.mimeData()):
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if bag_path(event.mimeData()):
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        path = bag_path(event.mimeData())
        if not path:
            return super().dropEvent(event)
        event.acceptProposedAction()
        self.page().runJavaScript(f'window.openBagPath && window.openBagPath({json.dumps(path)})')


def main():
    url, title = sys.argv[1:]
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C reaches us too; the node decides
    # Chromium refuses 3D on GPUs and drivers it does not trust, such as a PC without a GPU.
    os.environ.setdefault('QTWEBENGINE_CHROMIUM_FLAGS', '--ignore-gpu-blocklist')
    app = QApplication(sys.argv[:1])
    app.setApplicationName('f1tenth_sym')
    app.setDesktopFileName('f1tenth_sym')

    # A web view that is itself the window stays blank after being minimized, under GNOME's
    # window manager among others. Inside a window of its own it is drawn again.
    window = QMainWindow()
    window.setWindowTitle(title)
    # The GUI comes from this computer. A cache only kept showing the old files after an update.
    QWebEngineProfile.defaultProfile().setHttpCacheType(QWebEngineProfile.NoCache)
    view = View()
    view.setContextMenuPolicy(Qt.NoContextMenu)  # no Back / Reload / View source
    window.setCentralWidget(view)
    for keys in ('F5', 'Ctrl+R'):
        QShortcut(QKeySequence(keys), window, view.reload)

    node_gone = QSocketNotifier(sys.stdin.fileno(), QSocketNotifier.Read)
    node_gone.activated.connect(app.quit)

    screen = app.primaryScreen().availableGeometry()
    window.resize(min(1600, screen.width() * 9 // 10), min(1000, screen.height() * 9 // 10))
    view.load(QUrl(url + ('/?dark' if desktop_is_dark() else '/')))
    window.show()
    view.setFocus()  # the driving keys work without a click first
    code = app.exec_()
    view.page().deleteLater()  # before its profile, or Qt complains
    return code


if __name__ == '__main__':
    sys.exit(main())
