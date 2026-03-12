import json
import re
import os
import shutil

# --- Functions copied from subtitle_downloader_with_cleaning-restored.py ---
def sanitize_filename(filename):
    """
    Removes or replaces characters that can be problematic for shells or file systems.
    """
    # Replace known problematic characters with an underscore
    unsafe_chars = r'[$&|!*\'"`@~#]'
    sanitized = re.sub(unsafe_chars, '_', filename)
    # Replace multiple spaces with a single space
    sanitized = re.sub(r'\s+', ' ', sanitized).strip()
    return sanitized

def clean_vtt_file_python(input_filepath, output_filepath):
    """
    Applies cleaning operations to a VTT file using pure Python.
    Removes WEBVTT header, metadata, timestamps, blank lines, HTML tags,
    and duplicate lines. Prepends lines with '- '.
    """
    seen_lines = set()
    try:
        with open(input_filepath, 'r', encoding='utf-8') as infile, \
             open(output_filepath, 'w', encoding='utf-8') as outfile:
            for line in infile:
                # Skip header and metadata
                if line.strip() == 'WEBVTT' or 'Kind:' in line or 'Language:' in line:
                    continue
                # Skip timestamps
                if '-->' in line:
                    continue
                # Strip HTML tags
                line = re.sub(r'<[^>]*>', '', line)
                # Strip " >>" which often appears as &gt;&gt;
                line = line.replace('&gt;&gt;', '')
                # Normalize whitespace and strip leading/trailing space
                line = re.sub(r'\s+', ' ', line).strip()
                # Skip blank lines that might result from cleaning
                if not line:
                    continue
                # Prepend with dash and space
                line_to_check = f'- {line}'
                # Ensure uniqueness
                if line_to_check not in seen_lines:
                    outfile.write(line_to_check + '\n')
                    seen_lines.add(line_to_check)
        print(f"Cleaned '{input_filepath}' to '{output_filepath}'")
        return True
    except Exception as e:
        print(f"An unexpected error occurred during Python cleaning of {input_filepath}: {e}")
        return False

# --- Main logic ---
temp_dir = "/home/reikoku/Build From Source/Gemini Taylor/YtSubtitlesMissions/temp_manual_download"
output_base_path = "/home/reikoku/Build From Source/Gemini Taylor/YtSubtitlesMissions/subtitles"
video_id = "FzUfyVuznA8"
lang = "es"

json_path = os.path.join(temp_dir, f"{video_id}.info.json")
vtt_path = os.path.join(temp_dir, f"{video_id}.{lang}.vtt")

# Read and parse JSON metadata
with open(json_path, 'r', encoding='utf-8') as f:
    metadata = json.load(f)

# Extract data from metadata
upload_date = metadata.get('upload_date', '')
video_id = metadata.get('id', '')
playlist = metadata.get('playlist', '')
uploader_id = metadata.get('uploader_id', '')
channel_id = metadata.get('channel_id', '')
title = metadata.get('title', '')

# Sanitize parts for final filename and folder name
playlist_clean = sanitize_filename(playlist)
uploader_id_clean = sanitize_filename(uploader_id.replace('@', ''))
channel_id_clean = sanitize_filename(channel_id)
title_clean = sanitize_filename(title)

# Construct final clean filename
final_filename_parts = [
    f"({upload_date})",
    f"[{video_id}]",
    playlist_clean,
    uploader_id_clean,
    channel_id_clean,
    title_clean,
    lang,
    'cleaned',
    'vtt'
]
final_filename = '.'.join(filter(None, final_filename_parts))

# Construct final folder name
folder_name_parts = [channel_id_clean, uploader_id_clean, playlist_clean]
folder_name = '.'.join(filter(None, folder_name_parts))

if not folder_name:
    print(f"Could not determine a valid directory name for {video_id}. Placing in base subtitles folder.")
    channel_dir = output_base_path
else:
    channel_dir = os.path.join(output_base_path, folder_name)

os.makedirs(channel_dir, exist_ok=True)

# Clean the VTT file
cleaned_temp_path = os.path.join(temp_dir, f"{video_id}.{lang}.cleaned.vtt")
if clean_vtt_file_python(vtt_path, cleaned_temp_path):
    # Move and rename the cleaned file
    dest_path = os.path.join(channel_dir, final_filename)
    print(f"Moving and renaming {cleaned_temp_path} to {dest_path}")
    try:
        shutil.move(cleaned_temp_path, dest_path)
        print("Subtitle processing complete.")
    except Exception as e:
        print(f"Error moving file: {e}")
else:
    print(f"Skipping organization for failed-to-clean file: {vtt_path}")

# Clean up temporary directory
try:
    shutil.rmtree(temp_dir)
    print(f"Removed temporary directory: {temp_dir}")
except OSError as e:
    print(f"Error removing temp directory {temp_dir}: {e}")
