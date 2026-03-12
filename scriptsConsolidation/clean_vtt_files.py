import os
import re
import glob

def clean_vtt_content(content):
    lines = content.splitlines()
    cleaned_lines = []
    
    # Regex to match timestamps (e.g., 00:00:00.000 --> 00:00:05.000)
    timestamp_pattern = re.compile(r'^\d{2}:\d{2}:\d{2}\.\d{3} --> \d{2}:\d{2}:\d{2}\.\d{3}(?: .*)?$')
    # Regex to match speaker labels or metadata (e.g., [Music], (Applause), WEBVTT, NOTE)
    metadata_pattern = re.compile(r'^(WEBVTT|NOTE|Kind:|Language:|\s*\[.*\]|\s*\(.*\)|\s*<v .*?>.*</v>)$|^(?:\d+\s*)?$')

    for line in lines:
        line = line.strip()
        if not line:  # Skip empty lines
            continue
        if timestamp_pattern.match(line):  # Skip timestamp lines
            continue
        if metadata_pattern.match(line):  # Skip metadata/speaker lines
            continue
        
        # Remove HTML tags like <c>, </c>, <i>, </i>, <v ...>
        line = re.sub(r'<[^>]*>', '', line)
        
        cleaned_lines.append(line)

    # Join lines, ensuring a space between concatenated lines if they were originally on different lines
    # and were not part of a timestamp or metadata block.
    final_content = []
    for line in cleaned_lines:
        if final_content and final_content[-1] and not final_content[-1].endswith(('.', '!', '?')):
            final_content[-1] += ' ' + line
        else:
            final_content.append(line)
            
    return '\n'.join(final_content)

current_dir = os.getcwd()
all_vtt_files = glob.glob(os.path.join(current_dir, "*.vtt"))

files_to_clean = []
for file_path in all_vtt_files:
    if not file_path.endswith("_es.cleaned.vtt"):
        files_to_clean.append(file_path)

for original_file_path in files_to_clean:
    try:
        with open(original_file_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        cleaned_content = clean_vtt_content(content)
        
        # Construct the new cleaned filename
        base_name = os.path.basename(original_file_path)
        dir_name = os.path.dirname(original_file_path)
        
        # Remove .vtt and add .es.cleaned.vtt
        new_file_name = base_name.replace(".es.vtt", ".es.cleaned.vtt")
        new_file_path = os.path.join(dir_name, new_file_name)
        
        with open(new_file_path, 'w', encoding='utf-8') as f:
            f.write(cleaned_content)
            
        os.remove(original_file_path)
        print(f"Cleaned and renamed: {original_file_path} -> {new_file_path}")
        
    except Exception as e:
        print(f"Error processing {original_file_path}: {e}")
