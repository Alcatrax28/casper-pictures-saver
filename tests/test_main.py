"""Lancement depuis les sources : dépendance manquante après un git pull."""

import os
import subprocess
import sys
import unittest
from unittest import mock

import main


def _missing(name):
    return ModuleNotFoundError(f"No module named '{name}'", name=name)


class LoadAppTest(unittest.TestCase):
    def test_missing_dependency_installed_then_loaded(self):
        app = object()
        with mock.patch.object(main.importlib, 'import_module', side_effect=[_missing('PySide6'), app]), \
                mock.patch.object(main.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)) as run:
            self.assertIs(main.load_app(), app)
        self.assertIn(str(main.REQUIREMENTS), run.call_args.args[0])

    def test_failed_install_explains(self):
        with mock.patch.object(main.importlib, 'import_module', side_effect=_missing('PySide6')), \
                mock.patch.object(main.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1)):
            with self.assertRaises(SystemExit) as cm:
                main.load_app()
        self.assertIn("pip install -r", str(cm.exception.code))

    def test_missing_opencv_detected_at_startup(self):
        """OpenCV absent (mise à jour depuis la v2.0) : l'interface ne doit pas se charger."""
        code = ("import sys; sys.modules['cv2'] = None\n"
                "try:\n    import gui.app\nexcept ModuleNotFoundError as e:\n    print(e.name)")
        out = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True,
                             cwd=main.REQUIREMENTS.parent, env={**os.environ, 'QT_QPA_PLATFORM': 'offscreen'})
        self.assertEqual(out.stdout.strip(), 'cv2')

    def test_our_own_bug_not_hidden(self):
        with mock.patch.object(main.importlib, 'import_module', side_effect=_missing('core.nope')), \
                mock.patch.object(main.subprocess, 'run') as run:
            with self.assertRaises(ModuleNotFoundError):
                main.load_app()
        run.assert_not_called()


if __name__ == '__main__':
    unittest.main()
