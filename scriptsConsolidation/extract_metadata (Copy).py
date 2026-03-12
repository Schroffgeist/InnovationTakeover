import json
import os

json_file_path = "/home/reikoku/Build From Source/Gemini Taylor/YtSubtitlesMissions/subtitles/manual_temp/vlYJBClCGLM.info.json"

try:
    with open(json_file_path, 'r', encoding='utf-8') as f:
        metadata = json.load(f)

    print(f"id: {metadata.get('id')}")
    print(f"upload_date: {metadata.get('upload_date')}")
    print(f"title: {metadata.get('title')}")
    print(f"uploader_id: {metadata.get('uploader_id')}")
    print(f"channel_id: {metadata.get('channel_id')}")
    print(f"playlist: {metadata.get('playlist')}")

except Exception as e:
    print(f"Error reading or parsing JSON: {e}")
