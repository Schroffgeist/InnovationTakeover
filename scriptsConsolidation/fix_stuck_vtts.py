
import os
import re
import shutil
import json

def clean_filename(name):
    """
    Cleans a string to be suitable for a filename, replacing spaces and 
    unsafe characters with underscores, matching the project's restricted style.
    """
    if name is None or name.strip() == "":
        return ""
    # Replace characters not allowed in filenames with underscores
    # Matching the logic in subtitles/temp_subtitles/rename_vtt_final.py
    cleaned_name = re.sub(r'[^a-zA-Z0-9._-]', '_', name)
    # Replace multiple underscores with a single one
    cleaned_name = re.sub(r'_+', '_', cleaned_name)
    # Remove leading/trailing underscores
    cleaned_name = cleaned_name.strip('_')
    return cleaned_name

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

def organize_subtitles_from_temp(output_path):
    """
    Organizes subtitles from the temporary directory into their final folders.
    Uses strict underscore-based sanitization to match existing project structure.
    """
    temp_dir = os.path.join(output_path, 'temp_subtitles')
    if not os.path.exists(temp_dir):
        print(f"Temporary directory '{temp_dir}' does not exist. Nothing to organize.")
        return

    print("--- Starting organization of subtitles from temp directory ---")
    for filename in os.listdir(temp_dir):
        if filename.endswith('.info.json'):
            json_path = os.path.join(temp_dir, filename)
            
            # Identify video_id from filename (it's often video_id.info.json)
            # but sometimes it might be longer if already renamed.
            # We assume it follows the pattern: some_id.info.json
            video_id_candidate = filename.replace('.info.json', '')
            
            # Robustly find the VTT file by searching for the video ID in all temp files.
            vtt_path = None
            already_cleaned = False
            all_temp_files = os.listdir(temp_dir)
            for temp_file in all_temp_files:
                if video_id_candidate in temp_file and temp_file.endswith('.vtt'):
                    vtt_path = os.path.join(temp_dir, temp_file)
                    if '.cleaned.' in temp_file:
                        already_cleaned = True
                    break

            if vtt_path:
                try:
                    with open(json_path, 'r', encoding='utf-8') as f:
                        metadata = json.load(f)
                except Exception as e:
                    print(f"Error reading {json_path}: {e}")
                    continue

                # Extract data from metadata
                upload_date = metadata.get('upload_date', 'unknown')
                video_id = metadata.get('id', video_id_candidate)
                playlist = metadata.get('playlist', 'unknown')
                uploader_id = metadata.get('uploader_id', 'unknown')
                channel_id = metadata.get('channel_id', 'unknown')
                title = metadata.get('title', 'unknown')
                lang = 'es'
                ext = 'vtt'

                # Sanitize parts using the strict underscore logic
                playlist_clean = clean_filename(playlist)
                uploader_id_clean = clean_filename(uploader_id.replace('@', ''))
                channel_id_clean = clean_filename(channel_id)
                title_clean = clean_filename(title)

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
                    ext
                ]
                final_filename = '.'.join(filter(None, final_filename_parts))
                
                # Construct final folder name
                folder_name_parts = [channel_id_clean, uploader_id_clean, playlist_clean]
                folder_name = '.'.join(filter(None, folder_name_parts))
                
                if not folder_name:
                    print(f"Could not determine a valid directory name for {vtt_path}. Leaving in temp folder.")
                    # We don't remove JSON here just in case, or maybe we should?
                    # The original script removed it.
                    continue

                # Clean the VTT file if not already cleaned
                if not already_cleaned:
                    cleaned_temp_path = vtt_path.replace('.vtt', '.cleaned.vtt')
                    if clean_vtt_file_python(vtt_path, cleaned_temp_path):
                        os.remove(vtt_path)
                    else:
                        print(f"Skipping organization for failed-to-clean file: {vtt_path}")
                        continue
                else:
                    cleaned_temp_path = vtt_path

                # Move and rename the cleaned file
                channel_dir = os.path.join(output_path, folder_name)
                os.makedirs(channel_dir, exist_ok=True)
                dest_path = os.path.join(channel_dir, final_filename)

                print(f"Moving and renaming {cleaned_temp_path} to {dest_path}")
                try:
                    shutil.move(cleaned_temp_path, dest_path)
                    os.remove(json_path) # remove json file
                except Exception as e:
                    print(f"Error moving file {cleaned_temp_path} to {dest_path}: {e}")
            else:
                # If it's a channel info json or similar without vtt, we might want to skip or remove
                # In the temp_subtitles directory, these are usually leftovers.
                if video_id_candidate.startswith('UC'):
                     print(f"Skipping potential channel metadata: {filename}")
                     # os.remove(json_path) # Keep it if unsure, but user said "stuck files"
                else:
                     print(f"VTT file not found for {filename}. Skipping.")

    print("--- Finished organization of subtitles from temp directory ---")

if __name__ == '__main__':
    project_root = os.getcwd()
    output_base_path = os.path.join(project_root, 'subtitles')
    organize_subtitles_from_temp(output_base_path)
