# Graph Report - Casper_Pictures_Saver  (2026-12-08)

## Corpus Check
- 38 files · ~23,816 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 7 file(s) not represented in the graph (top: .onnx 4, (none) 1, .spec 1)

## Summary
- 630 nodes · 1427 edges · 15 communities (13 shown, 2 thin omitted)
- Extraction: 94% EXTRACTED · 6% INFERRED · 0% AMBIGUOUS · INFERRED: 91 edges (avg confidence: 0.85)
- Token cost: 145,919 input · 0 output

## Graph Freshness
- Built from commit: `54a2e6fa`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- Dates et renommage
- Pages Convertir, Renommer, Trier, Albums
- Téléchargement Android (cœur)
- Conversion (cœur)
- Mises à jour
- Tri par année et albums
- Documentation et dépendances
- Doublons
- faces.py
- BackupPage
- FacesPage
- Worker
- MainWindow
- Icône

## God Nodes (most connected - your core abstractions)
1. `FacesPage` - 36 edges
2. `Worker` - 32 edges
3. `ProgressPanel` - 27 edges
4. `RenamePage` - 23 edges
5. `DuplicatesPage` - 19 edges
6. `name_faces()` - 18 edges
7. `FacesTest` - 18 edges
8. `make_transform()` - 17 edges
9. `CheckTree` - 16 edges
10. `AlbumPage` - 15 edges

## Surprising Connections (you probably didn't know these)
- `CloseTest` --uses--> `MainWindow`  [INFERRED]
  tests/test_gui_close.py → gui/app.py
- `broken()` --calls--> `UpdateError`  [EXTRACTED]
  tests/test_gui_update.py → updater.py
- `face_of()` --calls--> `_unit()`  [EXTRACTED]
  tests/test_faces.py → core/faces.py
- `fake_animals()` --calls--> `_unit()`  [EXTRACTED]
  tests/test_faces.py → core/faces.py
- `FacesPagesTest` --uses--> `FacesPage`  [INFERRED]
  tests/test_gui_faces.py → gui/faces_page.py

## Import Cycles
- None detected.

## Hyperedges (group relationships)
- **Flux de sauvegarde Android** — readme_kde_connect, readme_sftp_dbus_mount, readme_content_comparison_md5, readme_incremental_index_cache, readme_kdeconnect_reconnect [EXTRACTED 1.00]
- **Modules GUI F1-F5** — readme_f1_android_download, readme_f2_duplicate_detection, readme_f3_conversion, readme_f4_batch_rename, readme_f5_sort_by_date [EXTRACTED 1.00]
- **Dépendances Python** — requirements_pyside6_essentials, requirements_pillow, requirements_imagehash, requirements_pillow_heif [EXTRACTED 1.00]

## Communities (15 total, 2 thin omitted)

### Community 1 - "Dates et renommage"
Cohesion: 0.11
Nodes (17): exif_datetime(), apply(), _exif(), has_undo(), list_files(), _load_log(), make_transform(), plan() (+9 more)

### Community 2 - "Pages Convertir, Renommer, Trier, Albums"
Cohesion: 0.07
Nodes (6): is_video(), AlbumPage, ConvertPage, RenamePage, SortPage, CheckTree

### Community 3 - "Téléchargement Android (cœur)"
Cohesion: 0.06
Nodes (13): backup(), BackupError, _copy_hashing(), file_signature(), find_source(), _free_dest(), index(), on_chunk() (+5 more)

### Community 4 - "Conversion (cœur)"
Cohesion: 0.07
Nodes (15): convert(), _convert_image(), _convert_video(), _duration_us(), is_video(), list_files(), missing_tool(), plan() (+7 more)

### Community 5 - "Mises à jour"
Cohesion: 0.08
Nodes (16): _install(), InstallBinaryTest, check(), check_async(), _run(), _fetch_latest_tag(), _fetch_release(), install_binary() (+8 more)

### Community 6 - "Tri par année et albums"
Cohesion: 0.08
Nodes (12): copy_album(), filename_datetime(), _plausible(), video_datetime(), analyse(), detect_year(), list_media(), _size() (+4 more)

### Community 7 - "Documentation et dépendances"
Cohesion: 0.08
Nodes (25): Casper Pictures Saver, Détection de date (EXIF, nom, vidéo, mtime), Dossier Erreur_tri, F1 Téléchargement Android (KDE Connect), F2 Détection de doublons, F3 Conversion images/vidéos, F4 Renommage en lot, F5 Tri par date (+17 more)

### Community 8 - "Doublons"
Cohesion: 0.07
Nodes (16): delete(), find_duplicates(), fmt_date(), fmt_size(), fsize(), keep_best(), keep_newest(), keep_oldest() (+8 more)

### Community 9 - "faces.py"
Cohesion: 0.06
Nodes (29): _animal_models(), connect(), delete_all(), detect(), detect_animals(), faces(), groups(), _iou() (+21 more)

### Community 10 - "BackupPage"
Cohesion: 0.09
Nodes (4): DeviceMount, _lazy_unmount(), list_devices(), BackupPage

### Community 11 - "FacesPage"
Cohesion: 0.10
Nodes (8): delete_person(), ignore_faces(), photo_faces(), set_reference(), FacesPage, _pixmap(), FacesPagesTest, _wait()

### Community 12 - "Worker"
Cohesion: 0.05
Nodes (8): _trash(), _check(), UpdateBanner, ProgressPanel, Worker, face_of(), fake_animals(), fake_detect()

### Community 13 - "MainWindow"
Cohesion: 0.09
Nodes (8): main(), MainWindow, ChangelogPage, to_html(), ChangelogTest, UpdateBannerTest, broken(), restart()

## Knowledge Gaps
- **10 isolated node(s):** `Casper the white cat mascot (blue eyes, pink ears/nose)`, `Casper Pictures Saver App Icon (white cat line drawing)`, `Dossier Erreur_tri`, `Changelog (Aide → Changelog)`, `Intégration bureau KDE (.desktop)` (+5 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 218 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **2 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `FacesPage` connect `FacesPage` to `faces.py`, `Pages Convertir, Renommer, Trier, Albums`, `Worker`, `MainWindow`?**
  _High betweenness centrality (0.076) - this node is a cross-community bridge._
- **Are the 2 inferred relationships involving `FacesPage` (e.g. with `MainWindow` and `FacesPagesTest`) actually correct?**
  _`FacesPage` has 2 INFERRED edges - model-reasoned connections that need verification._
- **What connects `Casper the white cat mascot (blue eyes, pink ears/nose)`, `Casper Pictures Saver App Icon (white cat line drawing)`, `Dossier Erreur_tri` to the rest of the system?**
  _10 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `Dates et renommage` be split into smaller, more focused modules?**
  _Cohesion score 0.11097560975609756 - nodes in this community are weakly interconnected._
- **Why does `Worker` connect `Worker` to `Dates et renommage`, `Pages Convertir, Renommer, Trier, Albums`, `Conversion (cœur)`, `Mises à jour`, `Tri par année et albums`, `Doublons`, `BackupPage`, `FacesPage`?**
  _High betweenness centrality (0.065) - this node is a cross-community bridge._
- **Should `Pages Convertir, Renommer, Trier, Albums` be split into smaller, more focused modules?**
  _Cohesion score 0.06612021857923497 - nodes in this community are weakly interconnected._
- **Why does `ProgressPanel` connect `Worker` to `Doublons`, `FacesPage`, `Pages Convertir, Renommer, Trier, Albums`, `BackupPage`?**
  _High betweenness centrality (0.050) - this node is a cross-community bridge._