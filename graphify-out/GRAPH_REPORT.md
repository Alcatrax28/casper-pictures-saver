# Graph Report - Casper_Pictures_Saver  (2026-12-07)

## Corpus Check
- cluster-only mode — file stats not available

## Summary
- 604 nodes · 1353 edges · 21 communities (14 shown, 7 thin omitted)
- Extraction: 93% EXTRACTED · 7% INFERRED · 0% AMBIGUOUS · INFERRED: 90 edges (avg confidence: 0.86)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `eca64063`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- Fenêtre principale et page Télécharger
- Dates et renommage
- Pages Convertir, Renommer, Trier, Albums
- Téléchargement Android (cœur)
- Conversion (cœur)
- Mises à jour
- Tri par année et albums
- Documentation et dépendances
- Doublons
- Visages : noms et tests
- Montage KDE Connect
- Page Visages
- Point d'entrée
- Changelog et tests de mise à jour
- Icône
- Visages : détection et analyse
- Visages : base de données
- Visages : cadres sur la photo
- Visages : liste des visages
- Visages : rejet

## God Nodes (most connected - your core abstractions)
1. `Worker` - 32 edges
2. `FacesPage` - 29 edges
3. `ProgressPanel` - 27 edges
4. `RenamePage` - 24 edges
5. `DuplicatesPage` - 20 edges
6. `MainWindow` - 19 edges
7. `make_transform()` - 17 edges
8. `CheckTree` - 16 edges
9. `AlbumPage` - 15 edges
10. `FacesTest` - 15 edges

## Surprising Connections (you probably didn't know these)
- `UpdateBannerTest` --uses--> `MainWindow`  [INFERRED]
  tests/test_gui_update.py → gui/app.py
- `FacesPagesTest` --uses--> `FacesPage`  [INFERRED]
  tests/test_gui_faces.py → gui/faces_page.py
- `FacesPagesTest` --uses--> `AlbumPage`  [INFERRED]
  tests/test_gui_faces.py → gui/album_page.py
- `broken()` --calls--> `UpdateError`  [EXTRACTED]
  tests/test_gui_update.py → updater.py
- `CloseTest` --uses--> `MainWindow`  [INFERRED]
  tests/test_gui_close.py → gui/app.py

## Import Cycles
- None detected.

## Hyperedges (group relationships)
- **Flux de sauvegarde Android** — readme_kde_connect, readme_sftp_dbus_mount, readme_content_comparison_md5, readme_incremental_index_cache, readme_kdeconnect_reconnect [EXTRACTED 1.00]
- **Modules GUI F1-F5** — readme_f1_android_download, readme_f2_duplicate_detection, readme_f3_conversion, readme_f4_batch_rename, readme_f5_sort_by_date [EXTRACTED 1.00]
- **Dépendances Python** — requirements_pyside6_essentials, requirements_pillow, requirements_imagehash, requirements_pillow_heif [EXTRACTED 1.00]

## Communities (21 total, 7 thin omitted)

### Community 0 - "Fenêtre principale et page Télécharger"
Cohesion: 0.07
Nodes (6): BackupPage, _trash(), _check(), UpdateBanner, ProgressPanel, Worker

### Community 1 - "Dates et renommage"
Cohesion: 0.10
Nodes (17): apply(), _exif(), has_undo(), list_files(), _load_log(), make_transform(), plan(), _predefined() (+9 more)

### Community 2 - "Pages Convertir, Renommer, Trier, Albums"
Cohesion: 0.07
Nodes (5): AlbumPage, ConvertPage, RenamePage, SortPage, CheckTree

### Community 3 - "Téléchargement Android (cœur)"
Cohesion: 0.06
Nodes (13): backup(), BackupError, _copy_hashing(), file_signature(), find_source(), _free_dest(), index(), on_chunk() (+5 more)

### Community 4 - "Conversion (cœur)"
Cohesion: 0.05
Nodes (17): convert(), _convert_image(), _convert_video(), _duration_us(), is_video(), list_files(), missing_tool(), plan() (+9 more)

