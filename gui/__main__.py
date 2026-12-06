import sys
from pathlib import Path

# Racine du projet dans le chemin : updater.restart() relance ce fichier
# directement (python …/gui/__main__.py), pas via « python -m gui ».
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gui.app import main  # noqa: E402

sys.exit(main())
