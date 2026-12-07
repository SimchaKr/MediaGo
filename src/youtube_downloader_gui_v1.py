#!/usr/bin/env python3
"""
YouTube Downloader + Audio Converter GUI
A simple Tkinter front-end for downloading video/audio via yt-dlp
and converting media files (mp4/wma/... -> mp3/wav/...) via FFmpeg.
"""

import os
import sys
import glob
import shutil
import threading
import queue
import subprocess
import time
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox


def app_base_dir():
    """Folder containing the running .exe, or this script when run as .py."""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def resource_dir():
    """PyInstaller onefile temp-extraction folder (bundled binaries live here)."""
    if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
        return sys._MEIPASS
    return app_base_dir()


def find_ffmpeg():
    """Locate ffmpeg.exe: bundled in the .exe -> next to app -> ffmpeg-* folder -> PATH."""
    base = app_base_dir()
    candidates = [
        os.path.join(resource_dir(), 'ffmpeg.exe'),
        os.path.join(base, 'ffmpeg.exe'),
    ]
    candidates += glob.glob(os.path.join(base, 'ffmpeg-*', 'bin', 'ffmpeg.exe'))
    candidates.append(shutil.which('ffmpeg'))
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


FFMPEG_PATH = None


def setup_ffmpeg():
    """Find FFmpeg (bundled or on disk) and add its folder to PATH for yt-dlp."""
    global FFMPEG_PATH
    FFMPEG_PATH = find_ffmpeg()
    if FFMPEG_PATH:
        ffmpeg_bin = os.path.dirname(FFMPEG_PATH)
        if ffmpeg_bin not in os.environ.get('PATH', ''):
            os.environ['PATH'] = ffmpeg_bin + os.pathsep + os.environ.get('PATH', '')
        return True
    return False


HAS_FFMPEG = setup_ffmpeg()

try:
    import yt_dlp
except ImportError:
    yt_dlp = None

# Input extensions the converter will accept (audio + video containers).
CONVERTIBLE_INPUTS = {
    '.mp4', '.mkv', '.webm', '.avi', '.mov', '.flv', '.m4v',
    '.wma', '.wav', '.m4a', '.aac', '.flac', '.ogg', '.opus', '.mp3',
}
# Output audio formats offered in the dropdown.
OUTPUT_FORMATS = ['mp3', 'wav', 'm4a', 'aac', 'flac', 'ogg', 'wma']


