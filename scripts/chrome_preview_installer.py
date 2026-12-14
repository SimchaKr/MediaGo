"""Per-user Windows setup for the MediaGo Chrome preview."""

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import messagebox, ttk
import winreg
from zipfile import ZipFile


HOST_NAME = 'com.mediago.chrome'
REGISTRY_KEY = fr'Software\Google\Chrome\NativeMessagingHosts\{HOST_NAME}'
PREVIEW_ROOT = Path(os.environ['LOCALAPPDATA']) / 'MediaGo' / 'ChromePreview'


def install(archive, additional_ids):
    with archive.open('rb') as source:
        fingerprint = hashlib.file_digest(source, 'sha256').hexdigest()[:16]
    builds = PREVIEW_ROOT / 'connectors'
    builds.mkdir(parents=True, exist_ok=True)
    host_folder = builds / fingerprint
    extension_folder = PREVIEW_ROOT / 'chrome-extension'

    with tempfile.TemporaryDirectory(prefix='setup-', dir=PREVIEW_ROOT) as workspace:
        stage = Path(workspace)
        with ZipFile(archive) as bundle:
            bundle.extractall(stage, [
                name for name in bundle.namelist()
                if name.startswith(('chrome-extension/', 'MediaGoChromeHost/'))
            ])
        extension = stage / 'chrome-extension'
        manifest = json.loads((extension / 'manifest.json').read_text(encoding='utf-8'))
        public_key = base64.b64decode(manifest['key'], validate=True)
        digest = hashlib.sha256(public_key).hexdigest()[:32]
        extension_id = ''.join(chr(97 + int(nibble, 16)) for nibble in digest)

        host_exe = 'MediaGoChromeHost.exe'
        staged_host = stage / 'MediaGoChromeHost'
        if not (staged_host / host_exe).is_file():
            raise ValueError('The bundled Windows connector is missing.')
        if not host_folder.exists():
            staged_host.rename(host_folder)
        if not (host_folder / host_exe).is_file():
            raise ValueError('The installed Windows connector is incomplete.')
        shutil.copytree(extension, extension_folder, dirs_exist_ok=True)

        registration = {
            'name': HOST_NAME,
            'description': 'MediaGo for YouTube',
            'path': str(host_folder / host_exe),
            'type': 'stdio',
            'allowed_origins': [
                f'chrome-extension://{value}/'
                for value in dict.fromkeys([extension_id, *additional_ids])
            ],
        }
        staged_manifest = stage / f'{HOST_NAME}.json'
        staged_manifest.write_text(json.dumps(registration), encoding='utf-8')
        host_manifest = PREVIEW_ROOT / staged_manifest.name
        staged_manifest.replace(host_manifest)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REGISTRY_KEY) as key:
            winreg.SetValueEx(key, '', 0, winreg.REG_SZ, str(host_manifest))
    return extension_folder


def open_chrome_extensions():
    key = r'Software\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe'
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, key) as handle:
                chrome = Path(winreg.QueryValueEx(handle, '')[0])
            if chrome.is_file():
                subprocess.Popen([str(chrome), 'chrome://extensions/'])
                return
        except OSError:
            continue
    for variable in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA'):
        if os.environ.get(variable):
            chrome = Path(os.environ[variable]) / 'Google' / 'Chrome' / 'Application' / 'chrome.exe'
            if chrome.is_file():
                subprocess.Popen([str(chrome), 'chrome://extensions/'])
                return
    raise OSError('Open Chrome manually and enter chrome://extensions in the address bar.')


def show_setup(archive, icon, additional_ids):
    root = tk.Tk()
    root.title('MediaGo Setup')
    root.minsize(500, 280)
    if icon.is_file():
        root.iconbitmap(str(icon))
    panel = ttk.Frame(root, padding=24)
    panel.pack(fill='both', expand=True)
    step = tk.StringVar()
    heading = tk.StringVar()
    status = tk.StringVar()
    ttk.Label(panel, textvariable=step).pack(anchor='w', pady=(0, 6))
    ttk.Label(panel, textvariable=heading, font=('Segoe UI', 17, 'bold')).pack(anchor='w')
    ttk.Label(panel, textvariable=status, wraplength=452, justify='left').pack(anchor='w', pady=(12, 16))
    progress = ttk.Progressbar(panel, mode='indeterminate')
    results = queue.Queue()
    actions = ttk.Frame(panel)
    actions.pack(anchor='w')
    primary = ttk.Button(actions)
    primary.pack(side='left')
    copy_again = ttk.Button(actions, text='Copy path again')
    chrome_instructions = ('In Chrome, turn on Developer mode and click Load unpacked. Paste the path '
                           'into the folder picker’s address bar, press Enter, then click Select Folder. '
                           'If MediaGo already uses this folder, click Reload.')

    def show_step(number, title, instructions, button, command):
        step.set(f'Step {number} of 3')
        heading.set(title)
        status.set(instructions)
        primary.configure(text=button, command=command)
        primary.state(['!disabled'])
        primary.focus_set()

    def open_chrome():
        try:
            open_chrome_extensions()
            status.set('Chrome opened. ' + chrome_instructions)
        except OSError as exc:
            messagebox.showinfo('Open Chrome', str(exc), parent=root)

    def copy_folder(folder):
        try:
            root.clipboard_clear()
            root.clipboard_append(str(folder))
        except tk.TclError:
            messagebox.showinfo('Extension folder', str(folder), parent=root)
            return
        show_step(3, 'Open Chrome Extensions', 'Folder path copied. ' + chrome_instructions,
                  'Open Chrome Extensions', open_chrome)
        if not copy_again.winfo_manager():
            copy_again.configure(command=lambda: copy_folder(folder))
            copy_again.pack(side='left', padx=(8, 0))

    def poll():
        try:
            message, folder = results.get_nowait()
        except queue.Empty:
            root.after(80, poll)
            return
        progress.stop()
        progress.pack_forget()
        if folder is None:
            status.set(message)
            primary.state(['!disabled'])
            return
        show_step(2, 'Copy the extension folder', 'MediaGo is installed. Copy the folder path you’ll '
                  'select in Chrome in the next step.', 'Copy extension folder', lambda: copy_folder(folder))

    def start():
        primary.state(['disabled'])
        status.set('Installing MediaGo for Chrome…')
        progress.pack(fill='x', pady=(0, 12), before=actions)
        progress.start()

        def work():
            try:
                results.put(('', install(archive, additional_ids)))
            except Exception as exc:
                results.put((f'Setup could not finish: {exc}', None))

        threading.Thread(target=work, daemon=False).start()
        root.after(80, poll)

    show_step(1, 'Install MediaGo for Chrome', 'Install MediaGo and its Windows connector '
              'for your account.', 'Install', start)
    root.mainloop()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--quiet', action='store_true')
    parser.add_argument('--also-register', action='append', default=[])
    args = parser.parse_args()
    if not all(re.fullmatch(r'[a-p]{32}', value) for value in args.also_register):
        parser.error('Invalid Chrome extension ID.')

    resources = Path(sys._MEIPASS) if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent.parent / 'dist'
    archive, = sorted(resources.glob('MediaGo-Chrome-*-Windows-Preview.zip'))
    if args.quiet:
        install(archive, args.also_register)
    else:
        show_setup(archive, resources / 'mediago.ico', args.also_register)


if __name__ == '__main__':
    main()
