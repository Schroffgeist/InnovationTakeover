#!/usr/bin/env python3

import subprocess
import argparse
import os

def download_subtitles(url, sub_langs, output_dir, ytdlp_path):
    """
    Downloads auto-generated subtitles for a given YouTube URL.
    """
    # Ensure the output directory exists
    os.makedirs(output_dir, exist_ok=True)

    command = [
        ytdlp_path,
        '--write-auto-subs',
        '--sub-langs', sub_langs,
        '--skip-download',
        '--paths', output_dir,
        url
    ]

    print(f"Executing command: {' '.join(command)}")
    try:
        subprocess.run(command, check=True)
        print(f"Successfully initiated subtitle download for {url}")
    except subprocess.CalledProcessError as e:
        print(f"Error during subtitle download for {url}: {e}")
        print(f"Command: {e.cmd}")
        print(f"Return Code: {e.returncode}")
        print(f"Output: {e.output}")
        print(f"Stderr: {e.stderr}")
    except FileNotFoundError:
        print(f"Error: yt-dlp not found at '{ytdlp_path}'. Please ensure the path is correct.")
    except Exception as e:
        print(f"An unexpected error occurred: {e}")

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Download YouTube auto-generated subtitles.')
    parser.add_argument('--url', required=True, help='YouTube video URL.')
    parser.add_argument('--sub-langs', default='es', help='Comma-separated subtitle languages (e.g., en,es).')
    parser.add_argument('--output-dir', default='subtitles_downloaded', help='Directory to save subtitles.')
    parser.add_argument('--ytdlp-path', default='/home/reikoku/miniconda/envs/pysagrl/bin/yt-dlp', help='Absolute path to the yt-dlp executable.')

    args = parser.parse_args()

    download_subtitles(args.url, args.sub_langs, args.output_dir, args.ytdlp_path)
