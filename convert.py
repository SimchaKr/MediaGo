"""Convert media files (mp4/wma to mp3, mp4 to wma) using ffmpeg."""

import argparse
import subprocess
import sys
from pathlib import Path

SUPPORTED_CONVERSIONS = {
    (".mp4", ".mp3"),
    (".mp4", ".wma"),
    (".wma", ".mp3"),
}

SUPPORTED_INPUTS = {ext for ext, _ in SUPPORTED_CONVERSIONS}


def convert_file(input_path: Path, output_format: str, output_dir: Path | None = None):
    if output_dir is None:
        output_dir = input_path.parent

    output_path = output_dir / f"{input_path.stem}.{output_format}"

    if output_path.exists():
        print(f"  Skipping (already exists): {output_path}")
        return

    cmd = ["ffmpeg", "-i", str(input_path), "-y", str(output_path)]
    print(f"  Converting: {input_path.name} -> {output_path.name}")

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"  ERROR: {result.stderr.splitlines()[-1]}")
    else:
        print(f"  Done: {output_path}")


def main():
    parser = argparse.ArgumentParser(description="Convert media files between formats.")
    parser.add_argument("input", help="Input file or folder")
    parser.add_argument(
        "-f", "--format", default="mp3", choices=["mp3", "wma"],
        help="Output format (default: mp3)",
    )
    parser.add_argument(
        "-o", "--output-dir", default=None,
        help="Output directory (default: same as input)",
    )
    args = parser.parse_args()

    input_path = Path(args.input)
    output_dir = Path(args.output_dir) if args.output_dir else None
    output_format = args.format

    if not input_path.exists():
        print(f"Error: '{input_path}' does not exist.")
        sys.exit(1)

    if output_dir and not output_dir.exists():
        output_dir.mkdir(parents=True)

    if input_path.is_file():
        if input_path.suffix.lower() not in SUPPORTED_INPUTS:
            print(f"Error: Unsupported input format '{input_path.suffix}'")
            sys.exit(1)
        convert_file(input_path, output_format, output_dir)
    elif input_path.is_dir():
        files = [f for f in input_path.iterdir() if f.suffix.lower() in SUPPORTED_INPUTS]
        if not files:
            print("No supported files found in folder.")
            sys.exit(1)
        print(f"Found {len(files)} file(s) to convert:")
        for f in files:
            convert_file(f, output_format, output_dir)
    else:
        print(f"Error: '{input_path}' is not a valid file or folder.")
        sys.exit(1)


if __name__ == "__main__":
    main()