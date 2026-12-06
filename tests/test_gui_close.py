"""Fermer la fenêtre pendant une tâche doit l'arrêter proprement (pas d'abandon Qt)."""

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from core import rename as rn
from gui.app import MainWindow
from gui.widgets import Worker


def _slow_apply(folder, plan, progress, cancelled):
    return rn.apply(folder, plan, lambda *_: time.sleep(0.005), cancelled)


class CloseTest(unittest.TestCase):
    def test_close_waits_and_keeps_undo_log(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for i in range(500):
                (d / f"f{i:03d}.jpg").write_text("x")
            plan = rn.plan(rn.list_files(d, False), rn.make_transform(1, prefix="P_"))

            win = MainWindow()
            page = win.stack.widget(3)
            page.worker = Worker(_slow_apply, d, plan)
            page.worker.start()
            while not any(d.glob("P_*")):        # fermer pendant le renommage
                time.sleep(0.01)
            win.close()

            self.assertFalse(page.worker.isRunning())
            renamed = len(list(d.glob("P_*")))
            self.assertTrue(0 < renamed < 500, renamed)        # arrêté en cours de route
            self.assertEqual(len(rn._load_log(d)), renamed)    # journal bien écrit
            app.processEvents()


if __name__ == '__main__':
    unittest.main()