class App:
    def __init__(self, root):
        self.root = root
        self.root.title("MediaGo — Download, Convert & Merge")
        self.root.geometry("720x600")
        self.root.minsize(640, 540)

        self.msg_queue = queue.Queue()
        self.busy = False
        # Set by worker threads to tell the main thread what to reveal when done.
        self._reveal_dir = None
        self._reveal_file = None

        self._build_ui()
        self.root.after(100, self._drain_queue)
        self.root.after_idle(self._focus_url_entry)

        if yt_dlp is None:
            self.log("ERROR: yt-dlp is not installed. Run: pip install yt-dlp")
        if not HAS_FFMPEG:
            self.log("Warning: FFmpeg not found. Downloading/converting may not work.")

    # ---------------------- UI ----------------------
    def _build_ui(self):
        container = ttk.Frame(self.root, padding=10)
        container.pack(fill='both', expand=True)

        self.notebook = ttk.Notebook(container)
        self.notebook.pack(fill='both', expand=True)

        self.download_tab = ttk.Frame(self.notebook, padding=10)
        self.convert_tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(self.download_tab, text="  Download  ")
        self.notebook.add(self.convert_tab, text="  Convert  ")

        self._build_download_tab(self.download_tab)
        self._build_convert_tab(self.convert_tab)
        self.notebook.bind('<<NotebookTabChanged>>', self._on_tab_changed)

        # Shared options
        self.open_when_done_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(container, text="Open folder when done",
                        variable=self.open_when_done_var).pack(anchor='w', pady=(8, 0))

        # Shared progress + log
        self.progress = ttk.Progressbar(container, mode='determinate', maximum=100)
        self.progress.pack(fill='x', pady=(8, 4))

        ttk.Label(container, text="Log:").pack(anchor='w')
        log_frame = ttk.Frame(container)
        log_frame.pack(fill='both', expand=True)
        self.log_text = tk.Text(log_frame, height=10, wrap='word', state='disabled', takefocus=0)
        self.log_text.pack(side='left', fill='both', expand=True)
        scroll = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        scroll.pack(side='right', fill='y')
        self.log_text['yscrollcommand'] = scroll.set

    def _build_download_tab(self, frm):
        pad = {'padx': 8, 'pady': 4}

        ttk.Label(frm, text="Video URL:").grid(row=0, column=0, sticky='w', **pad)
        self.url_var = tk.StringVar()
        self.url_entry = ttk.Entry(frm, textvariable=self.url_var, width=60)
        self.url_entry.grid(row=0, column=1, columnspan=3, sticky='we', **pad)

        ttk.Label(frm, text="Save to:").grid(row=1, column=0, sticky='w', **pad)
        self.output_var = tk.StringVar(value=os.path.abspath('.'))
        ttk.Entry(frm, textvariable=self.output_var).grid(
            row=1, column=1, columnspan=2, sticky='we', **pad)
        ttk.Button(frm, text="Browse…", command=self._browse_download_out).grid(
            row=1, column=3, sticky='e', **pad)

        self.audio_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(frm, text="Audio only (MP3)", variable=self.audio_var,
                        command=self._toggle_audio).grid(
            row=2, column=0, columnspan=2, sticky='w', **pad)

        ttk.Label(frm, text="Audio quality:").grid(row=2, column=2, sticky='e', **pad)
        self.quality_var = tk.StringVar(value='192')
        self.quality_box = ttk.Combobox(
            frm, textvariable=self.quality_var, width=8, state='disabled',
            values=['128', '192', '256', '320'])
        self.quality_box.grid(row=2, column=3, sticky='w', **pad)

        self.keep_video_var = tk.BooleanVar(value=False)
        self.keep_chk = ttk.Checkbutton(
            frm, text="Keep video file after extracting audio",
            variable=self.keep_video_var, state='disabled')
        self.keep_chk.grid(row=3, column=0, columnspan=3, sticky='w', **pad)

        ttk.Label(frm, text="Cookies from browser:").grid(row=4, column=0, sticky='w', **pad)
        self.cookies_var = tk.StringVar(value='(none)')
        ttk.Combobox(frm, textvariable=self.cookies_var, width=12, state='readonly',
                     values=['(none)', 'chrome', 'edge', 'firefox', 'brave', 'opera']
                     ).grid(row=4, column=1, sticky='w', **pad)

        self.download_btn = ttk.Button(frm, text="Download", command=self._start_download)
        self.download_btn.grid(row=4, column=3, sticky='e', **pad)

        frm.columnconfigure(1, weight=1)
        frm.columnconfigure(2, weight=1)

    def _build_convert_tab(self, frm):
        pad = {'padx': 8, 'pady': 4}

        ttk.Label(frm, text="Input file/folder:").grid(row=0, column=0, sticky='w', **pad)
        self.conv_input_var = tk.StringVar()
        ttk.Entry(frm, textvariable=self.conv_input_var).grid(
            row=0, column=1, columnspan=2, sticky='we', **pad)
        btns = ttk.Frame(frm)
        btns.grid(row=0, column=3, sticky='e', **pad)
        ttk.Button(btns, text="File…", width=7, command=self._browse_conv_file).pack(side='left')
        ttk.Button(btns, text="Folder…", width=8, command=self._browse_conv_folder).pack(side='left', padx=(4, 0))

        ttk.Label(frm, text="Output format:").grid(row=1, column=0, sticky='w', **pad)
        self.conv_format_var = tk.StringVar(value='mp3')
        ttk.Combobox(frm, textvariable=self.conv_format_var, width=8, state='readonly',
                     values=OUTPUT_FORMATS).grid(row=1, column=1, sticky='w', **pad)

        ttk.Label(frm, text="Output folder:").grid(row=2, column=0, sticky='w', **pad)
        self.conv_outdir_var = tk.StringVar(value='')
        ttk.Entry(frm, textvariable=self.conv_outdir_var).grid(
            row=2, column=1, columnspan=2, sticky='we', **pad)
        ttk.Button(frm, text="Browse…", command=self._browse_conv_outdir).grid(
            row=2, column=3, sticky='e', **pad)
        ttk.Label(frm, text="(leave empty to save next to the input file)",
                  foreground='gray').grid(row=3, column=1, columnspan=2, sticky='w', padx=8)

        self.conv_overwrite_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(frm, text="Overwrite existing files",
                        variable=self.conv_overwrite_var).grid(
            row=4, column=0, columnspan=2, sticky='w', **pad)

        self.convert_btn = ttk.Button(frm, text="Convert", command=self._start_convert)
        self.convert_btn.grid(row=4, column=3, sticky='e', **pad)

        frm.columnconfigure(1, weight=1)
        frm.columnconfigure(2, weight=1)

    # ---------------------- helpers ----------------------
    def _focus_url_entry(self):
        """Put the cursor in the URL field so paste works immediately."""
        self.notebook.select(self.download_tab)
        self.url_entry.focus_force()
        self.url_entry.icursor('end')

    def _on_tab_changed(self, _event=None):
        if self.notebook.nametowidget(self.notebook.select()) == self.download_tab:
            self.root.after(10, self._focus_url_entry)

    def _toggle_audio(self):
        state = 'readonly' if self.audio_var.get() else 'disabled'
        self.quality_box.config(state=state)
        self.keep_chk.config(state='normal' if self.audio_var.get() else 'disabled')

    def _browse_download_out(self):
        folder = filedialog.askdirectory(initialdir=self.output_var.get())
        if folder:
            self.output_var.set(folder)

    def _browse_conv_file(self):
        path = filedialog.askopenfilename(
            title="Select a media file",
            filetypes=[("Media files", "*.mp4 *.mkv *.webm *.avi *.mov *.flv *.m4v "
                                       "*.wma *.wav *.m4a *.aac *.flac *.ogg *.opus *.mp3"),
                       ("All files", "*.*")])
        if path:
            self.conv_input_var.set(path)

    def _browse_conv_folder(self):
        folder = filedialog.askdirectory(title="Select a folder of media files")
        if folder:
            self.conv_input_var.set(folder)

    def _browse_conv_outdir(self):
        folder = filedialog.askdirectory(initialdir=self.conv_outdir_var.get() or '.')
        if folder:
            self.conv_outdir_var.set(folder)

    def log(self, msg):
        self.msg_queue.put(('log', msg))

    def set_progress(self, value):
        self.msg_queue.put(('progress', value))

    def _reveal_location(self):
        """Open the output folder, selecting the file in Explorer when known."""
        try:
            if self._reveal_file and os.path.exists(self._reveal_file):
                subprocess.run(['explorer', '/select,', os.path.normpath(self._reveal_file)])
            elif self._reveal_dir and os.path.isdir(self._reveal_dir):
                os.startfile(self._reveal_dir)
        except Exception as e:
            self.log(f"Could not open folder: {e}")

    def _set_busy(self, busy):
        self.busy = busy
        state = 'disabled' if busy else 'normal'
        self.download_btn.config(state=state)
        self.convert_btn.config(state=state)

    def _drain_queue(self):
        try:
            while True:
                kind, payload = self.msg_queue.get_nowait()
                if kind == 'log':
                    self.log_text.config(state='normal')
                    self.log_text.insert('end', payload + '\n')
                    self.log_text.see('end')
                    self.log_text.config(state='disabled')
                elif kind == 'progress':
                    self.progress['value'] = payload
                elif kind == 'done':
                    self._set_busy(False)
                    self.download_btn.config(text="Download")
                    self.convert_btn.config(text="Convert")
                    if self.open_when_done_var.get():
                        self._reveal_location()
        except queue.Empty:
            pass
        self.root.after(100, self._drain_queue)

    # ---------------------- download ----------------------
    def _start_download(self):
        if self.busy:
            return
        if yt_dlp is None:
            messagebox.showerror("Missing dependency",
                                 "yt-dlp is not installed.\nRun: pip install yt-dlp")
            return
        url = self.url_var.get().strip()
        if not url:
            messagebox.showwarning("No URL", "Please paste a video URL.")
            return

        self._set_busy(True)
        self.download_btn.config(text="Downloading…")
        self.progress['value'] = 0

        params = {
            'url': url,
            'audio_only': self.audio_var.get(),
            'output_path': self.output_var.get(),
            'audio_quality': self.quality_var.get(),
            'keep_video': self.keep_video_var.get(),
            'cookies': None if self.cookies_var.get() == '(none)' else self.cookies_var.get(),
        }
        threading.Thread(target=self._run_download, kwargs=params, daemon=True).start()

    def _progress_hook(self, d):
        if d['status'] == 'downloading':
            total = d.get('total_bytes') or d.get('total_bytes_estimate')
            if total:
                pct = d.get('downloaded_bytes', 0) / total * 100
                self.set_progress(pct)
            speed = d.get('_speed_str', 'N/A')
            eta = d.get('_eta_str', 'N/A')
            self.log(f"Downloading {d.get('_percent_str', '').strip()} | {speed} | ETA {eta}")
        elif d['status'] == 'finished':
            self.set_progress(100)
            self.log("Download finished, processing…")

    def _run_download(self, url, audio_only, output_path, audio_quality, keep_video, cookies):
        self._reveal_dir = None
        self._reveal_file = None
        start_time = time.time()
        try:
            if not os.path.exists(output_path):
                os.makedirs(output_path)

            base = {
                'outtmpl': os.path.join(output_path, '%(title)s.%(ext)s'),
                'progress_hooks': [self._progress_hook],
                'noplaylist': True,
                'nocheckcertificate': True,
                'quiet': True,
                'no_warnings': True,
            }
            if cookies:
                base['cookiesfrombrowser'] = (cookies,)

            self.log(f"Fetching info: {url}")
            with yt_dlp.YoutubeDL({**base, 'progress_hooks': []}) as ydl:
                info = ydl.extract_info(url, download=False)
                title = info.get('title', 'Unknown')
                formats = info.get('formats', [])
            self.log(f"Title: {title}")

            if audio_only:
                audio_avail = any(
                    f.get('vcodec') == 'none' and f.get('acodec') != 'none'
                    for f in formats)
                opts = {**base,
                        'format': 'bestaudio' if audio_avail else 'best',
                        'postprocessors': [{
                            'key': 'FFmpegExtractAudio',
                            'preferredcodec': 'mp3',
                            'preferredquality': audio_quality,
                        }]}
                if not audio_avail and keep_video:
                    opts['keepvideo'] = True
                self.log(f"Extracting audio (MP3 {audio_quality}kbps)…")
            else:
                opts = {**base,
                        'format': 'bestvideo+bestaudio/best',
                        'merge_output_format': 'mp4'}
                self.log("Downloading video (best quality)…")

            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([url])

            self.log("Done! Saved to: " + os.path.abspath(output_path))
            self._reveal_dir = os.path.abspath(output_path)
            self._reveal_file = self._newest_file_since(output_path, start_time, audio_only)
        except Exception as e:
            self.log(f"ERROR: {e}")
        finally:
            self.msg_queue.put(('done', None))

    @staticmethod
    def _newest_file_since(folder, since_ts, audio_only):
        """Return the most recently created/modified file in folder after since_ts."""
        try:
            candidates = []
            preferred = {'.mp3'} if audio_only else {'.mp4', '.mkv', '.webm'}
            for name in os.listdir(folder):
                p = os.path.join(folder, name)
                if os.path.isfile(p) and os.path.getmtime(p) >= since_ts - 1:
                    candidates.append(p)
            if not candidates:
                return None
            # Prefer the expected output type, else newest overall.
            typed = [p for p in candidates if os.path.splitext(p)[1].lower() in preferred]
            pool = typed or candidates
            return max(pool, key=os.path.getmtime)
        except Exception:
            return None

    # ---------------------- convert ----------------------
    def _start_convert(self):
        if self.busy:
            return
        if not HAS_FFMPEG:
            messagebox.showerror("Missing FFmpeg",
                                 "FFmpeg was not found. Place an ffmpeg-* folder next to "
                                 "this app or install FFmpeg on your PATH.")
            return
        raw = self.conv_input_var.get().strip().strip('"')
        if not raw:
            messagebox.showwarning("No input", "Please select an input file or folder.")
            return
        input_path = Path(raw)
        if not input_path.exists():
            messagebox.showerror("Not found", f"'{raw}' does not exist.")
            return

        self._set_busy(True)
        self.convert_btn.config(text="Converting…")
        self.progress['value'] = 0

        params = {
            'input_path': input_path,
            'out_format': self.conv_format_var.get(),
            'out_dir': self.conv_outdir_var.get().strip() or None,
            'overwrite': self.conv_overwrite_var.get(),
        }
        threading.Thread(target=self._run_convert, kwargs=params, daemon=True).start()

    def _convert_one(self, input_file: Path, out_format: str, out_dir, overwrite: bool):
        target_dir = Path(out_dir) if out_dir else input_file.parent
        target_dir.mkdir(parents=True, exist_ok=True)
        output_file = target_dir / f"{input_file.stem}.{out_format}"

        if output_file.resolve() == input_file.resolve():
            self.log(f"  Skipping (same file): {input_file.name}")
            return None
        if output_file.exists() and not overwrite:
            self.log(f"  Skipping (already exists): {output_file.name}")
            return None

        ffmpeg_exe = FFMPEG_PATH or 'ffmpeg'
        cmd = [ffmpeg_exe, '-i', str(input_file), '-vn', '-y', str(output_file)]
        self.log(f"  Converting: {input_file.name} -> {output_file.name}")
        result = subprocess.run(cmd, capture_output=True, text=True,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if result.returncode != 0:
            last = result.stderr.strip().splitlines()[-1] if result.stderr.strip() else 'unknown error'
            self.log(f"  ERROR: {last}")
            return None
        self.log(f"  Done: {output_file.name}")
        return output_file

    def _run_convert(self, input_path: Path, out_format, out_dir, overwrite):
        self._reveal_dir = None
        self._reveal_file = None
        try:
            if input_path.is_file():
                files = [input_path]
            else:
                files = sorted(f for f in input_path.iterdir()
                               if f.is_file() and f.suffix.lower() in CONVERTIBLE_INPUTS)
            if not files:
                self.log("No convertible media files found.")
                return

            total = len(files)
            self.log(f"Converting {total} file(s) to {out_format.upper()}…")
            produced = []
            for i, f in enumerate(files, 1):
                result = self._convert_one(f, out_format, out_dir, overwrite)
                if result is not None:
                    produced.append(result)
                self.set_progress(i / total * 100)
            self.log("All conversions finished.")

            if out_dir:
                self._reveal_dir = str(Path(out_dir))
            elif produced:
                self._reveal_dir = str(produced[0].parent)
            else:
                self._reveal_dir = str(input_path if input_path.is_dir() else input_path.parent)
            if len(produced) == 1:
                self._reveal_file = str(produced[0])
        except Exception as e:
            self.log(f"ERROR: {e}")
        finally:
            self.msg_queue.put(('done', None))


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == '__main__':
    main()
