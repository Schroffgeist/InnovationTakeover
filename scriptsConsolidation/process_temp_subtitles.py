import os
import json
import re
import shutil

def clean_filename(filename):
    problematic_chars = {
        ':': '_',
        '?': '_',
        '“': '_',
        '”': '_',
        '｜': '_',
        '´': '_',
        '⧸': '_',
        '＂': '_',
        '(': '_',
        ')': '_',
        ',': '_',
        ' ': '_',
        '/': '_',
        '\\': '_',
        '|': '_',
        '<': '_',
        '>': '_',
        '"': '_',
        '*': '_',
    }
    cleaned_name = filename
    for char, replacement in problematic_chars.items():
        cleaned_name = cleaned_name.replace(char, replacement)
    cleaned_name = re.sub(r'__+', '_', cleaned_name)
    cleaned_name = cleaned_name.strip('_')
    return cleaned_name

def rename_and_move_files():
    base_dir = os.getcwd()
    temp_subtitles_dir = os.path.join(base_dir, 'subtitles', 'temp_subtitles')
    subtitles_dir = os.path.join(base_dir, 'subtitles')

    if not os.path.isdir(temp_subtitles_dir):
        print(f"Directory not found: {temp_subtitles_dir}")
        return

    for info_filename in os.listdir(temp_subtitles_dir):
        if info_filename.endswith('.info.json'):
            info_filepath = os.path.join(temp_subtitles_dir, info_filename)
            
            with open(info_filepath, 'r', encoding='utf-8') as f:
                try:
                    metadata = json.load(f)
                except json.JSONDecodeError:
                    print(f"Could not decode JSON from {info_filepath}")
                    continue

            video_id = metadata.get('id')
            if not video_id:
                print(f"Could not get video ID from {info_filepath}")
                continue

            vtt_filename = f"{video_id}.es.cleaned.vtt"
            old_vtt_filepath = os.path.join(temp_subtitles_dir, vtt_filename)

            if not os.path.exists(old_vtt_filepath):
                print(f"VTT file not found for video ID {video_id}")
                continue

            upload_date = metadata.get('upload_date', 'nodate')
            uploader = metadata.get('uploader', 'nouploader')
            channel_id = metadata.get('channel_id', 'nochannel')
            title = metadata.get('title', 'notitle')
            
            cleaned_title = clean_filename(title)
            
            new_vtt_filename = f"({upload_date}).[{video_id}].{uploader}.{channel_id}.{cleaned_title}.es.cleaned.vtt"
            
            channel_dir_name = f"{channel_id}.{uploader}"
            channel_dir_path = os.path.join(subtitles_dir, channel_dir_name)
            
            os.makedirs(channel_dir_path, exist_ok=True)
            
            new_vtt_filepath = os.path.join(channel_dir_path, new_vtt_filename)
            
            print(f"Moving {old_vtt_filepath} to {new_vtt_filepath}")
            shutil.move(old_vtt_filepath, new_vtt_filepath)
            
            # Also move the info.json file, and rename it
            new_info_filename = f"({upload_date}).[{video_id}].{uploader}.{channel_id}.{cleaned_title}.info.json"
            new_info_filepath = os.path.join(channel_dir_path, new_info_filename)
            print(f"Moving {info_filepath} to {new_info_filepath}")
            shutil.move(info_filepath, new_info_filepath)

if __name__ == '__main__':
    rename_and_move_files()
