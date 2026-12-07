import subprocess
import sys
import time
import os
import argparse
import imageio_ffmpeg

# ============ DEFAULT SETTINGS ============
DEFAULT_SPEED = 1.0         # 1.0 = no speed change, 1.75 = 75% faster
DEFAULT_CRF = 26            # Quality: 18=high, 23=default, 26=good, 32=very low
DEFAULT_PRESET = "faster"   # QSV presets: veryfast, faster, fast, medium, slow, veryslow
DEFAULT_RESOLUTION = None   # None=original, 1080, 720, 480
DEFAULT_AUDIO_BITRATE = 128 # Audio bitrate in kbps (128=ok, 192=good, 256=high, 320=best)
# ==========================================

def process_video(input_file, output_file, speed, crf, resolution, audio_bitrate, audio_only):
    """Process a single video file"""
    import time
    
    start_time = time.time()
    
    # Remove output file if it exists
    if os.path.exists(output_file):
        print(f"Output file already exists, removing...")
        os.remove(output_file)
    
    # Get the bundled ffmpeg path
    ffmpeg_path = imageio_ffmpeg.get_ffmpeg_exe()
    
    if audio_only:
        # Audio extraction mode
        cmd = [
            ffmpeg_path,
            "-i", input_file,
            "-vn",  # No video
            "-c:a", "libmp3lame",
            "-b:a", f"{audio_bitrate}k",
            "-y",
            output_file
        ]
    else:
        # Build video filter
        video_filters = []
        if speed != 1.0:
            video_filters.append(f"setpts=PTS/{speed}")
        if resolution:
            video_filters.append(f"scale=-2:{resolution}")
        
        # Build FFmpeg command
        cmd = [
            ffmpeg_path,
            "-i", input_file,
        ]
        
        # Add video filter if needed
        if video_filters:
            cmd.extend(["-filter:v", ",".join(video_filters)])
        
        # Add audio filter only if speed changed
        if speed != 1.0:
            cmd.extend(["-filter:a", f"atempo={speed}"])
        
        # Add encoding settings (Intel QSV hardware acceleration)
        cmd.extend([
            "-c:v", "h264_qsv",
            "-global_quality", str(crf),
            "-preset", "faster",
            "-c:a", "aac",
            "-b:a", f"{audio_bitrate}k",
            "-y",
            output_file
        ])
    
    print("Running FFmpeg...\n")
    result = subprocess.run(cmd)
    
    elapsed_time = time.time() - start_time
    
    if result.returncode == 0:
        input_size = os.path.getsize(input_file) / (1024 * 1024)
        output_size = os.path.getsize(output_file) / (1024 * 1024)
        reduction = (1 - output_size / input_size) * 100
        
        print(f"\n{'='*50}")
        print(f"  Done!")
        print(f"  Input:    {input_size:.1f} MB")
        print(f"  Output:   {output_size:.1f} MB ({reduction:.0f}% smaller)")
        print(f"  Runtime:  {elapsed_time:.2f} seconds")
        print(f"{'='*50}\n")
        return True
    else:
        print(f"\nError: FFmpeg failed with code {result.returncode}")
        return False


def main():
    parser = argparse.ArgumentParser(description="Video converter: speed up and/or compress videos")
    parser.add_argument("input", help="Input video file or folder (processes all .mp4 in folder)")
    parser.add_argument("-o", "--output", help="Output folder for batch mode, or output file for single file")
    parser.add_argument("-s", "--speed", type=float, default=DEFAULT_SPEED, 
                        help=f"Speed factor (1.0=normal, 1.75=faster) [default: {DEFAULT_SPEED}]")
    parser.add_argument("-q", "--quality", type=int, default=DEFAULT_CRF,
                        help=f"Quality/CRF (18=high, 23=medium, 28=low) [default: {DEFAULT_CRF}]")
    parser.add_argument("-r", "--resolution", type=int, default=DEFAULT_RESOLUTION,
                        help="Output height (1080, 720, 480) [default: original]")
    parser.add_argument("-a", "--audio-bitrate", type=int, default=DEFAULT_AUDIO_BITRATE,
                        help=f"Audio bitrate in kbps (128=ok, 192=good, 256=high) [default: {DEFAULT_AUDIO_BITRATE}]")
    parser.add_argument("--mp3", action="store_true",
                        help="Extract audio only as MP3 file")
    
    args = parser.parse_args()
    
    input_path = args.input
    speed = args.speed
    crf = args.quality
    resolution = args.resolution
    audio_bitrate = args.audio_bitrate
    audio_only = args.mp3
    
    # Check if input is a folder or a file
    if os.path.isdir(input_path):
        # Batch mode: process all .mp4 files in folder
        video_files = [f for f in os.listdir(input_path) if f.lower().endswith('.mp4')]
        
        if not video_files:
            print(f"No .mp4 files found in {input_path}")
            return
        
        # Output folder (same as input folder, or custom)
        output_folder = args.output if args.output else input_path
        os.makedirs(output_folder, exist_ok=True)
        
        print(f"\n{'='*50}")
        print(f"  BATCH MODE: {len(video_files)} videos")
        print(f"  Input folder:  {input_path}")
        print(f"  Output folder: {output_folder}")
        print(f"  Quality: {crf} | Resolution: {resolution or 'Original'}p")
        print(f"  Encoder: Intel QSV (GPU)")
        print(f"{'='*50}\n")
        
        total_start = time.time()
        success_count = 0
        
        for i, filename in enumerate(video_files, 1):
            input_file = os.path.join(input_path, filename)
            base_name = os.path.splitext(filename)[0]
            suffix = f"_{speed}x" if speed != 1.0 else "_compressed"
            ext = ".mp3" if audio_only else ".mp4"
            output_file = os.path.join(output_folder, f"{base_name}{suffix}{ext}")
            
            print(f"\n[{i}/{len(video_files)}] Processing: {filename}")
            print("-" * 50)
            
            if process_video(input_file, output_file, speed, crf, resolution, audio_bitrate, audio_only):
                success_count += 1
        
        total_time = time.time() - total_start
        print(f"\n{'='*50}")
        print(f"  BATCH COMPLETE: {success_count}/{len(video_files)} videos")
        print(f"  Total time: {total_time/60:.1f} minutes")
        print(f"{'='*50}\n")
    
    else:
        # Single file mode
        input_file = input_path
        
        # Auto-generate output filename
        if args.output:
            output_file = args.output
        elif audio_only:
            base_name = os.path.splitext(os.path.basename(input_file))[0]
            output_file = f"{base_name}.mp3"
        else:
            base_name = os.path.splitext(os.path.basename(input_file))[0]
            suffix = f"_{speed}x" if speed != 1.0 else "_compressed"
            output_file = f"{base_name}{suffix}.mp4"
        
        # Print settings
        print(f"\n{'='*50}")
        print(f"  Input:      {input_file}")
        print(f"  Output:     {output_file}")
        if audio_only:
            print(f"  Mode:       Audio extraction (MP3)")
        else:
            print(f"  Speed:      {speed}x" + (" (no change)" if speed == 1.0 else ""))
            print(f"  Quality:    {crf}")
            print(f"  Resolution: {resolution}p" if resolution else "  Resolution: Original")
            print(f"  Encoder:    Intel QSV (GPU)")
        print(f"  Audio:      {audio_bitrate}k")
        print(f"{'='*50}\n")
        
        process_video(input_file, output_file, speed, crf, resolution, audio_bitrate, audio_only)

if __name__ == "__main__":
    main()
