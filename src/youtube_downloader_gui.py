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
import re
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
    """Locate bundled FFmpeg, the repository vendor copy, or PATH."""
    base = app_base_dir()
    candidates = [
        os.path.join(resource_dir(), 'ffmpeg.exe'),
        os.path.join(base, 'ffmpeg.exe'),
    ]
    candidates += glob.glob(os.path.join(base, 'ffmpeg-*', 'bin', 'ffmpeg.exe'))
    candidates += glob.glob(os.path.join(
        base, '..', 'vendor', 'ffmpeg-*', 'bin', 'ffmpeg.exe'))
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


def js_runtime_options():
    """Use Node.js for YouTube's current JavaScript challenge when available."""
    node = shutil.which('node')
    return ({'js_runtimes': {'node': {}}, 'remote_components': ['ejs:github']}
            if node else {})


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
VIDEO_QUALITIES = {
    'Best available': None,
    '2160p (4K)': 2160,
    '1440p': 1440,
    '1080p': 1080,
    '720p': 720,
    '480p': 480,
    '360p': 360,
    '240p': 240,
    '144p': 144,
}


class DownloadStopped(Exception):
    """Raised by the progress hook when the user presses Stop."""


class App:
    def __init__(self, root):
        self.root = root
        self.root.title("MediaGo — Download, Convert & Merge")
        self.root.geometry("820x700")
        self.root.minsize(760, 620)

        self.msg_queue = queue.Queue()
        self.busy = False
        self.pause_requested = threading.Event()
        self.stop_requested = threading.Event()
        # Set by worker threads to tell the main thread what to reveal when done.
        self._reveal_dir = None
        self._reveal_file = None

        self._build_ui()
        self.root.after(100, self._drain_queue)
        self.root.after_idle(self._focus_url_entry)
        self.root.after(400, self._focus_url_entry)

        if yt_dlp is None:
            self.log("ERROR: yt-dlp is not installed. Run: pip install yt-dlp")
        if not HAS_FFMPEG:
            self.log("Warning: FFmpeg not found. Downloading/converting may not work.")
        else:
            self.log(f"FFmpeg found: {FFMPEG_PATH}")

    # ---------------------- UI ----------------------
    def _build_ui(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use('vista')
        except tk.TclError:
            pass
        style.configure('AppTitle.TLabel', font=('Segoe UI', 16, 'bold'),
                        foreground='#08245d')
        style.configure('AppSubtitle.TLabel', foreground='#08a6b5',
                        font=('Segoe UI', 10, 'bold'))
        style.configure('Section.TLabelframe', padding=8)
        style.configure('Section.TLabelframe.Label', font=('Segoe UI', 10, 'bold'),
                        foreground='#08245d')
        style.configure('TNotebook.Tab', padding=(14, 7), font=('Segoe UI', 10, 'bold'),
                        foreground='#08245d')
        style.configure('MediaGo.Horizontal.TProgressbar', troughcolor='#dbeafe',
                        background='#08c4c8', bordercolor='#b8d8e8',
                        lightcolor='#08c4c8', darkcolor='#08c4c8')

        container = ttk.Frame(self.root, padding=10)
        container.pack(fill='both', expand=True)

        ttk.Label(container, text="MediaGo",
                  style='AppTitle.TLabel').pack(anchor='w')
        ttk.Label(container, text="Download • Convert • Merge",
                  style='AppSubtitle.TLabel').pack(anchor='w', pady=(0, 8))

        self.notebook = ttk.Notebook(container)
        self.notebook.pack(fill='both', expand=True)

        self.download_tab = ttk.Frame(self.notebook, padding=10)
        self.convert_tab = ttk.Frame(self.notebook, padding=10)
        self.merge_tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(self.download_tab, text="  Download  ")
        self.notebook.add(self.convert_tab, text="  Convert  ")
        self.notebook.add(self.merge_tab, text="  Merge  ")

        self._build_download_tab(self.download_tab)
        self._build_convert_tab(self.convert_tab)
        self._build_merge_tab(self.merge_tab)
        self.notebook.bind('<<NotebookTabChanged>>', self._on_tab_changed)

        # Shared options
        self.open_when_done_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(container, text="Open folder when done",
                        variable=self.open_when_done_var).pack(anchor='w', pady=(8, 0))

        # Shared progress + log
        self.progress = ttk.Progressbar(
            container, mode='determinate', maximum=100,
            style='MediaGo.Horizontal.TProgressbar')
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
        self._add_context_menu(self.url_entry)

        ttk.Label(frm, text="Save to:").grid(row=1, column=0, sticky='w', **pad)
        self.output_var = tk.StringVar(
            value=os.path.join(os.path.expanduser('~'), 'Downloads'))
        self.output_entry = ttk.Entry(frm, textvariable=self.output_var)
        self.output_entry.grid(row=1, column=1, columnspan=2, sticky='we', **pad)
        self._add_context_menu(self.output_entry)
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

        ttk.Label(frm, text="Video quality:").grid(row=3, column=0, sticky='w', **pad)
        self.video_quality_var = tk.StringVar(value='Best available')
        self.video_quality_box = ttk.Combobox(
            frm, textvariable=self.video_quality_var, width=16, state='readonly',
            values=list(VIDEO_QUALITIES))
        self.video_quality_box.grid(row=3, column=1, sticky='w', **pad)

        self.keep_video_var = tk.BooleanVar(value=False)
        self.keep_chk = ttk.Checkbutton(
            frm, text="Keep video file after extracting audio",
            variable=self.keep_video_var, state='disabled')
        self.keep_chk.grid(row=3, column=2, columnspan=2, sticky='w', **pad)

        self.playlist_var = tk.BooleanVar(value=False)
        self.playlist_section = ttk.LabelFrame(
            frm, text="Playlist settings", padding=6, style='Section.TLabelframe')
        self.playlist_section.grid(row=4, column=0, columnspan=4, sticky='ew', padx=8, pady=6)
        ttk.Checkbutton(self.playlist_section, text="This URL is a playlist",
                        variable=self.playlist_var,
                        command=self._toggle_playlist_options).grid(
            row=0, column=0, sticky='w', padx=4, pady=2)

        self.playlist_options = ttk.Frame(self.playlist_section)
        self.playlist_options.grid(row=1, column=0, sticky='w', padx=18, pady=2)
        self.merge_playlist_var = tk.BooleanVar(value=False)
        self.delete_playlist_files_var = tk.BooleanVar(value=False)
        self.playlist_folder_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(self.playlist_options, text="Merge files into one MP3/MP4",
                        variable=self.merge_playlist_var).grid(row=0, column=0, sticky='w')
        ttk.Checkbutton(self.playlist_options, text="Delete individual files after merging",
                        variable=self.delete_playlist_files_var).grid(row=1, column=0, sticky='w')
        ttk.Checkbutton(self.playlist_options, text="Create a folder named after the playlist",
                        variable=self.playlist_folder_var).grid(row=2, column=0, sticky='w')
        self.playlist_options.grid_remove()

        ttk.Label(frm, text="Cookies from browser:").grid(row=5, column=0, sticky='w', **pad)
        self.cookies_var = tk.StringVar(value='(none)')
        ttk.Combobox(frm, textvariable=self.cookies_var, width=12, state='readonly',
                     values=['(none)', 'chrome', 'edge', 'firefox', 'brave', 'opera']
                     ).grid(row=5, column=1, sticky='w', **pad)

        self.download_btn = ttk.Button(frm, text="Download", command=self._start_download)
        self.download_btn.grid(row=5, column=3, sticky='e', **pad)

        self.pause_btn = ttk.Button(frm, text="⏸ Pause", command=self._toggle_pause,
                                    state='disabled')
        self.pause_btn.grid(row=6, column=1, sticky='w', **pad)
        self.stop_btn = ttk.Button(frm, text="⏹ Stop", command=self._stop_download,
                                   state='disabled')
        self.stop_btn.grid(row=6, column=2, sticky='w', **pad)

        frm.columnconfigure(1, weight=1)
        frm.columnconfigure(2, weight=1)

    def _build_convert_tab(self, frm):
        pad = {'padx': 8, 'pady': 4}

        ttk.Label(frm, text="Input file/folder:").grid(row=0, column=0, sticky='w', **pad)
        self.conv_input_var = tk.StringVar()
        self.conv_input_entry = ttk.Entry(frm, textvariable=self.conv_input_var)
        self.conv_input_entry.grid(row=0, column=1, columnspan=2, sticky='we', **pad)
        self._add_context_menu(self.conv_input_entry)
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
        self.conv_outdir_entry = ttk.Entry(frm, textvariable=self.conv_outdir_var)
        self.conv_outdir_entry.grid(row=2, column=1, columnspan=2, sticky='we', **pad)
        self._add_context_menu(self.conv_outdir_entry)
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

    def _build_merge_tab(self, frm):
        pad = {'padx': 8, 'pady': 4}
        self.merge_files = []

        ttk.Label(frm, text="Files to merge:").grid(row=0, column=0, sticky='nw', **pad)
        list_frame = ttk.Frame(frm)
        list_frame.grid(row=0, column=1, columnspan=3, sticky='nsew', **pad)
        self.merge_list = tk.Listbox(list_frame, height=9, selectmode=tk.EXTENDED,
                                     exportselection=False)
        self.merge_list.pack(side='left', fill='both', expand=True)
        merge_scroll = ttk.Scrollbar(list_frame, command=self.merge_list.yview)
        merge_scroll.pack(side='right', fill='y')
        self.merge_list.config(yscrollcommand=merge_scroll.set)

        file_buttons = ttk.Frame(frm)
        file_buttons.grid(row=1, column=1, columnspan=3, sticky='w', **pad)
        ttk.Button(file_buttons, text="Add files…", command=self._add_merge_files_dialog).pack(side='left')
        ttk.Button(file_buttons, text="Add folder…", command=self._add_merge_folder_dialog).pack(side='left', padx=4)
        ttk.Button(file_buttons, text="Remove selected", command=self._remove_merge_selected).pack(side='left')
        ttk.Button(file_buttons, text="Clear", command=self._clear_merge_files).pack(side='left', padx=4)

        ttk.Label(frm, text="Output folder:").grid(row=2, column=0, sticky='w', **pad)
        self.merge_outdir_var = tk.StringVar(value=os.path.join(os.path.expanduser('~'), 'Downloads'))
        ttk.Entry(frm, textvariable=self.merge_outdir_var).grid(row=2, column=1, columnspan=2, sticky='we', **pad)
        ttk.Button(frm, text="Browse…", command=self._browse_merge_outdir).grid(
            row=2, column=3, sticky='e', **pad)

        ttk.Label(frm, text="Merged file name:").grid(row=3, column=0, sticky='w', **pad)
        self.merge_name_var = tk.StringVar(value='merged')
        ttk.Entry(frm, textvariable=self.merge_name_var).grid(row=3, column=1, sticky='we', **pad)
        ttk.Label(frm, text="Format:").grid(row=3, column=2, sticky='e', **pad)
        self.merge_format_var = tk.StringVar(value='Auto')
        ttk.Combobox(frm, textvariable=self.merge_format_var, width=10,
                     state='readonly', values=['Auto', 'MP3', 'MP4']).grid(
            row=3, column=3, sticky='w', **pad)

        self.merge_btn = ttk.Button(frm, text="Merge files", command=self._start_merge)
        self.merge_btn.grid(row=4, column=3, sticky='e', **pad)

        frm.columnconfigure(1, weight=1)
        frm.columnconfigure(2, weight=1)
        frm.rowconfigure(0, weight=1)

    # ---------------------- helpers ----------------------
    def _add_context_menu(self, widget):
        """Give an Entry a right-click Cut/Copy/Paste/Select-All menu.

        Plain ttk.Entry widgets don't ship with this on Windows, which is
        why right-clicking to paste can look like the field is "hung" -
        Ctrl+V works, but the right-click menu users expect isn't there.
        """
        menu = tk.Menu(widget, tearoff=0)
        menu.add_command(label="Cut", command=lambda: widget.event_generate('<<Cut>>'))
        menu.add_command(label="Copy", command=lambda: widget.event_generate('<<Copy>>'))
        menu.add_command(label="Paste", command=lambda: widget.event_generate('<<Paste>>'))
        menu.add_separator()
        menu.add_command(label="Select All",
                          command=lambda: widget.select_range(0, 'end'))

        def show_menu(event):
            widget.focus_set()
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()

        widget.bind('<Button-3>', show_menu)

    def _focus_url_entry(self):
        """Put the cursor in the URL field so paste works immediately."""
        self.notebook.select(self.download_tab)
        self._force_foreground()
        self.url_entry.focus_force()
        self.url_entry.icursor('end')

    def _force_foreground(self):
        """Make sure this window actually has real OS keyboard focus.

        Tkinter's focus_force() only sets focus within Tk; it doesn't
        override Windows' foreground-window lock. Without this, a
        packaged .exe can appear on screen and look fully normal while
        silently receiving no keyboard input at all.
        """
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.attributes('-topmost', True)
            self.root.after(50, lambda: self.root.attributes('-topmost', False))
        except Exception:
            pass
        if sys.platform == 'win32':
            try:
                import ctypes
                hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
                if not hwnd:
                    hwnd = self.root.winfo_id()
                ctypes.windll.user32.SetForegroundWindow(hwnd)
            except Exception:
                pass

    def _on_tab_changed(self, _event=None):
        if self.notebook.nametowidget(self.notebook.select()) == self.download_tab:
            self.root.after(10, self._focus_url_entry)

    def _toggle_audio(self):
        state = 'readonly' if self.audio_var.get() else 'disabled'
        self.quality_box.config(state=state)
        self.keep_chk.config(state='normal' if self.audio_var.get() else 'disabled')
        self.video_quality_box.config(state='disabled' if self.audio_var.get() else 'readonly')

    def _toggle_playlist_options(self):
        if self.playlist_var.get():
            self.playlist_options.grid()
        else:
            self.playlist_options.grid_remove()

    def _toggle_pause(self):
        if not self.busy:
            return
        if self.pause_requested.is_set():
            self.pause_requested.clear()
            self.pause_btn.config(text="⏸ Pause")
            self.log("Resuming…")
        else:
            self.pause_requested.set()
            self.pause_btn.config(text="▶ Resume")
            self.log("Paused. Press Resume to continue.")

    def _stop_download(self):
        if self.busy:
            self.stop_requested.set()
            self.pause_requested.clear()
            self.log("Stopping after the current operation…")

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

    def _add_merge_paths(self, paths):
        """Add supported media paths while preserving the user's order."""
        existing = {str(Path(path).resolve()).lower() for path in self.merge_files}
        for path in paths:
            candidate = Path(path)
            if not candidate.is_file() or candidate.suffix.lower() not in CONVERTIBLE_INPUTS:
                continue
            key = str(candidate.resolve()).lower()
            if key not in existing:
                self.merge_files.append(str(candidate.resolve()))
                existing.add(key)
        self.merge_list.delete(0, tk.END)
        for path in self.merge_files:
            self.merge_list.insert(tk.END, path)

    def _add_merge_files_dialog(self):
        paths = filedialog.askopenfilenames(
            title="Select media files to merge",
            filetypes=[("Media files", "*.mp4 *.mkv *.webm *.avi *.mov *.flv *.m4v "
                                      "*.wma *.wav *.m4a *.aac *.flac *.ogg *.opus *.mp3"),
                       ("All files", "*.*")])
        if paths:
            self._add_merge_paths(paths)

    def _add_merge_folder_dialog(self):
        folder = filedialog.askdirectory(title="Select a folder of media files")
        if not folder:
            return
        folder_path = Path(folder)
        if self.merge_name_var.get().strip() in ('', 'merged'):
            self.merge_name_var.set(f'{folder_path.name}_merged')
        self._add_merge_paths(sorted(
            (str(path) for path in folder_path.iterdir()
             if path.is_file() and path.suffix.lower() in CONVERTIBLE_INPUTS),
            key=lambda path: Path(path).name.lower()))

    def _remove_merge_selected(self):
        for index in reversed(self.merge_list.curselection()):
            del self.merge_files[index]
        self.merge_list.delete(0, tk.END)
        for path in self.merge_files:
            self.merge_list.insert(tk.END, path)

    def _clear_merge_files(self):
        self.merge_files.clear()
        self.merge_list.delete(0, tk.END)

    def _browse_merge_outdir(self):
        folder = filedialog.askdirectory(initialdir=self.merge_outdir_var.get() or '.')
        if folder:
            self.merge_outdir_var.set(folder)

    def _start_merge(self):
        if self.busy:
            return
        if not HAS_FFMPEG:
            messagebox.showerror("Missing FFmpeg", "FFmpeg was not found. Place an ffmpeg-* folder next to this app or install FFmpeg on your PATH.")
            return
        files = [Path(path) for path in self.merge_files if Path(path).is_file()]
        if len(files) < 2:
            messagebox.showwarning("Not enough files", "Select at least two media files to merge.")
            return

        requested_format = self.merge_format_var.get().upper()
        has_video = any(path.suffix.lower() in {
            '.mp4', '.mkv', '.webm', '.avi', '.mov', '.flv', '.m4v'
        } for path in files)
        output_format = ('MP4' if has_video else 'MP3') if requested_format == 'AUTO' else requested_format
        output_dir = Path(self.merge_outdir_var.get().strip() or os.path.expanduser('~/Downloads'))
        output_dir.mkdir(parents=True, exist_ok=True)
        name = self.merge_name_var.get().strip() or 'merged'
        if Path(name).suffix.lower() != f'.{output_format.lower()}':
            name = f'{name}.{output_format.lower()}'
        output_file = output_dir / Path(name).name

        self._set_busy(True)
        self.merge_btn.config(text="Merging…")
        self.progress['value'] = 0
        threading.Thread(target=self._run_merge,
                         args=(files, output_file, output_format), daemon=True).start()

    def _run_merge(self, files, output_file: Path, output_format):
        self._reveal_dir = str(output_file.parent)
        self._reveal_file = None
        concat_file = output_file.parent / f'.{output_file.stem}_concat.txt'
        try:
            concat_file.write_text(
                ''.join(
                    f"file '{path.resolve().as_posix().replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'\n"
                    for path in files if path.resolve() != output_file.resolve()),
                encoding='utf-8')
            ffmpeg_exe = FFMPEG_PATH or 'ffmpeg'
            self.log(f"Merging {len(files)} file(s) into {output_file.name}…")
            self.set_progress(25)
            if output_format == 'MP4':
                # Reset every segment independently before concatenating. The
                # concat demuxer can carry a source file's broken time base
                # into the next file, causing a normal 25-fps video to play at
                # a fraction of its intended speed.
                self.log("Normalizing each MP4 segment and preserving its timing…")
                target_width, target_height = self._video_dimensions(
                    files[0], ffmpeg_exe) or (1280, 720)
                filter_parts = []
                concat_inputs = []
                for index, path in enumerate(files):
                    filter_parts.extend([
                        f'[{index}:v:0]setpts=PTS-STARTPTS,'
                        f'scale={target_width}:{target_height}:force_original_aspect_ratio=decrease,'
                        f'pad={target_width}:{target_height}:(ow-iw)/2:(oh-ih)/2,'
                        f'fps=30,setsar=1[v{index}]',
                        f'[{index}:a:0]asetpts=PTS-STARTPTS,'
                        f'aformat=sample_rates=48000:channel_layouts=stereo[a{index}]',
                    ])
                    concat_inputs.extend([f'[v{index}]', f'[a{index}]'])
                filter_parts.append(
                    ''.join(concat_inputs) +
                    f'concat=n={len(files)}:v=1:a=1[outv][outa]')
                command = [ffmpeg_exe, '-y']
                for path in files:
                    command.extend(['-i', str(path)])
                command.extend([
                    '-filter_complex', ';'.join(filter_parts),
                    '-map', '[outv]', '-map', '[outa]',
                    '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20',
                    '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k',
                    '-fps_mode', 'vfr', '-movflags', '+faststart',
                    str(output_file),
                ])
            else:
                command = [ffmpeg_exe, '-y', '-f', 'concat', '-safe', '0',
                           '-i', str(concat_file), '-c', 'copy', str(output_file)]
            result = subprocess.run(command, capture_output=True, text=True,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if result.returncode != 0 and output_format != 'MP4':
                self.log("Audio streams differ; retrying with MP3 re-encoding…")
                if output_format == 'MP3':
                    command = [ffmpeg_exe, '-y', '-f', 'concat', '-safe', '0',
                               '-i', str(concat_file), '-c:a', 'libmp3lame',
                               '-b:a', '192k', str(output_file)]
                result = subprocess.run(command, capture_output=True, text=True,
                                        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if result.returncode != 0:
                detail = result.stderr.strip().splitlines()
                raise RuntimeError(detail[-1] if detail else 'FFmpeg failed')
            self.set_progress(100)
            self._reveal_file = str(output_file)
            self.log(f"Merge complete: {output_file}")
        except Exception as error:
            self.log(f"ERROR: Merge failed: {error}")
        finally:
            try:
                concat_file.unlink()
            except OSError:
                pass
            self.msg_queue.put(('done', None))

    @staticmethod
    def _video_dimensions(path: Path, ffmpeg_exe):
        """Read the encoded canvas size without requiring a separate ffprobe binary."""
        try:
            result = subprocess.run(
                [ffmpeg_exe, '-hide_banner', '-i', str(path)],
                capture_output=True, text=True,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            video_part = result.stderr.split('Video:', 1)[1]
            match = re.search(r'(\d{2,5})x(\d{2,5})', video_part)
            if match:
                width, height = (int(value) for value in match.groups())
                return width - width % 2, height - height % 2
        except (IndexError, OSError, ValueError):
            pass
        return None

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

    def _set_busy(self, busy, download=False):
        self.busy = busy
        state = 'disabled' if busy else 'normal'
        self.download_btn.config(state=state)
        self.convert_btn.config(state=state)
        self.merge_btn.config(state=state)
        self.pause_btn.config(state='normal' if busy and download else 'disabled')
        self.stop_btn.config(state='normal' if busy and download else 'disabled')
        if not busy:
            self.pause_btn.config(text="⏸ Pause")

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
                    self.merge_btn.config(text="Merge files")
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

        self._set_busy(True, download=True)
        self.pause_requested.clear()
        self.stop_requested.clear()
        self.download_btn.config(text="Downloading…")
        self.progress['value'] = 0

        params = {
            'url': url,
            'audio_only': self.audio_var.get(),
            'output_path': self.output_var.get(),
            'audio_quality': self.quality_var.get(),
            'video_quality': VIDEO_QUALITIES[self.video_quality_var.get()],
            'keep_video': self.keep_video_var.get(),
            'playlist': self.playlist_var.get(),
            'merge_playlist': self.merge_playlist_var.get(),
            'delete_playlist_files': self.delete_playlist_files_var.get(),
            'playlist_folder': self.playlist_folder_var.get(),
            'cookies': None if self.cookies_var.get() == '(none)' else self.cookies_var.get(),
        }
        threading.Thread(target=self._run_download, kwargs=params, daemon=True).start()

    def _progress_hook(self, d):
        if self.stop_requested.is_set():
            raise DownloadStopped()
        while self.pause_requested.is_set() and not self.stop_requested.is_set():
            time.sleep(0.25)
        if self.stop_requested.is_set():
            raise DownloadStopped()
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

    def _run_download(self, url, audio_only, output_path, audio_quality,
                      video_quality, keep_video, playlist, merge_playlist,
                      delete_playlist_files, playlist_folder, cookies):
        self._reveal_dir = None
        self._reveal_file = None
        start_time = time.time()
        try:
            if not os.path.exists(output_path):
                os.makedirs(output_path)

            base = {
                'outtmpl': os.path.join(output_path, '%(title)s.%(ext)s'),
                'progress_hooks': [self._progress_hook],
                'noplaylist': not playlist,
                'ignoreerrors': playlist,
                'quiet': True,
                'no_warnings': True,
            }
            base.update(js_runtime_options())
            if FFMPEG_PATH:
                base['ffmpeg_location'] = FFMPEG_PATH
            if cookies:
                base['cookiesfrombrowser'] = (cookies,)

            if playlist:
                base['outtmpl'] = os.path.join(
                    output_path, '%(playlist_index)03d - %(title)s.%(ext)s')

            self.log(f"Fetching info: {url}")
            with yt_dlp.YoutubeDL({**base, 'progress_hooks': [],
                                   'extract_flat': True}) as ydl:
                info = ydl.extract_info(url, download=False)
                title = info.get('title', 'Unknown')
                formats = info.get('formats', [])
            self.log(f"Playlist: {title}" if playlist else f"Title: {title}")

            if playlist and playlist_folder:
                safe_title = ''.join(
                    ch if ch not in '<>:"/\\|?*' else '_'
                    for ch in title).strip() or 'playlist'
                output_path = os.path.join(output_path, safe_title)
                os.makedirs(output_path, exist_ok=True)
                base['outtmpl'] = os.path.join(
                    output_path, '%(playlist_index)03d - %(title)s.%(ext)s')

            if audio_only:
                audio_avail = playlist or any(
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
                if video_quality:
                    format_selector = (
                        f'bv*[height<={video_quality}]+ba/b[height<={video_quality}]'
                        f'/bv*+ba/b')
                else:
                    format_selector = 'bv*+ba/b'
                opts = {**base,
                        'format': format_selector,
                        'merge_output_format': 'mp4'}
                quality_label = next(
                    (label for label, value in VIDEO_QUALITIES.items()
                     if value == video_quality), 'Best available')
                self.log(f"Downloading video ({quality_label})…")

            try:
                with yt_dlp.YoutubeDL(opts) as ydl:
                    ydl.download([url])
            except yt_dlp.utils.DownloadError as first_error:
                error_text = str(first_error)
                if '403' not in error_text and 'Forbidden' not in error_text:
                    raise
                self.log("YouTube refused the selected stream (HTTP 403); retrying with a compatible fallback…")
                fallback = {**opts, 'format': 'best[ext=mp4]/best'}
                with yt_dlp.YoutubeDL(fallback) as ydl:
                    ydl.download([url])

            if playlist and merge_playlist:
                extension = 'mp3' if audio_only else 'mp4'
                combined = self._combine_playlist_files(
                    output_path, extension, title, start_time,
                    delete_playlist_files)
                if combined:
                    self._reveal_file = str(combined)

            self.log("Done! Saved to: " + os.path.abspath(output_path))
            self._reveal_dir = os.path.abspath(output_path)
            if not self._reveal_file:
                self._reveal_file = self._newest_file_since(output_path, start_time, audio_only)
        except DownloadStopped:
            self.log("Download stopped by user.")
        except Exception as e:
            error_text = str(e)
            if '403' in error_text or 'Forbidden' in error_text:
                self.log("ERROR: YouTube denied the media stream (HTTP 403). "
                         "Select Chrome, Edge, or Firefox under 'Cookies from browser' and retry.")
            else:
                self.log(f"ERROR: {error_text}")
        finally:
            self.msg_queue.put(('done', None))

    def _combine_playlist_files(self, output_path, extension, title, since_ts,
                                delete_files=False):
        """Merge downloaded playlist files when FFmpeg can combine them."""
        tracks = sorted(
            [p for p in Path(output_path).glob(f'*.{extension}')
             if p.stat().st_mtime >= since_ts - 2],
            key=lambda p: p.name.lower())
        if len(tracks) < 2:
            self.log(f"Merge skipped: fewer than two {extension.upper()} files were downloaded.")
            return None

        safe_title = ''.join(
            ch if ch not in '<>:"/\\|?*' else '_' for ch in title
        ).strip() or 'playlist'
        final_file = Path(output_path) / f'{safe_title}.{extension}'
        concat_file = Path(output_path) / '.playlist_concat.txt'
        try:
            concat_file.write_text(
                ''.join(
                    f"file '{p.resolve().as_posix().replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'\n"
                    for p in tracks if p.resolve() != final_file.resolve()), encoding='utf-8')
            ffmpeg_exe = FFMPEG_PATH or 'ffmpeg'
            command = [ffmpeg_exe, '-y', '-f', 'concat', '-safe', '0',
                       '-i', str(concat_file), '-c', 'copy', str(final_file)]
            result = subprocess.run(command, capture_output=True, text=True)
            if result.returncode != 0 and extension == 'mp4':
                self.log("MP4 streams differ; retrying merge with re-encoding…")
                command = [ffmpeg_exe, '-y', '-f', 'concat', '-safe', '0',
                           '-i', str(concat_file), '-c:v', 'libx264',
                           '-c:a', 'aac', str(final_file)]
                result = subprocess.run(command, capture_output=True, text=True)
            if result.returncode != 0:
                detail = result.stderr.strip().splitlines()
                self.log(f"Merge skipped: {detail[-1] if detail else 'FFmpeg failed'}")
                return None
            if delete_files:
                for track in tracks:
                    if track.resolve() != final_file.resolve():
                        try:
                            track.unlink()
                        except OSError as error:
                            self.log(f"Could not delete {track.name}: {error}")
            self.log(f"Merged playlist: {final_file.name}")
            return final_file
        finally:
            try:
                concat_file.unlink()
            except OSError:
                pass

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


def _win_allow_foreground():
    """Windows only: pre-clear the foreground-lock so this process is
    allowed to take real keyboard focus once its window appears.

    PyInstaller --onefile builds unpack and relaunch themselves; the
    relaunched window is sometimes drawn but denied real OS focus by
    Windows' foreground-lock security feature, making every field look
    "hung" even though nothing in the Tkinter code is actually broken.
    """
    if sys.platform == 'win32':
        try:
            import ctypes
            ASFW_ANY = -1
            ctypes.windll.user32.AllowSetForegroundWindow(ASFW_ANY)
        except Exception:
            pass


def _set_windows_app_id():
    """Give Windows a stable identity so the taskbar uses MediaGo branding."""
    if sys.platform == 'win32':
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                'Simcha.MediaGo')
        except Exception:
            pass


def _find_app_icon():
    """Find the bundled icon in a frozen build or the source tree."""
    base = app_base_dir()
    candidates = [
        os.path.join(resource_dir(), 'mediago.ico'),
        os.path.join(base, 'mediago.ico'),
        os.path.join(base, '_internal', 'mediago.ico'),
        os.path.join(base, '..', 'assets', 'mediago.ico'),
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    return None


def main():
    _win_allow_foreground()
    _set_windows_app_id()
    root = tk.Tk()
    icon = _find_app_icon()
    if icon:
        try:
            root.iconbitmap(default=icon)
            root.iconbitmap(icon)
        except tk.TclError:
            pass
    app = App(root)
    if len(sys.argv) == 3 and sys.argv[1] == '--chrome-download':
        from chrome_host import youtube_url

        url = youtube_url(sys.argv[2])
        if url:
            app.url_var.set(url)
            if url.startswith('https://www.youtube.com/playlist?'):
                app.playlist_var.set(True)
                app._toggle_playlist_options()
            root.after_idle(app._start_download)
    root.mainloop()


if __name__ == '__main__':
    main()
