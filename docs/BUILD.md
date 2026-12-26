# Guide de compilation (.exe)

Crée un exécutable Windows autonome `dist/YouTubeConverter.exe` à partir de la
version pywebview.

## Prérequis

1. **Python 3.9+**
2. Dépendances + outils de build installés :
   ```bash
   pip install -e ".[build]"
   ```
3. **WebView2 Runtime** sur la machine cible (préinstallé sur Win 10/11).
4. **FFmpeg** sur la machine **qui compile** : dans le PATH, ou désigné par la
   variable `FFMPEG_EXE`. Il est embarqué dans l'exe (build GPL) ; la compilation
   s'arrête s'il est introuvable.

## Build

Depuis la **racine du projet** :

```bash
pyinstaller --clean --noconfirm packaging/youtube_converter.spec
```

ou via le script (qui se place tout seul à la racine) :

```bash
python packaging/build.py
```

Résultat : `dist/YouTubeConverter.exe`.

> ⚠️ Fermez l'application avant de recompiler, sinon PyInstaller renvoie
> « Accès refusé » (l'exe est verrouillé).

## L'icône

L'icône (`packaging/icon/icon.ico`) est générée par script :

```bash
python packaging/icon/make_icon.py
```

Modifiez `make_icon.py` pour changer le motif/les couleurs, régénérez, puis
recompilez (la spec référence `packaging/icon/icon.ico`).

## Ce qui est embarqué automatiquement

- Runtime Python + pywebview + bridges WebView2 (pythonnet / clr_loader)
- Le package `youtube_converter` (compilé)
- Les resources : `resources/web/` (frontend) et `resources/translations/`
- yt-dlp et ses extracteurs
- `ffmpeg.exe` (sans `ffprobe` : yt-dlp s'en passe)

## Ce qui est créé au premier lancement (dans %APPDATA%)

- `%APPDATA%\YouTubeConverter\settings.json`
- `%APPDATA%\YouTubeConverter\download_history.json`
- `%APPDATA%\YouTubeConverter\logs\youtube_converter.log`

## Dépannage

| Erreur | Cause / solution |
|--------|------------------|
| `Accès refusé` sur `YouTubeConverter.exe` | L'app tourne encore — fermez-la |
| `script ... __main__.py not found` | Lancer depuis la racine (la spec s'auto-ancre via `SPECPATH`) |
| La fenêtre ne s'ouvre pas sur la cible | Installer le WebView2 Runtime (Microsoft) |
| `FFmpeg not found` pendant le build | Ajouter FFmpeg au PATH ou définir `FFMPEG_EXE` |

## Publier une version

1. Mettre à jour yt-dlp : `pip install -U yt-dlp`.
2. Changer le numéro dans `pyproject.toml` et `src/youtube_converter/__init__.py`.
3. Lancer les tests, puis compiler et essayer l'exe.
4. Publier l'exe **avec `packaging/FFmpeg-LICENSE.txt`** (obligation de la licence GPL).
   Si la version de FFmpeg change, mettre à jour la version et les liens de ce fichier.

```bash
gh release create vX.Y.Z dist/YouTubeConverter.exe packaging/FFmpeg-LICENSE.txt --title "vX.Y.Z"
```

## Taille / mémoire indicatives

- Exécutable : ~90 Mo (dont FFmpeg)
- RAM au lancement : process hôte léger + processus `msedgewebview2` (rendu)
