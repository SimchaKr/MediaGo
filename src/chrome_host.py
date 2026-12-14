"""Chrome Native Messaging host for the packaged Windows application."""

from contextlib import redirect_stdout
import ctypes
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import filedialog
from uuid import UUID

import yt_dlp


def youtube_url(value):
    if not isinstance(value, str):
        return None
    if re.fullmatch(
        r'https://(?:www|music)\.youtube\.com/(?:watch\?v=[\w-]{11}|'
        r'playlist\?list=[\w-]{2,150})', value, re.ASCII
    ):
        return value
    return None


def read_bytes(stream, size):
    data = bytearray()
    while len(data) < size:
        part = stream.read(size - len(data))
        if not part:
            break
        data.extend(part)
    return data


def read_request(stream):
    header = read_bytes(stream, 4)
    if len(header) != 4:
        raise ValueError('Missing request header')
    size, = struct.unpack('=I', header)
    if not 0 < size <= 4096:
        raise ValueError('Invalid request size')
    payload = read_bytes(stream, size)
    if len(payload) != size:
        raise ValueError('Incomplete request')
    return json.loads(payload.decode('utf-8'))


class DownloadCancelled(Exception):
    """Stop at a point where staged and finished files can be kept safely."""


class DownloadControl:
    def __init__(self, report):
        self.report = report
        self.pause_requested = threading.Event()
        self.cancel_requested = threading.Event()
        self.staging_folder = None
        self.transfer_folder = None
        self.last_saved_folder = None

    def listen(self, stream):
        try:
            while not self.cancel_requested.is_set():
                message = read_request(stream)
                action = message.get('type') if isinstance(message, dict) else None
                if action == 'pause':
                    self.pause_requested.set()
                elif action == 'resume':
                    self.pause_requested.clear()
                elif action == 'cancel':
                    self.cancel_requested.set()
        except (ValueError, OSError):
            self.cancel_requested.set()

    def check_cancel(self):
        if self.cancel_requested.is_set():
            raise DownloadCancelled()

    def checkpoint(self, state):
        self.check_cancel()
        if not self.pause_requested.is_set():
            return
        self.report({'state': 'paused'})
        while self.pause_requested.is_set():
            self.cancel_requested.wait(0.1)
            self.check_cancel()
        self.report({'state': state, 'resumed': True})

    def cancellation(self):
        message = 'Download cancelled.'
        if self.transfer_folder is not None and self.transfer_folder.is_dir():
            message += f' Could not remove all temporary files in {self.transfer_folder.name}.'
        if self.staging_folder is not None and self.staging_folder.is_dir():
            message += f' Playlist staging folder: {self.staging_folder.name}.'
        return {'state': 'cancelled', 'message': message, 'folderPath': self.last_saved_folder}


class DownloadLog:
    def __init__(self):
        self.errors = []

    def debug(self, message):
        pass

    def warning(self, message):
        pass

    def error(self, message):
        self.errors.append(message[:500])


def downloads_folder():
    if sys.platform == 'win32':
        folder_id = UUID('374DE290-123F-4565-9164-39C4925E467B')
        guid = (ctypes.c_ubyte * 16).from_buffer_copy(folder_id.bytes_le)
        path = ctypes.c_wchar_p()
        result = ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(path))
        if result == 0 and path.value:
            try:
                return Path(path.value)
            finally:
                ctypes.windll.ole32.CoTaskMemFree(path)
    return Path.home() / 'Downloads'


def chosen_folder(value):
    if value is None:
        return downloads_folder()
    if not isinstance(value, str) or not value or not Path(value).is_absolute():
        raise ValueError('Choose an existing folder in MediaGo.')
    folder = Path(value)
    if not folder.is_dir():
        raise ValueError('The save folder no longer exists. Choose another folder or use Downloads.')
    return folder


def choose_folder(initial):
    root = tk.Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    try:
        folder = filedialog.askdirectory(
            parent=root, initialdir=initial if initial.is_dir() else Path.home(),
            title='Choose where to save your MediaGo download', mustexist=True,
        )
        return Path(folder) if folder else None
    finally:
        root.destroy()


