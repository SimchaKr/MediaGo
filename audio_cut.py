import subprocess
import sys
import time
import os
import argparse
import imageio_ffmpeg
import json

# ============ DEFAULT SETTINGS ============
DEFAULT_FADE_IN = 0       # Fade in duration in seconds (0 = disabled)
DEFAULT_FADE_OUT = 0      # Fade out duration in seconds (0 = disabled)
DEFAULT_OUTPUT_FORMAT = None  # None = same as input, or "mp3", "wav", "flac", etc.
DEFAULT_BITRATE = 192     # Audio bitrate in kbps for lossy formats
# ==========================================

SUPPORTED_FORMATS = ('.mp3', '.wav', '.flac', '.aac', '.ogg', '.m4a', '.wma', '.opus')


def get_audio_duration(ffmpeg_path, input_file):
    """Get the duration of an audio file in seconds using ffmpeg"""
    # Use ffmpeg itself to get duration (more reliable than ffprobe with imageio_ffmpeg)
    cmd = [
        ffmpeg_path,
        "-i", input_file,
        "-f", "null",
        "-"
    ]
    
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='ignore')
        # Parse duration from stderr (ffmpeg outputs info to stderr)
        import re
        match = re.search(r'Duration: (\d+):(\d+):(\d+\.?\d*)', result.stderr)
        if match:
            hours = int(match.group(1))
            minutes = int(match.group(2))
            seconds = float(match.group(3))
            return hours * 3600 + minutes * 60 + seconds
    except:
        pass
    return None


def format_time(seconds):
    """Format seconds as MM:SS or HH:MM:SS"""
    if seconds is None:
        return "unknown"
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = seconds % 60
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:05.2f}"
    return f"{minutes}:{secs:05.2f}"


def parse_time(time_str):
    """Parse time string (seconds, MM:SS, or HH:MM:SS) to seconds"""
    if time_str is None:
        return None
    
    # If it's already a number
    try:
        return float(time_str)
    except ValueError:
        pass
    
    # Parse MM:SS or HH:MM:SS
    parts = time_str.split(':')
    if len(parts) == 2:
        return float(parts[0]) * 60 + float(parts[1])
    elif len(parts) == 3:
        return float(parts[0]) * 3600 + float(parts[1]) * 60 + float(parts[2])
    
    raise ValueError(f"Invalid time format: {time_str}")