### Community 5 - "Mises à jour"
Cohesion: 0.08
Nodes (17): main(), _install(), check(), check_async(), _run(), _fetch_latest_tag(), _fetch_release(), install_binary() (+9 more)

### Community 6 - "Tri par année et albums"
Cohesion: 0.08
Nodes (14): copy_album(), exif_datetime(), filename_datetime(), _plausible(), video_datetime(), analyse(), detect_year(), is_video() (+6 more)

### Community 7 - "Documentation et dépendances"
Cohesion: 0.08
Nodes (25): Casper Pictures Saver, Détection de date (EXIF, nom, vidéo, mtime), Dossier Erreur_tri, F1 Téléchargement Android (KDE Connect), F2 Détection de doublons, F3 Conversion images/vidéos, F4 Renommage en lot, F5 Tri par date (+17 more)

### Community 8 - "Doublons"
Cohesion: 0.08
Nodes (16): delete(), find_duplicates(), fmt_date(), fmt_size(), fsize(), keep_best(), keep_newest(), keep_oldest() (+8 more)

### Community 9 - "Visages : noms et tests"
Cohesion: 0.17
Nodes (8): is_category(), name_faces(), people(), _person_id(), photos_with(), rename_person(), FacesTest, group_of()

### Community 12 - "Point d'entrée"
Cohesion: 0.26
Nodes (3): load_app(), LoadAppTest, _missing()

### Community 13 - "Changelog et tests de mise à jour"
Cohesion: 0.10
Nodes (7): ChangelogPage, to_html(), ChangelogTest, InstallBinaryTest, UpdateBannerTest, broken(), _wait()

### Community 16 - "Visages : détection et analyse"
Cohesion: 0.15
Nodes (12): delete_person(), detect(), groups(), ignore_faces(), _iou(), _matrix(), _models(), set_reference() (+4 more)

### Community 17 - "Visages : base de données"
Cohesion: 0.17
Nodes (5): connect(), delete_all(), list_images(), _relink(), scan()

## Knowledge Gaps
- **10 isolated node(s):** `Casper the white cat mascot (blue eyes, pink ears/nose)`, `Casper Pictures Saver App Icon (white cat line drawing)`, `Dossier Erreur_tri`, `Changelog (Aide → Changelog)`, `Intégration bureau KDE (.desktop)` (+5 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 210 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **7 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Worker` connect `Fenêtre principale et page Télécharger` to `Dates et renommage`, `Pages Convertir, Renommer, Trier, Albums`, `Conversion (cœur)`, `Mises à jour`, `Tri par année et albums`, `Doublons`, `Page Visages`?**
  _High betweenness centrality (0.065) - this node is a cross-community bridge._
- **Are the 2 inferred relationships involving `FacesPage` (e.g. with `MainWindow` and `FacesPagesTest`) actually correct?**
  _`FacesPage` has 2 INFERRED edges - model-reasoned connections that need verification._
- **What connects `Casper the white cat mascot (blue eyes, pink ears/nose)`, `Casper Pictures Saver App Icon (white cat line drawing)`, `Dossier Erreur_tri` to the rest of the system?**
  _10 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `Fenêtre principale et page Télécharger` be split into smaller, more focused modules?**
  _Cohesion score 0.068997668997669 - nodes in this community are weakly interconnected._
- **Why does `FacesPage` connect `Page Visages` to `Fenêtre principale et page Télécharger`, `Dates et renommage`, `Conversion (cœur)`, `Visages : base de données`, `Visages : cadres sur la photo`?**
  _High betweenness centrality (0.059) - this node is a cross-community bridge._
- **Should `Dates et renommage` be split into smaller, more focused modules?**
  _Cohesion score 0.10299003322259136 - nodes in this community are weakly interconnected._
- **Why does `ProgressPanel` connect `Fenêtre principale et page Télécharger` to `Doublons`, `Pages Convertir, Renommer, Trier, Albums`, `Page Visages`?**
  _High betweenness centrality (0.051) - this node is a cross-community bridge._