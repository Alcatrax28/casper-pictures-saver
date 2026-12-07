"""Changelog (menu Aide) et bannière de mise à jour (F9), sans réseau."""

import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

import updater
from core.changelog import ENTRIES
from gui.app import MainWindow
from gui.changelog_page import to_html


def _wait(worker):
    loop = QEventLoop()
    worker.finished.connect(loop.quit)
    QTimer.singleShot(5000, loop.quit)
    if worker.isRunning():
        loop.exec()
    QApplication.processEvents()


class ChangelogTest(unittest.TestCase):
    def test_all_versions_rendered_and_escaped(self):
        html = to_html(ENTRIES + [("v9", "test", ["[F9]  <script>", "      a < b."])])
        for version, _, _ in ENTRIES:
            self.assertIn(f"<h2>{version} ", html)
        self.assertNotIn("<script>", html)
        self.assertIn("a &lt; b.", html)

    def test_wrapped_lines_are_joined(self):
        html = to_html([("v1", "t", ["[F1]  Titre", "      début de", "      phrase. Suite"])])
        self.assertIn("début de phrase.", html)


class InstallBinaryTest(unittest.TestCase):
    def test_release_without_sha256_refused_before_download(self):
        release = ("v9.9.9", "https://example.invalid/bin", 10, None)
        with mock.patch.object(updater, '_fetch_release', lambda: release), \
                mock.patch.object(updater.urllib.request, 'urlopen') as urlopen:
            with self.assertRaisesRegex(updater.UpdateError, "SHA-256"):
                updater.install_binary()
        urlopen.assert_not_called()


class UpdateBannerTest(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.win = MainWindow()
        self.banner = self.win.banner
        self.info = []
        patches = [
            mock.patch.object(updater, 'check', lambda: "v9.9.9"),
            mock.patch.object(QMessageBox, 'question', lambda *a, **k: QMessageBox.Yes),
            mock.patch.object(QMessageBox, 'information', lambda *a, **k: self.info.append(a[2])),
            mock.patch.object(QMessageBox, 'warning', lambda *a, **k: self.info.append(a[2])),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.banner.check()
        _wait(self.banner.worker)

    def test_banner_shown_when_newer(self):
        self.assertFalse(self.banner.isHidden())
        self.assertIn("v9.9.9", self.banner.text.text())

    def test_binary_install_restarts(self):
        def fake_install(progress):
            progress(50, 100)
            progress(100, 100)
            return "v9.9.9"
        with mock.patch.object(updater, 'install_mode', lambda: 'binary'), \
                mock.patch.object(updater, 'install_binary', fake_install):
            self.banner.install()
            _wait(self.banner.worker)
        self.assertTrue(self.banner.restart_requested)
        self.assertIn("v9.9.9 installée", self.info[-1])

    def test_failed_install_keeps_running(self):
        def broken(progress):
            raise updater.UpdateError("Empreinte SHA-256 invalide")
        with mock.patch.object(updater, 'install_mode', lambda: 'binary'), \
                mock.patch.object(updater, 'install_binary', broken):
            self.banner.install()
            _wait(self.banner.worker)
        self.assertFalse(self.banner.restart_requested)
        self.assertIn("SHA-256", self.info[-1])
        self.assertIn("reste installée", self.info[-1])

    def test_no_auto_install_possible_shows_link(self):
        with mock.patch.object(updater, 'install_mode', lambda: None):
            self.banner.install()
        self.assertIn(updater.RELEASES_URL, self.info[-1])
        self.assertFalse(self.banner.restart_requested)


if __name__ == '__main__':
    unittest.main()