def process_audio(input_file, output_file, trim_start, trim_end, start_time, end_time, 
                  fade_in, fade_out, bitrate):
    """Process a single audio file"""
    process_start = time.time()
    
    # Get the bundled ffmpeg path
    ffmpeg_path = imageio_ffmpeg.get_ffmpeg_exe()
    
    # Get input duration
    duration = get_audio_duration(ffmpeg_path, input_file)
    duration_known = duration is not None
    
    if not duration_known:
        print(f"  Note: Could not determine duration, proceeding anyway...")
        duration = float('inf')  # Treat as infinite for calculations
    
    # Calculate actual start and end times
    actual_start = 0
    actual_end = duration if duration_known else None
    
    if trim_start:
        actual_start = trim_start
    elif start_time is not None:
        actual_start = start_time
    
    if trim_end and duration_known:
        actual_end = duration - trim_end
    elif end_time is not None:
        actual_end = end_time
    
    # Validate times
    if actual_start < 0:
        actual_start = 0
    if actual_end is not None and duration_known and actual_end > duration:
        actual_end = duration
    if actual_end is not None and actual_start >= actual_end:
        print(f"Error: Start time ({format_time(actual_start)}) >= End time ({format_time(actual_end)})")
        return False
    
    output_duration = (actual_end - actual_start) if actual_end is not None else None
    
    # Remove output file if it exists
    if os.path.exists(output_file):
        os.remove(output_file)
    
    # Build FFmpeg command
    cmd = [ffmpeg_path, "-i", input_file]
    
    # Add seek (start time) - before input for faster seeking
    if actual_start > 0:
        cmd = [ffmpeg_path, "-ss", str(actual_start), "-i", input_file]
    
    # Add duration (end time relative to start)
    if actual_end is not None and duration_known and actual_end < duration:
        cmd.extend(["-t", str(output_duration)])
    elif actual_end is not None and not duration_known:
        cmd.extend(["-t", str(actual_end - actual_start)])
    
    # Build audio filters
    audio_filters = []
    
    if fade_in > 0:
        audio_filters.append(f"afade=t=in:st=0:d={fade_in}")
    
    if fade_out > 0 and output_duration is not None:
        fade_start = output_duration - fade_out
        if fade_start > 0:
            audio_filters.append(f"afade=t=out:st={fade_start}:d={fade_out}")
    
    if audio_filters:
        cmd.extend(["-af", ",".join(audio_filters)])
    
    # Determine output codec based on extension
    output_ext = os.path.splitext(output_file)[1].lower()
    
    if output_ext == '.mp3':
        cmd.extend(["-c:a", "libmp3lame", "-b:a", f"{bitrate}k"])
    elif output_ext == '.flac':
        cmd.extend(["-c:a", "flac"])
    elif output_ext == '.wav':
        cmd.extend(["-c:a", "pcm_s16le"])
    elif output_ext == '.ogg':
        cmd.extend(["-c:a", "libvorbis", "-b:a", f"{bitrate}k"])
    elif output_ext == '.opus':
        cmd.extend(["-c:a", "libopus", "-b:a", f"{bitrate}k"])
    elif output_ext in ('.m4a', '.aac'):
        cmd.extend(["-c:a", "aac", "-b:a", f"{bitrate}k"])
    else:
        # Copy codec if same format, otherwise use default
        input_ext = os.path.splitext(input_file)[1].lower()
        if input_ext == output_ext and not audio_filters:
            cmd.extend(["-c:a", "copy"])
        else:
            cmd.extend(["-c:a", "libmp3lame", "-b:a", f"{bitrate}k"])
    
    cmd.extend(["-y", output_file])
    
    # Print operation details
    end_display = format_time(actual_end) if actual_end is not None else "end"
    print(f"  Cutting: {format_time(actual_start)} -> {end_display}")
    if output_duration is not None:
        print(f"  Output duration: {format_time(output_duration)}")
    if fade_in > 0:
        print(f"  Fade in: {fade_in}s")
    if fade_out > 0:
        print(f"  Fade out: {fade_out}s")
    print()
    
    # Run FFmpeg
    result = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='ignore')
    
    elapsed_time = time.time() - process_start
    
    if result.returncode == 0 and os.path.exists(output_file):
        input_size = os.path.getsize(input_file) / (1024 * 1024)
        output_size = os.path.getsize(output_file) / (1024 * 1024)
        
        # Get actual output duration
        actual_output_duration = get_audio_duration(ffmpeg_path, output_file)
        
        print(f"  Done!")
        input_dur_str = format_time(duration) if duration_known else "unknown"
        output_dur_str = format_time(actual_output_duration) if actual_output_duration else "unknown"
        print(f"  Input:   {input_size:.2f} MB ({input_dur_str})")
        print(f"  Output:  {output_size:.2f} MB ({output_dur_str})")
        print(f"  Runtime: {elapsed_time:.2f}s")
        return True
    else:
        print(f"  Error: FFmpeg failed")
        if result.stderr:
            # Print last few lines of error
            error_lines = result.stderr.strip().split('\n')[-3:]
            for line in error_lines:
                print(f"    {line}")
        return False


