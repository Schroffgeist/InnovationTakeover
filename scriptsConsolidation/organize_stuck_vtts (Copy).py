import os
import subprocess
import re
import shutil
import json
import time

def sanitize_filename(filename):
    """
    Removes or replaces characters that can be problematic for shells or file systems.
    """
    # Replace common problematic characters with an underscore
    problematic_chars = '[$&|!*\'"`@~#\\/]'
    sanitized = "".join(["_" if c in problematic_chars else c for c in filename])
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

def organize_stuck_subtitles(stuck_dir, output_base_dir):
    print(f"--- Starting organization of stuck subtitles in {stuck_dir} (simplified path) ---")
    processed_vtts_dir = os.path.join(output_base_dir, 'processed_vtts')
    os.makedirs(processed_vtts_dir, exist_ok=True)

    for filename in os.listdir(stuck_dir):
        if filename.endswith('.info.json'):
            json_path = os.path.join(stuck_dir, filename)

            with open(json_path, 'r', encoding='utf-8') as f:
                metadata = json.load(f)
            video_id = metadata.get('id', '')

            # Determine the VTT file to process
            vtt_to_move_path = None
            vtt_to_clean_path = None

            temp_cleaned_output_vtt_filename = f"temp_cleaned_output_{video_id}.vtt"
            temp_cleaned_output_vtt_path = os.path.join(stuck_dir, temp_cleaned_output_vtt_filename)

            if os.path.exists(temp_cleaned_output_vtt_path):
                # This file is already cleaned, just needs to be moved
                vtt_to_move_path = temp_cleaned_output_vtt_path
                print(f"DEBUG: Found already cleaned VTT: {vtt_to_move_path}")
            else:
                # Look for original VTTs that need cleaning
                vtt_filename_es = filename.replace('.info.json', '.es.vtt')
                vtt_path_es = os.path.join(stuck_dir, vtt_filename_es)
                if os.path.exists(vtt_path_es):
                    vtt_to_clean_path = vtt_path_es
                    print(f"DEBUG: Found original VTT to clean: {vtt_to_clean_path}")
                else:
                    vtt_filename_cleaned_es = filename.replace('.info.json', '.es.cleaned.vtt')
                    vtt_path_cleaned_es = os.path.join(stuck_dir, vtt_filename_cleaned_es)
                    if os.path.exists(vtt_path_cleaned_es):
                        vtt_to_clean_path = vtt_path_cleaned_es
                        print(f"DEBUG: Found original (already .cleaned) VTT to re-clean: {vtt_to_clean_path}")

            if vtt_to_move_path or vtt_to_clean_path:
                # Extract data for new filename
                upload_date = metadata.get('upload_date', '')
                title = metadata.get('title', '')
                lang = 'es'
                ext = 'vtt'

                # Sanitize title for filename
                title_clean = sanitize_filename(title)

                # Construct simplified final filename
                final_filename = f"({upload_date}).[{video_id}].{title_clean}.{lang}.cleaned.{ext}"

                if vtt_to_clean_path:
                    # Clean the VTT file, creating temp_cleaned_output_vtt_path
                    temp_output_vtt_path = os.path.join(stuck_dir, f"temp_cleaned_output_{video_id}.vtt")
                    print(f"DEBUG: Cleaning {vtt_to_clean_path} to {temp_output_vtt_path}")
                    if clean_vtt_file_python(vtt_to_clean_path, temp_output_vtt_path):
                        print(f"DEBUG: Cleaned file created at: {temp_output_vtt_path}")
                        time.sleep(0.1) # Small delay to allow filesystem to sync
                        os.remove(vtt_to_clean_path) # Remove the original VTT after cleaning
                        vtt_to_move_path = temp_output_vtt_path # Now this is the file to move
                    else:
                        print(f"Skipping organization for failed-to-clean file: {vtt_to_clean_path}")
                        os.remove(json_path)
                        continue

                # Move and rename the cleaned file to the simplified directory
                dest_path = os.path.join(processed_vtts_dir, final_filename)

                print(f"Attempting to move {vtt_to_move_path} to {dest_path}")
                print(f"Destination path: {dest_path}")
                if not os.path.exists(vtt_to_move_path):
                    print(f"DEBUG: {vtt_to_move_path} does not exist right before os.rename!")
                try:
                    os.rename(vtt_to_move_path, dest_path)
                    os.remove(json_path)
                except FileNotFoundError:
                    print(f"Error moving file: {vtt_to_move_path} not found.")
                except OSError as e:
                    print(f"OSError during rename: {e}")
            else:
                print(f"VTT file not found for {filename}. Skipping.")
                os.remove(json_path)

    print("--- Finished organization of stuck subtitles (simplified path) ---")

if __name__ == '__main__':
    stuck_directory = '/home/reikoku/Build From Source/Gemini Taylor/YtSubtitlesMissions/subtitles/stucked_vtts/'
    output_base_directory = '/home/reikoku/Build From Source/Gemini Taylor/YtSubtitlesMissions/subtitles/'
    organize_stuck_subtitles(stuck_directory, output_base_directory)