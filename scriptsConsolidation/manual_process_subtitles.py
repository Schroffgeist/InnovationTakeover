import os
import re
import json

def sanitize_filename(filename):
    # Characters that can be problematic for shells or file systems
    # Using a simple list and join to avoid escaping issues in this shell env
    unsafe = ["$", "&", "|", "!", "*", "'", '"', "`", "@", "~", "#"]
    sanitized = filename
    for char in unsafe:
        sanitized = sanitized.replace(char, "_")
    # Replace multiple spaces with a single space
    sanitized = re.sub(r'\s+', ' ', sanitized).strip()
    return sanitized

def clean_vtt_file_python(input_filepath, output_filepath):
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
        return True
    except Exception as e:
        print(f"Error cleaning {input_filepath}: {e}")
        return False

temp_dir = 'videos/temp_subtitles'

for filename in os.listdir(temp_dir):
    if filename.endswith('.info.json'):
        json_path = os.path.join(temp_dir, filename)
        
        # Load metadata
        try:
            with open(json_path, 'r', encoding='utf-8') as f:
                metadata = json.load(f)
        except Exception as e:
            print(f"Error reading {json_path}: {e}")
            os.remove(json_path)
            continue
            
        # If it's a playlist info json, skip processing but remove later
        if metadata.get('_type') == 'playlist':
            continue

        video_id = metadata.get('id')
        if not video_id:
            continue
            
        vtt_filename = f"{video_id}.es.vtt"
        vtt_path = os.path.join(temp_dir, vtt_filename)

        if os.path.exists(vtt_path):
            upload_date = metadata.get('upload_date', '00000000')
            uploader_id = metadata.get('uploader_id', 'unknown').replace('@', '')
            title = metadata.get('title', 'unknown')
            
            title_clean = sanitize_filename(title)
            uploader_clean = sanitize_filename(uploader_id)

            final_filename = f"({upload_date}).[{video_id}].{uploader_clean}.{title_clean}.es.cleaned.vtt"
            final_path = os.path.join(temp_dir, final_filename)

            print(f"Processing: {title}")
            if clean_vtt_file_python(vtt_path, final_path):
                os.remove(vtt_path)
                os.remove(json_path)
                print(f"  -> Cleaned and renamed to: {final_filename}")
            else:
                print(f"  -> Failed to clean: {vtt_filename}")
        else:
            print(f"VTT not found for video id: {video_id}")
            os.remove(json_path)

# Clean up any leftover info jsons (playlists etc)
for filename in os.listdir(temp_dir):
    if filename.endswith('.info.json'):
        os.remove(os.path.join(temp_dir, filename))
