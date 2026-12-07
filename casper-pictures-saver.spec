# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[('icon.png', '.'), ('models', 'models')],   # modèles de visages (F6)
    # Imports invisibles pour PyInstaller : faits dans des fonctions (Pillow, imagehash,
    # pillow-heif) ou par importlib (gui.app, chargé ainsi par main.py).
    hiddenimports=['gui.app', 'PIL.Image', 'imagehash', 'pillow_heif'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
# Le thème GTK de Qt est inutile sous KDE (les dialogues natifs passent par
# xdg-desktop-portal) mais entraîne GTK, ICU 78, cairo… (~60 Mo). On le retire,
# avec les bibliothèques dont lui seul a besoin — calculé ici plutôt qu'en dur,
# car la liste dépend des paquets du système qui compile.
import os
from PyInstaller.depend.bindepend import get_imports

_GTK_THEME = 'PySide6/Qt/plugins/platformthemes/libqgtk3.so'
_src = {dest: src for dest, src, _ in a.binaries}
_by_name = {os.path.basename(dest): dest for dest in _src}


def _deps(dest):
    try:
        names = (os.path.basename(d[0]) for d in get_imports(_src[dest]))
        return {_by_name[n] for n in names if n in _by_name}
    except Exception:
        return set()


def _closure(roots):
    seen, todo = set(), list(roots)
    while todo:
        d = todo.pop()
        if d not in seen:
            seen.add(d)
            todo += _deps(d)
    return seen


if _GTK_THEME in _src:
    _others = [d for d in _src if d != _GTK_THEME and '/' in d]   # modules Python et plugins Qt
    _drop = _closure([_GTK_THEME]) - _closure(_others)
    a.binaries = [b for b in a.binaries if b[0] not in _drop]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='casper-pictures-saver',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
