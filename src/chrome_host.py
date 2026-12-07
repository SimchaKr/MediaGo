"""Chrome Native Messaging host for the packaged Windows application."""

import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys


def youtube_url(value):
    if not isinstance(value, str):
        return None
    if re.fullmatch(
        r'https://www\.youtube\.com/(?:watch\?v=[\w-]{11}|'
        r'playlist\?list=[\w-]{2,150})', value, re.ASCII
    ):
        return value
    return None


def read_request(stream):
    header = stream.read(4)
    if len(header) != 4:
        raise ValueError('Missing request header')
    size, = struct.unpack('=I', header)
    if not 0 < size <= 4096:
        raise ValueError('Invalid request size')
    payload = stream.read(size)
    if len(payload) != size:
        raise ValueError('Incomplete request')
    return json.loads(payload.decode('utf-8'))


def start_download(request):
    url = youtube_url(request.get('url')) if isinstance(request, dict) else None
    if not url:
        return {'error': 'Select a YouTube video or playlist.'}
    app = Path(sys.executable).with_name('MediaGo.exe')
    if not app.is_file():
        return {'error': 'Keep MediaGoChromeHost.exe beside MediaGo.exe.'}
    try:
        subprocess.Popen(
            [str(app), '--chrome-download', url],
            cwd=app.parent,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.DETACHED_PROCESS,
            env={**os.environ, 'PYINSTALLER_RESET_ENVIRONMENT': '1'},
        )
    except OSError:
        return {'error': 'Windows could not start MediaGo.'}
    return {'ok': True}


def main():
    if sys.platform == 'win32':
        import msvcrt

        msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
        msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)
    try:
        response = start_download(read_request(sys.stdin.buffer))
    except ValueError:
        response = {'error': 'Invalid MediaGo request.'}
    payload = json.dumps(response).encode('utf-8')
    sys.stdout.buffer.write(struct.pack('=I', len(payload)) + payload)
    sys.stdout.buffer.flush()


if __name__ == '__main__':
    main()
