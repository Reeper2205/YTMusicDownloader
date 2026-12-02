# YTMusicDownloader

A small Tkinter app that downloads a single YouTube / YouTube Music track as an MP3 (192 kbps) using yt-dlp and ffmpeg. It embeds the title, artist and cover art when YouTube provides them.

## If downloads suddenly fail

Update yt-dlp and rebuild. YouTube changes often, and a PyInstaller .exe contains the yt-dlp version from the day it was built, so it goes stale.

```
pip install -U "yt-dlp[default]"
```

The `[default]` extra installs `yt-dlp-ejs`, which YouTube extraction needs. It also needs a JavaScript runtime (Deno recommended; Node or Bun also work). The app uses any it finds on PATH or bundled next to ffmpeg in the .exe.

## Run from source

1. Install Python 3.10+ (on Windows, include tcl/tk, which is the default).
2. `pip install -r requirements.txt`
3. Put `ffmpeg` and `ffprobe` on PATH (or next to the script).
4. `python ytDownloadMP3.py`

## Build the Windows .exe

Place `ffmpeg.exe`, `ffprobe.exe` and `deno.exe` in the project folder. Get ffmpeg from https://www.gyan.dev/ffmpeg/builds/ ("release essentials") and Deno from https://github.com/denoland/deno/releases.

```
pip install -U -r requirements.txt
pyinstaller --onefile --windowed --name YTMusicDownloader ^
  --add-binary "ffmpeg.exe;." --add-binary "ffprobe.exe;." --add-binary "deno.exe;." ^
  ytDownloadMP3.py
```

The .exe is written to `dist/`. Rebuild it whenever YouTube downloads start failing. The yt-dlp version is shown in the bottom-right of the window.