def main():
    parser = argparse.ArgumentParser(
        description="Audio cutter: trim, cut segments, and add fades to audio files",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Remove first 10 seconds
  python audio_cut.py song.mp3 --trim-start 10
  
  # Remove last 5 seconds  
  python audio_cut.py song.mp3 --trim-end 5
  
  # Remove first 10 and last 5 seconds
  python audio_cut.py song.mp3 --trim-start 10 --trim-end 5
  
  # Extract segment from 0:30 to 2:00
  python audio_cut.py song.mp3 --start 0:30 --end 2:00
  
  # Extract with fade effects
  python audio_cut.py song.mp3 --start 30 --end 120 --fade-in 2 --fade-out 3
  
  # Batch process folder
  python audio_cut.py ./music/ --trim-start 5 -o ./output/
  
  # Convert format while cutting
  python audio_cut.py song.wav --trim-start 10 --format mp3
""")
    
    parser.add_argument("input", help="Input audio file or folder")
    parser.add_argument("-o", "--output", help="Output file or folder")
    
    # Cutting options
    cut_group = parser.add_argument_group("Cutting options")
    cut_group.add_argument("--trim-start", "--ts", type=str, metavar="TIME",
                          help="Remove first X seconds (e.g., 10 or 0:10)")
    cut_group.add_argument("--trim-end", "--te", type=str, metavar="TIME",
                          help="Remove last X seconds (e.g., 5 or 0:05)")
    cut_group.add_argument("--start", "-s", type=str, metavar="TIME",
                          help="Start time (e.g., 30 or 0:30 or 1:30:00)")
    cut_group.add_argument("--end", "-e", type=str, metavar="TIME",
                          help="End time (e.g., 120 or 2:00)")
    
    # Effects
    fx_group = parser.add_argument_group("Effects")
    fx_group.add_argument("--fade-in", "--fi", type=float, default=DEFAULT_FADE_IN,
                         help=f"Fade in duration in seconds [default: {DEFAULT_FADE_IN}]")
    fx_group.add_argument("--fade-out", "--fo", type=float, default=DEFAULT_FADE_OUT,
                         help=f"Fade out duration in seconds [default: {DEFAULT_FADE_OUT}]")
    
    # Output options
    out_group = parser.add_argument_group("Output options")
    out_group.add_argument("--format", "-f", type=str, default=DEFAULT_OUTPUT_FORMAT,
                          help="Output format (mp3, wav, flac, ogg, m4a)")
    out_group.add_argument("--bitrate", "-b", type=int, default=DEFAULT_BITRATE,
                          help=f"Audio bitrate in kbps [default: {DEFAULT_BITRATE}]")
    
    args = parser.parse_args()
    
    # Parse time arguments
    trim_start = parse_time(args.trim_start) if args.trim_start else None
    trim_end = parse_time(args.trim_end) if args.trim_end else None
    start_time = parse_time(args.start) if args.start else None
    end_time = parse_time(args.end) if args.end else None
    
    # Validate: can't use both trim and absolute times
    if (trim_start or trim_end) and (start_time or end_time):
        print("Error: Cannot use --trim-start/--trim-end together with --start/--end")
        print("Use either trim mode (remove X seconds) or segment mode (extract A to B)")
        sys.exit(1)
    
    # Must specify at least one cutting option
    if not any([trim_start, trim_end, start_time, end_time]):
        print("Error: Must specify at least one cutting option:")
        print("  --trim-start / --trim-end  (remove X seconds from start/end)")
        print("  --start / --end            (extract segment from A to B)")
        sys.exit(1)
    
    input_path = args.input
    
    # Check if input is a folder or file
    if os.path.isdir(input_path):
        # Batch mode
        audio_files = [f for f in os.listdir(input_path) 
                      if f.lower().endswith(SUPPORTED_FORMATS)]
        
        if not audio_files:
            print(f"No audio files found in {input_path}")
            print(f"Supported formats: {', '.join(SUPPORTED_FORMATS)}")
            return
        
        output_folder = args.output if args.output else input_path
        os.makedirs(output_folder, exist_ok=True)
        
        print(f"\n{'='*50}")
        print(f"  BATCH MODE: {len(audio_files)} audio files")
        print(f"  Input folder:  {input_path}")
        print(f"  Output folder: {output_folder}")
        if trim_start:
            print(f"  Trim start: {trim_start}s")
        if trim_end:
            print(f"  Trim end: {trim_end}s")
        if start_time is not None:
            print(f"  Start: {format_time(start_time)}")
        if end_time is not None:
            print(f"  End: {format_time(end_time)}")
        print(f"{'='*50}\n")
        
        total_start = time.time()
        success_count = 0
        
        for i, filename in enumerate(audio_files, 1):
            input_file = os.path.join(input_path, filename)
            base_name = os.path.splitext(filename)[0]
            
            # Determine output extension
            if args.format:
                ext = f".{args.format.lower().strip('.')}"
            else:
                ext = os.path.splitext(filename)[1]
            
            output_file = os.path.join(output_folder, f"{base_name}_cut{ext}")
            
            print(f"\n[{i}/{len(audio_files)}] {filename}")
            print("-" * 40)
            
            if process_audio(input_file, output_file, trim_start, trim_end,
                           start_time, end_time, args.fade_in, args.fade_out, args.bitrate):
                success_count += 1
        
        total_time = time.time() - total_start
        print(f"\n{'='*50}")
        print(f"  BATCH COMPLETE: {success_count}/{len(audio_files)} files")
        print(f"  Total time: {total_time:.1f}s")
        print(f"{'='*50}\n")
    
    else:
        # Single file mode
        if not os.path.exists(input_path):
            print(f"Error: File not found: {input_path}")
            sys.exit(1)
        
        input_file = input_path
        
        # Determine output file
        if args.output:
            output_file = args.output
        else:
            base_name = os.path.splitext(os.path.basename(input_file))[0]
            if args.format:
                ext = f".{args.format.lower().strip('.')}"
            else:
                ext = os.path.splitext(input_file)[1]
            output_file = f"{base_name}_cut{ext}"
        
        print(f"\n{'='*50}")
        print(f"  Input:  {input_file}")
        print(f"  Output: {output_file}")
        print(f"{'='*50}\n")
        
        success = process_audio(input_file, output_file, trim_start, trim_end,
                               start_time, end_time, args.fade_in, args.fade_out, args.bitrate)
        
        if success:
            print(f"\n{'='*50}")
            print(f"  Output saved to: {output_file}")
            print(f"{'='*50}\n")


if __name__ == "__main__":
    main()
