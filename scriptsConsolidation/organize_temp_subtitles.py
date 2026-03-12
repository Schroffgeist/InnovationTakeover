
import os
import re
import shutil
import json

def sanitize_filename(filename):
    """
    Removes or replaces characters that can be problematic for shells or file systems.
    """
    if not filename:
        return ""
    # Replace slashes and other problematic characters with an underscore
    # Including / \ : * ? " < > | which are problematic on many systems
    unsafe_chars = r'[\\/:*?"<>|$&|!*`@~#¿¡]'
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

def organize_subtitles_from_temp(output_path):
    """
    Organizes subtitles from the temporary directory into their final folders.
    """
    temp_dir = os.path.join(output_path, 'temp_subtitles')
    if not os.path.exists(temp_dir):
        print(f"Temporary directory '{temp_dir}' does not exist. Nothing to organize.")
        return

    print("--- Starting organization of subtitles from temp directory ---")
    for filename in os.listdir(temp_dir):
        if filename.endswith('.info.json'):
            json_path = os.path.join(temp_dir, filename)
            
            # Check for different possible VTT filename patterns
            vtt_filename_es = filename.replace('.info.json', '.es.vtt')
            vtt_filename_cleaned = filename.replace('.info.json', '.es.cleaned.vtt')
            
            vtt_path = os.path.join(temp_dir, vtt_filename_es)
            already_cleaned = False
            
            if os.path.exists(vtt_path):
                pass
            elif os.path.exists(os.path.join(temp_dir, vtt_filename_cleaned)):
                vtt_path = os.path.join(temp_dir, vtt_filename_cleaned)
                already_cleaned = True
            else:
                vtt_path = None

            if vtt_path and os.path.exists(vtt_path):
                with open(json_path, 'r', encoding='utf-8') as f:
                    metadata = json.load(f)

                # Extract data from metadata
                upload_date = metadata.get('upload_date', '')
                video_id = metadata.get('id', '')
                playlist = metadata.get('playlist', '')
                uploader_id = metadata.get('uploader_id', '')
                channel_id = metadata.get('channel_id', '')
                title = metadata.get('title', '')
                lang = 'es'
                ext = 'vtt'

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
                    ext
                ]
                final_filename = '.'.join(filter(None, final_filename_parts))
                
                # Construct final folder name
                folder_name_parts = [channel_id_clean, uploader_id_clean, playlist_clean]
                folder_name = '.'.join(filter(None, folder_name_parts))
                
                if not folder_name:
                    print(f"Could not determine a valid directory name for {vtt_path}. Leaving in temp folder.")
                    os.remove(json_path) # remove json file
                    continue

                # Clean the VTT file if not already cleaned
                if not already_cleaned:
                    cleaned_temp_path = vtt_path.replace('.vtt', '.cleaned.vtt')
                    if clean_vtt_file_python(vtt_path, cleaned_temp_path):
                        os.remove(vtt_path)
                    else:
                        print(f"Skipping organization for failed-to-clean file: {vtt_path}")
                        os.remove(json_path) # remove json file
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
                except FileNotFoundError:
                    print(f"Error moving file: {cleaned_temp_path} not found.")
            else:
                print(f"VTT file not found for {filename}. Skipping.")
                os.remove(json_path) # remove json file

    print("--- Finished organization of subtitles from temp directory ---")
    if os.path.isdir(temp_dir) and not os.listdir(temp_dir):
        try:
            os.rmdir(temp_dir)
            print(f"Removed empty temporary directory: {temp_dir}")
        except OSError as e:
            print(f"Error removing temp directory {temp_dir}: {e}")

if __name__ == '__main__':
    # Assuming the script is run from the project root
    # and subtitles are in a 'subtitles' directory relative to the root.
    project_root = os.getcwd()
    output_base_path = os.path.join(project_root, 'subtitles')
    organize_subtitles_from_temp(output_base_path)
