import os
import shutil
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import yt_dlp

APP_TITLE = "YouTube MP3 Downloader"
JS_RUNTIMES = ("deno", "node", "bun")  # runtimes yt-dlp can use to solve YouTube's player challenges


def bundle_dir():
    """Folder holding bundled binaries when frozen by PyInstaller, else None."""
    return getattr(sys, "_MEIPASS", None) if getattr(sys, "frozen", False) else None


def find_ffmpeg_dir():
    """Directory containing ffmpeg/ffprobe: the PyInstaller bundle if present, else None (use PATH)."""
    base = bundle_dir()
    if base and os.path.exists(os.path.join(base, "ffmpeg.exe")):
        return base
    return None


def find_js_runtimes():
    """Return a yt_dlp 'js_runtimes' dict for every runtime found (bundled first, then PATH)."""
    base = bundle_dir()
    found = {}
    for name in JS_RUNTIMES:
        exe = name + (".exe" if os.name == "nt" else "")
        path = None
        if base and os.path.exists(os.path.join(base, exe)):
            path = os.path.join(base, exe)
        else:
            path = shutil.which(name)
        if path:
            found[name] = {"path": path}
    return found


def build_ydl_opts(output_dir, progress_hook=None, quiet=False):
    opts = {
        "format": "bestaudio/best",
        "outtmpl": os.path.join(output_dir, "%(title)s.%(ext)s"),
        "noplaylist": True,
        "windowsfilenames": True,
        "writethumbnail": True,
        "postprocessors": [
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"},
            {"key": "FFmpegThumbnailsConvertor", "format": "jpg", "when": "before_dl"},
            {"key": "FFmpegMetadata", "add_metadata": True},
            {"key": "EmbedThumbnail"},
        ],
        "quiet": quiet,
        "no_warnings": quiet,
        "noprogress": True,
        "retries": 5,
    }
    if progress_hook:
        opts["progress_hooks"] = [progress_hook]
    ffmpeg_dir = find_ffmpeg_dir()
    if ffmpeg_dir:
        opts["ffmpeg_location"] = ffmpeg_dir
    runtimes = find_js_runtimes()
    if runtimes:
        opts["js_runtimes"] = runtimes
    return opts


def clean_error(exc):
    """Strip yt-dlp's ANSI colour codes and the 'ERROR:' prefix so the message is readable."""
    msg = str(exc)
    for code in ("\x1b[0;31m", "\x1b[0m", "\x1b[0;33m"):
        msg = msg.replace(code, "")
    return msg.replace("ERROR: ", "", 1).strip() or exc.__class__.__name__


def hint_for(msg):
    low = msg.lower()
    if "sign in to confirm" in low or "not a bot" in low:
        return "YouTube is asking for a sign-in. Try again later, or from a different network."
    if "ffmpeg" in low or "ffprobe" in low:
        return "ffmpeg/ffprobe was not found. Install ffmpeg or bundle it with the .exe."
    if "unavailable" in low or "private" in low:
        return "The video is unavailable, private or region-locked."
    if any(s in low for s in ("403", "signature", "nsig", "format is not available", "javascript")):
        return ("YouTube changed something. Update yt-dlp (pip install -U yt-dlp) and rebuild the .exe. "
                "A JavaScript runtime (Deno) may also be required.")
    return ""