def run_ffmpeg(ffmpeg, *args, control=None):
    command = [ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', *args]
    options = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    if control is None:
        return subprocess.run(command, **options)
    control.check_cancel()
    with subprocess.Popen(command, **options) as process:
        try:
            while True:
                control.check_cancel()
                try:
                    _, error = process.communicate(timeout=0.2)
                    return subprocess.CompletedProcess(command, process.returncode, stderr=error)
                except subprocess.TimeoutExpired:
                    continue
        except DownloadCancelled:
            process.kill()
            process.communicate()
            raise


def merge_files(files, output, ffmpeg, audio, height, bitrate, report, control=None):
    with tempfile.TemporaryDirectory(prefix='.merge-', dir=output.parent) as workspace:
        work = Path(workspace)
        segments = []
        for index, source in enumerate(files, 1):
            report({'state': 'merging', 'percent': round(90 * (index - 1) / len(files)),
                    'completed': len(files)})
            segment = work / f'{index:05d}{output.suffix}'
            if audio:
                encoded = run_ffmpeg(ffmpeg, '-i', source, '-vn', '-ac', '2',
                                     '-ar', '48000', '-b:a', bitrate + 'k', segment, control=control)
            else:
                # Letterbox to a common canvas so clips with different aspect ratios can be joined.
                frame_height = int(height) if height != 'best' else 1080
                frame_width = round(frame_height * 16 / 18) * 2
                canvas = f'{frame_width}:{frame_height}'
                dimensions = (f'scale={canvas}:force_original_aspect_ratio=decrease:force_divisible_by=2,'
                              f'pad={canvas}:(ow-iw)/2:(oh-ih)/2,setsar=1')
                video = ('-vf', dimensions, '-r', '30', '-c:v', 'libx264', '-preset', 'veryfast',
                         '-pix_fmt', 'yuv420p', '-video_track_timescale', '90000', '-c:a', 'aac',
                         '-ar', '48000', '-ac', '2', '-af', 'apad', '-shortest', segment)
                encoded = run_ffmpeg(ffmpeg, '-i', source, '-map', '0:v:0', '-map', '0:a:0', *video,
                                     control=control)
                if encoded.returncode:
                    encoded = run_ffmpeg(ffmpeg, '-i', source, '-f', 'lavfi', '-i',
                                         'anullsrc=r=48000:cl=stereo', '-map', '0:v:0',
                                         '-map', '1:a:0', *video, control=control)
            if encoded.returncode:
                raise ValueError('FFmpeg could not prepare a playlist item for merging.')
            segments.append(segment)

        listing = work / 'segments.txt'
        listing.write_text(''.join(f"file '{segment.name}'\n" for segment in segments), encoding='ascii')
        report({'state': 'merging', 'percent': 95, 'completed': len(files)})
        joined = run_ffmpeg(ffmpeg, '-f', 'concat', '-safe', '1', '-i', listing, '-c', 'copy', output,
                            control=control)
        if joined.returncode or not output.is_file() or not output.stat().st_size:
            raise ValueError('FFmpeg could not merge the playlist.')


def publish_file(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    counter = 1
    candidate = target
    while True:
        try:
            # Windows rename refuses to overwrite an existing destination.
            if candidate.exists():
                raise FileExistsError(candidate)
            source.rename(candidate)
            return candidate
        except FileExistsError:
            counter += 1
            candidate = target.with_stem(f'{target.stem} ({counter})')


def download(request, report, destination, control=None):
    url = youtube_url(request.get('url')) if isinstance(request, dict) else None
    if not url:
        raise ValueError('Select a YouTube video or playlist.')
    control = control or DownloadControl(report)
    control.checkpoint('downloading')
    destination = destination.resolve(strict=True)

    settings = request.get('settings', {})
    audio = settings.get('format') == 'mp3'
    height = settings.get('height')
    bitrate = settings.get('bitrate', '192')
    if height not in ('best', '2160', '1440', '1080', '720', '480', '360'):
        height = 'best'
    if bitrate not in ('128', '192', '256', '320'):
        bitrate = '192'

    folder = Path(sys.executable if getattr(sys, 'frozen', False) else __file__).parent
    ffmpeg = next((str(candidate) for candidate in (
        folder / 'ffmpeg.exe', folder / '_internal' / 'ffmpeg.exe',
        folder.parent / 'vendor' / 'ffmpeg-8.0.1-essentials_build' / 'bin' / 'ffmpeg.exe',
    ) if candidate.is_file()), shutil.which('ffmpeg'))
    if not ffmpeg:
        raise ValueError('FFmpeg is missing. Reinstall the MediaGo connector.')
    node = next((str(candidate) for candidate in (
        folder / 'node.exe', folder / '_internal' / 'node.exe',
    ) if candidate.is_file()), shutil.which('node'))
    if not node:
        raise ValueError('Node.js is missing. Install Node.js and restart Chrome.')

    playlist = '/playlist?' in url
    output = '%(title)s [%(id)s].%(ext)s'
    if playlist:
        output = '%(playlist_index)03d - ' + output
        if settings.get('playlistFolder', True):
            output = '%(playlist_title|Playlist)s [%(playlist_id)s]/' + output

    merge = playlist and settings.get('mergePlaylist') is True
    delete_parts = merge and settings.get('deleteParts') is True
    stage = Path(tempfile.mkdtemp(prefix='MediaGo playlist - ', dir=destination)).resolve() if merge else destination
    if merge:
        control.staging_folder = stage
    files = []
    last_progress = 0
    logger = DownloadLog()

    def progress(data):
        nonlocal last_progress
        control.checkpoint('downloading')
        now = time.monotonic()
        if data.get('status') != 'downloading' or now - last_progress < 0.35:
            return
        last_progress = now
        total = data.get('total_bytes') or data.get('total_bytes_estimate')
        percent = round(min(100, 100 * (data.get('downloaded_bytes') or 0) / total)) if total else None
        info = data.get('info_dict', {})
        count = info.get('playlist_count') or info.get('n_entries')
        report({'state': 'downloading', 'percent': percent, 'completed': len(files),
                'total': count if isinstance(count, int) else None})

    def saved(filename):
        source = Path(filename).resolve()
        if source.is_file() and source.is_relative_to(stage) and source not in files:
            files.append(source)
            control.last_saved_folder = str(source.parent)
        control.checkpoint('downloading')
        report({'state': 'downloading', 'completed': len(files)})

    opts = {
        'paths': {'home': str(stage)},
        'outtmpl': output,
        'windowsfilenames': True,
        'noplaylist': not playlist,
        'ignoreerrors': playlist,
        'quiet': True,
        'logger': logger,
        'ffmpeg_location': ffmpeg,
        'js_runtimes': {'node': {'path': node}},
        'progress_hooks': [progress],
        'postprocessor_hooks': [lambda _: control.checkpoint('downloading')],
        'post_hooks': [saved],
        'socket_timeout': 20,
    }
    if audio:
        opts.update(format='bestaudio/best', postprocessors=[{
            'key': 'FFmpegExtractAudio', 'preferredcodec': 'mp3', 'preferredquality': bitrate,
        }])
    else:
        quality_filter = f'[height<={height}]' if height != 'best' else ''
        opts.update(
            format=f'bv*{quality_filter}+ba/b{quality_filter}',
            merge_output_format='mp4',
        )
    report({'state': 'downloading', 'completed': 0})
    try:
        # yt-dlp moves finished files to home. Its partial transfers and
        # intermediate streams stay in this job's private directory.
        with tempfile.TemporaryDirectory(prefix='.mediago-transfer-', dir=stage) as transfer:
            control.transfer_folder = Path(transfer)
            opts['paths']['temp'] = transfer
            with yt_dlp.YoutubeDL(opts) as downloader:
                result = downloader.download([url])
        control.checkpoint('downloading')
    finally:
        if merge and not any(stage.iterdir()):
            stage.rmdir()
    if not files:
        raise ValueError(logger.errors[0] if logger.errors else 'No files could be downloaded.')

    partial = bool(result or logger.errors)
    outcome = {'state': 'partial' if partial else 'complete', 'completed': len(files),
               'folder': destination.name, 'folderPath': str(files[-1].parent)}
    if not merge:
        return outcome

    if len(files) < 2:
        control.check_cancel()
        for item in files:
            published = publish_file(item, destination / item.relative_to(stage))
        shutil.rmtree(stage)
        return {**outcome, 'folderPath': str(published.parent),
                'message': 'Saved one item. Merging requires at least two.'}

    parent = files[0].parent
    title = parent.name if parent != stage else f'Playlist [{url.split("=")[-1]}]'
    suffix = '.mp3' if audio else '.mp4'
    with tempfile.TemporaryDirectory(prefix='.output-', dir=stage) as workspace:
        output = Path(workspace) / f'{title} - merged{suffix}'
        try:
            merge_files(files, output, ffmpeg, audio, height, bitrate, report, control)
            control.check_cancel()
            published = publish_file(output, destination / parent.relative_to(stage) / output.name)
        except (ValueError, OSError):
            return {**outcome, 'state': 'partial', 'folder': stage.name,
                    'message': f'Could not merge. Original files are in {stage.name}.'}
        if not delete_parts or partial:
            for item in files:
                publish_file(item, destination / item.relative_to(stage))
    shutil.rmtree(stage)
    return {**outcome, 'folderPath': str(published.parent),
            'merged': True, 'deletedParts': delete_parts and not partial}


def main():
    if sys.platform == 'win32':
        import msvcrt

        msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
        msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)
    # The listener may still be reading at exit. An unbuffered pipe avoids
    # holding a Python buffered-stream lock during interpreter shutdown.
    request_stream = sys.stdin.buffer.raw
    response_stream = sys.stdout.buffer

    def report(message):
        payload = json.dumps(message).encode('utf-8')
        response_stream.write(struct.pack('=I', len(payload)) + payload)
        response_stream.flush()

    control = None
    try:
        if read_request(request_stream) != {'type': 'hello', 'version': 5}:
            raise ValueError('Update the MediaGo Chrome extension.')
        report({'type': 'ready', 'version': 5})
        request = read_request(request_stream)
        if isinstance(request, dict) and request.get('type') == 'open-folder':
            folder = request.get('folder')
            if not isinstance(folder, str) or not Path(folder).is_absolute() or not Path(folder).is_dir():
                raise ValueError('The last download folder is no longer available.')
            os.startfile(folder, 'explore')
            report({'state': 'folder-opened'})
            return
        if isinstance(request, dict) and request.get('type') == 'pick-folder':
            try:
                initial = chosen_folder(request.get('folder'))
            except (ValueError, OSError):
                initial = downloads_folder()
            selected = choose_folder(initial)
            if selected is None:
                report({'state': 'cancelled'})
            else:
                report({'state': 'folder-picked', 'folder': str(selected.resolve(strict=True))})
            return
        if (not isinstance(request, dict) or request.get('type') != 'download'
                or not isinstance(request.get('settings'), dict)):
            raise ValueError('Invalid download request.')
        if not youtube_url(request.get('url')):
            raise ValueError('Select a YouTube video or playlist.')
        destination = chosen_folder(request.get('folder'))
        if request.get('folder') is None:
            destination.mkdir(parents=True, exist_ok=True)
        control = DownloadControl(report)
        threading.Thread(target=control.listen, args=(request_stream,), daemon=True).start()
        with redirect_stdout(sys.stderr):
            result = download(request, report, destination, control)
        report(result)
    except DownloadCancelled:
        report(control.cancellation())
    except (ValueError, OSError, tk.TclError, yt_dlp.utils.DownloadError) as exc:
        if control is not None and control.cancel_requested.is_set():
            report(control.cancellation())
        else:
            report({'state': 'error', 'message': str(exc)[:500]})


if __name__ == '__main__':
    main()
