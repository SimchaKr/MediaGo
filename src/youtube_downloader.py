#!/usr/bin/env python3
"""
MediaGo command-line downloader
Downloads videos or audio from YouTube, Kan.org.il, and many other sites using yt-dlp.

Usage:
    python youtube_downloader.py <url>                    # Download video
    python youtube_downloader.py <url> --audio            # Download audio only (MP3)
    python youtube_downloader.py <url> --audio -q 320     # Audio with 320kbps quality
    python youtube_downloader.py <url> -o ./downloads     # Specify output directory
    python youtube_downloader.py <url> -c chrome          # Use Chrome cookies (fixes bot detection)

Supported sites: YouTube, Kan.org.il, Vimeo, Twitter, and 1000+ more.
"""

import argparse
import sys
import os
import glob
import time
import shutil


def setup_ffmpeg():
    """Auto-detect and add FFmpeg to PATH if found in script directory."""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    
    # Look beside the script and in the repository's vendor directory.
    ffmpeg_folders = glob.glob(os.path.join(script_dir, 'ffmpeg-*', 'bin'))
    ffmpeg_folders += glob.glob(
        os.path.join(script_dir, '..', 'vendor', 'ffmpeg-*', 'bin'))
    
    if ffmpeg_folders:
        ffmpeg_bin = ffmpeg_folders[0]
        # Add to PATH if not already there
        if ffmpeg_bin not in os.environ.get('PATH', ''):
            os.environ['PATH'] = ffmpeg_bin + os.pathsep + os.environ.get('PATH', '')
        return True
    
    # Also check if ffmpeg is already in PATH
    import shutil
    if shutil.which('ffmpeg'):
        return True
    
    return False


# Setup FFmpeg before importing yt-dlp
if not setup_ffmpeg():
    print("Warning: FFmpeg not found. Audio extraction may not work.")
    print("Download FFmpeg and place it in the vendor folder or on PATH.")

try:
    import yt_dlp
except ImportError:
    print("Error: yt-dlp is not installed.")
    print("Install it with: pip install yt-dlp")
    sys.exit(1)


def create_progress_hook():
    """Create a progress hook to display download progress."""
    def progress_hook(d):
        if d['status'] == 'downloading':
            percent = d.get('_percent_str', 'N/A')
            speed = d.get('_speed_str', 'N/A')
            eta = d.get('_eta_str', 'N/A')
            print(f"\rDownloading: {percent} | Speed: {speed} | ETA: {eta}    ", end='', flush=True)
        elif d['status'] == 'finished':
            print(f"\nDownload complete! Processing...")
    return progress_hook


def js_runtime_options():
    """Use Node.js for YouTube's current JavaScript challenge when available."""
    return ({'js_runtimes': {'node': {}}, 'remote_components': ['ejs:github']}
            if shutil.which('node') else {})


def has_audio_only_format(formats):
    """Check if audio-only formats are available."""
    for f in formats:
        vcodec = f.get('vcodec', 'none')
        acodec = f.get('acodec', 'none')
        # Audio-only: has audio codec but no video codec
        if vcodec == 'none' and acodec != 'none':
            return True
    return False


