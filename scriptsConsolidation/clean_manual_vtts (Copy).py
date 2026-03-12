import os
import re
import json
import shutil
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

manual_temp_dir = "/home/reikoku/Build From Source/Gemini Taylor/YtSubtitlesMissions/subtitles/manual_temp/"

vtt_files = [
    "l66rigHUXO4.es.vtt",
    "vlYJBClCGLM.es.vtt",
    "rBE3BcN-9qg.es.vtt"
]

for vtt_file in vtt_files:
    input_path = os.path.join(manual_temp_dir, vtt_file)
    output_path = os.path.join(manual_temp_dir, vtt_file.replace(".vtt", ".cleaned.vtt"))
    clean_vtt_file_python(input_path, output_path)