class YouTubeMP3Downloader:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("520x330")
        self.root.minsize(480, 320)

        self.default_output_dir = os.path.join(os.path.expanduser("~"), "Downloads")
        os.makedirs(self.default_output_dir, exist_ok=True)

        frame = ttk.Frame(root, padding=16)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="YouTube / YouTube Music URL:").pack(anchor="w")
        self.url_var = tk.StringVar()
        self.url_entry = ttk.Entry(frame, textvariable=self.url_var)
        self.url_entry.pack(fill="x", pady=(2, 10))
        self.url_entry.bind("<Return>", lambda _e: self.start_download())
        self.url_entry.focus()

        ttk.Label(frame, text="Output folder:").pack(anchor="w")
        row = ttk.Frame(frame)
        row.pack(fill="x", pady=(2, 10))
        self.dir_var = tk.StringVar(value=self.default_output_dir)
        ttk.Entry(row, textvariable=self.dir_var).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Browse...", command=self.browse_folder).pack(side="left", padx=(6, 0))

        self.download_button = ttk.Button(frame, text="Download MP3", command=self.start_download)
        self.download_button.pack(pady=6)

        self.progress = ttk.Progressbar(frame, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(6, 2))
        self.progress_label = ttk.Label(frame, text="")
        self.progress_label.pack()

        self.status_label = ttk.Label(frame, text="Ready", wraplength=470, justify="center")
        self.status_label.pack(pady=4)

        ttk.Label(frame, text=f"yt-dlp {yt_dlp.version.__version__}", foreground="gray").pack(side="bottom", anchor="e")

    # ---- UI helpers (always call from the main thread) ----
    def ui(self, func, *args):
        """Run func on the Tk main thread. Safe to call from worker threads."""
        self.root.after(0, lambda: func(*args))

    def set_status(self, text):
        self.status_label.config(text=text)

    def browse_folder(self):
        folder = filedialog.askdirectory(initialdir=self.dir_var.get() or self.default_output_dir)
        if folder:
            self.dir_var.set(folder)

    # ---- download flow ----
    def start_download(self):
        if str(self.download_button["state"]) == "disabled":
            return
        url = self.url_var.get().strip()
        output_dir = self.dir_var.get().strip() or self.default_output_dir

        if not url.lower().startswith(("http://", "https://")):
            messagebox.showerror("Error", "Please enter a valid YouTube URL (starting with https://).")
            return
        try:
            os.makedirs(output_dir, exist_ok=True)
        except OSError as e:
            messagebox.showerror("Error", f"Cannot use that output folder:\n{e}")
            return

        self.download_button.config(state="disabled")
        self.progress["value"] = 0
        self.progress_label.config(text="")
        self.set_status("Starting...")
        threading.Thread(target=self.download_video, args=(url, output_dir), daemon=True).start()

    def progress_hook(self, d):
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            done = d.get("downloaded_bytes", 0)
            pct = (done / total * 100) if total else 0
            speed = d.get("speed")
            text = f"{pct:.0f}%" + (f"  -  {speed / 1024 / 1024:.1f} MB/s" if speed else "")
            self.ui(self.update_progress, pct, text, "Downloading audio...")
        elif d["status"] == "finished":
            self.ui(self.update_progress, 100, "", "Converting to MP3...")

    def update_progress(self, pct, text, status):
        self.progress["value"] = pct
        self.progress_label.config(text=text)
        self.set_status(status)

    def download_video(self, url, output_dir):
        try:
            with yt_dlp.YoutubeDL(build_ydl_opts(output_dir, self.progress_hook)) as ydl:
                info = ydl.extract_info(url, download=True)
            title = (info or {}).get("title", "")
            self.ui(self.download_success, title, output_dir)
        except Exception as e:  # yt-dlp raises several exception types
            self.ui(self.download_error, clean_error(e))

    def download_success(self, title, output_dir):
        self.download_button.config(state="normal")
        self.progress["value"] = 100
        self.progress_label.config(text="")
        self.set_status(f"Done: {title}" if title else "Done")
        messagebox.showinfo("Success", f"Saved to:\n{output_dir}")

    def download_error(self, msg):
        self.download_button.config(state="normal")
        self.progress["value"] = 0
        self.progress_label.config(text="")
        self.set_status("Failed")
        hint = hint_for(msg)
        messagebox.showerror("Download error", msg + (f"\n\n{hint}" if hint else ""))


if __name__ == "__main__":
    root = tk.Tk()
    YouTubeMP3Downloader(root)
    root.mainloop()