def download(url: str, audio_only: bool = False, output_path: str = '.', audio_quality: str = '192', cookies_from_browser: str = None):
    """
    Download video or audio from YouTube.
    
    Args:
        url: YouTube video URL
        audio_only: If True, extract audio as MP3
        output_path: Directory to save the file
        audio_quality: Audio bitrate (e.g., '128', '192', '320')
        cookies_from_browser: Browser name to extract cookies from (e.g., 'chrome', 'firefox', 'edge')
    """
    # Create output directory if it doesn't exist
    if not os.path.exists(output_path):
        os.makedirs(output_path)
    
    # Base options
    base_options = {
        'outtmpl': os.path.join(output_path, '%(title)s.%(ext)s'),
        'progress_hooks': [create_progress_hook()],
        'noplaylist': True,
        # Keep TLS certificate verification enabled.  Disabling it does not
        # solve YouTube 403 responses and weakens HTTPS security.
    }
    base_options.update(js_runtime_options())
    
    if cookies_from_browser:
        base_options['cookiesfrombrowser'] = (cookies_from_browser,)
    
    video_file_path = None  # Track video file for potential deletion
    
    try:
        # First, get video info to check available formats
        print(f"Fetching video info for: {url}")
        info_opts = {'quiet': True, **js_runtime_options()}
        if cookies_from_browser:
            info_opts['cookiesfrombrowser'] = (cookies_from_browser,)
        with yt_dlp.YoutubeDL(info_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            title = info.get('title', 'Unknown')
            duration = info.get('duration', 0)
            duration_str = f"{duration // 60}:{duration % 60:02d}" if duration else "Unknown"
            formats = info.get('formats', [])
        
        print(f"Title: {title}")
        print(f"Duration: {duration_str}")
        print("-" * 50)
        
        if audio_only:
            audio_available = has_audio_only_format(formats)
            
            if audio_available:
                # Audio-only format available - download directly
                print(f"Audio-only format found! Downloading MP3 ({audio_quality}kbps)...")
                options = {**base_options,
                    'format': 'bestaudio',
                    'postprocessors': [{
                        'key': 'FFmpegExtractAudio',
                        'preferredcodec': 'mp3',
                        'preferredquality': audio_quality,
                    }],
                }
            else:
                # No audio-only format - must download video first
                print(f"No audio-only format available. Downloading video to extract audio...")
                print(f"(Video will be kept until you decide)")
                options = {**base_options,
                    'format': 'best',
                    'postprocessors': [{
                        'key': 'FFmpegExtractAudio',
                        'preferredcodec': 'mp3',
                        'preferredquality': audio_quality,
                    }],
                    'keepvideo': True,  # Always keep video first
                }
                # Build expected video file path
                safe_title = title.replace('/', '_').replace('\\', '_')
                video_file_path = os.path.join(output_path, f"{safe_title}.mp4")
        else:
            # Video download (best quality)
            print("Downloading video (best quality)...")
            options = {**base_options,
                'format': 'bv*+ba/b',
                'merge_output_format': 'mp4',
            }
        
        # Download
        with yt_dlp.YoutubeDL(options) as ydl:
            ydl.download([url])
        
        print("\n" + "=" * 50)
        print("Download completed successfully!")
        print(f"Saved to: {os.path.abspath(output_path)}")
        
        # If we downloaded video for audio extraction, ask user about keeping it
        if audio_only and video_file_path:
            # Find the actual video file (might have different extension)
            video_files = []
            for ext in ['.mp4', '.webm', '.mkv', '.avi', '.mov']:
                pattern = os.path.join(output_path, f"*{ext}")
                video_files.extend(glob.glob(pattern))
            
            # Filter to recent files (created in last 2 minutes)
            recent_videos = [f for f in video_files if time.time() - os.path.getmtime(f) < 120]
            
            if recent_videos:
                print("\n" + "-" * 50)
                print("Video file(s) kept:")
                for vf in recent_videos:
                    size_mb = os.path.getsize(vf) / (1024 * 1024)
                    print(f"  - {os.path.basename(vf)} ({size_mb:.1f} MB)")
                
                response = input("\nDo you want to KEEP the video file(s)? [Y/n]: ").strip().lower()
                
                if response in ['n', 'no']:
                    for vf in recent_videos:
                        try:
                            os.remove(vf)
                            print(f"Deleted: {os.path.basename(vf)}")
                        except Exception as e:
                            print(f"Could not delete {vf}: {e}")
                else:
                    print("Video file(s) kept.")
        
    except yt_dlp.utils.DownloadError as e:
        message = str(e)
        print(f"\nDownload error: {message}")
        if '403' in message or 'Forbidden' in message:
            print("\nYouTube refused the media stream (HTTP 403). "
                  "Retry with browser cookies, for example: -c edge or -c chrome.")
        sys.exit(1)
    except Exception as e:
        print(f"\nUnexpected error: {e}")
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description='Download videos or audio from YouTube, Kan.org.il, and 1000+ sites',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    python youtube_downloader.py https://youtube.com/watch?v=xxxxx
    python youtube_downloader.py https://youtube.com/watch?v=xxxxx --audio
    python youtube_downloader.py https://youtube.com/watch?v=xxxxx --audio -q 320
    python youtube_downloader.py https://youtube.com/watch?v=xxxxx -o downloads
    
    # Use browser cookies to bypass YouTube bot detection:
    python youtube_downloader.py https://youtube.com/watch?v=xxxxx -c chrome
    python youtube_downloader.py https://youtube.com/watch?v=xxxxx -c edge
    
    # Kan.org.il (will ask if you want to keep video after audio extraction):
    python youtube_downloader.py "https://www.kan.org.il/..." --audio
        """
    )
    
    parser.add_argument('url', help='Video URL (YouTube, Kan.org.il, Vimeo, etc.)')
    parser.add_argument('-a', '--audio', action='store_true',
                        help='Download audio only (MP3 format)')
    parser.add_argument('-o', '--output',
                        default=os.path.join(os.path.expanduser('~'), 'Downloads'),
                        help='Output directory (default: user Downloads folder)')
    parser.add_argument('-q', '--quality', default='192',
                        help='Audio quality in kbps (default: 192, options: 128, 192, 256, 320)')
    parser.add_argument('-c', '--cookies-from-browser', default=None,
                        metavar='BROWSER',
                        help='Browser to extract cookies from (chrome, firefox, edge, opera, brave, etc.)')
    
    args = parser.parse_args()
    
    download(
        url=args.url,
        audio_only=args.audio,
        output_path=args.output,
        audio_quality=args.quality,
        cookies_from_browser=args.cookies_from_browser
    )


if __name__ == '__main__':
    main()

