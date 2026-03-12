import os
import re
import glob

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
}

def clean_filename(filename):
    cleaned_name = filename
    for char, replacement in problematic_chars.items():
        cleaned_name = cleaned_name.replace(char, replacement)
    # Replace multiple underscores with a single underscore
    cleaned_name = re.sub(r'__+', '_', cleaned_name)
    # Remove leading/trailing underscores
    cleaned_name = cleaned_name.strip('_')
    return cleaned_name

current_dir = os.getcwd()
file_list = glob.glob(os.path.join(current_dir, "*.vtt"))

for old_path in file_list:
    directory, filename = os.path.split(old_path)
    new_filename = clean_filename(filename)
    new_path = os.path.join(directory, new_filename)
    if old_path != new_path:
        print(f"mv \"{old_path}\" \"{new_path}\"")