"""Casper Pictures Saver — point d'entrée (interface graphique PySide6)."""

import importlib
import subprocess
import sys
from pathlib import Path

REQUIREMENTS = Path(__file__).resolve().with_name('requirements.txt')


def load_app():
    """
    Importe l'interface. Depuis les sources, une mise à jour (git pull) peut
    apporter une dépendance absente du venv (ex. PySide6 en v2.0.0, quand la
    v1.6.0 se met à jour) : on l'installe depuis requirements.txt au lieu de planter.
    """
    try:
        return importlib.import_module('gui.app')
    except ModuleNotFoundError as e:
        if getattr(sys, 'frozen', False) or (e.name or '').split('.')[0] in ('gui', 'core'):
            raise   # binaire, ou bug de notre code : rien à installer
        missing = e.name
    print(f"Module « {missing} » absent : installation des dépendances "
          f"({REQUIREMENTS.name}), patientez…", file=sys.stderr, flush=True)
    r = subprocess.run([sys.executable, '-m', 'pip', 'install', '-r', str(REQUIREMENTS)])
    if r.returncode != 0:
        sys.exit("Installation impossible. Lancez à la main :\n"
                 f"  {sys.executable} -m pip install -r {REQUIREMENTS}")
    importlib.invalidate_caches()
    return importlib.import_module('gui.app')


if __name__ == "__main__":
    sys.exit(load_app().main())
