# Après l'installation

`YouTubeConverter.exe` fonctionne seul : **FFmpeg est inclus** dans
l'exécutable, il n'y a rien d'autre à installer.

Seul prérequis : le [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/),
déjà présent sur Windows 10 et 11.

Au lancement, l'exécutable se décompresse dans le dossier temporaire : quelques
secondes d'attente sont normales.

## Depuis les sources

En lançant l'app avec Python (sans l'exe), FFmpeg doit être dans le `PATH` :

```powershell
winget install ffmpeg
```

Fermez puis rouvrez le terminal pour que le `PATH` soit pris en compte.

## Dépannage

| Problème | Solution |
|----------|----------|
| « FFmpeg est introuvable » avec l'exe | Vous avez une ancienne version de l'exe : récupérez la dernière |
| « Le téléchargement a échoué : HTTP Error 403 » | Refus passager du site : relancez le téléchargement |
| La fenêtre de l'app ne s'ouvre pas du tout | Installez le WebView2 Runtime |

## Données de l'application

Réglages, historique et logs sont stockés dans `%APPDATA%\YouTubeConverter\`
(rien n'est écrit à côté de l'exécutable, aucun droit administrateur requis).
