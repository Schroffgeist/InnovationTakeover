import os
import shutil
import re

def clean_name_strict(name):
    """
    Cleans a string to be suitable for a filename, replacing spaces and 
    unsafe characters with underscores.
    """
    if name is None or name.strip() == "":
        return ""
    # Replace characters not allowed in filenames with underscores
    cleaned_name = re.sub(r'[^a-zA-Z0-9._-]', '_', name)
    # Replace multiple underscores with a single one
    cleaned_name = re.sub(r'_+', '_', cleaned_name)
    # Remove leading/trailing underscores
    cleaned_name = cleaned_name.strip('_')
    return cleaned_name

def get_channel_id(folder_name):
    """
    Extracts the ChannelID (starts with UC) from the folder name.
    Returns None if the folder does not start with 'UC'.
    """
    if folder_name.startswith('UC'):
        # Usually format is UCxxxxxxxxxxxx.Name or just UCxxxxxxxxxxxx
        parts = folder_name.split('.')
        # Basic validation: Channel IDs are usually 24 chars starting with UC
        if len(parts[0]) >= 20: 
            return parts[0]
    return None

def consolidate_subtitles(base_dir):
    if not os.path.exists(base_dir):
        print(f"Directory {base_dir} not found.")
        return

    print(f"--- Starting consolidation in {base_dir} ---")

    # 1. Gather all items and filter strictly for directories starting with 'UC'
    all_items = os.listdir(base_dir)
    
    # Safety: Explicitly ignore anything that isn't a directory
    dirs = [d for d in all_items if os.path.isdir(os.path.join(base_dir, d))]
    
    # Safety: Log files that are being skipped at this level
    files_at_root = [f for f in all_items if os.path.isfile(os.path.join(base_dir, f))]
    if files_at_root:
        print(f"INFO: Skipping {len(files_at_root)} files found at root level (wont be touched).")

    groups = {}
    for d in dirs:
        cid = get_channel_id(d)
        if cid:
            if cid not in groups:
                groups[cid] = []
            groups[cid].append(d)
        else:
            # Safety: Log folders like 'temp_subtitles' that are being skipped
            print(f"INFO: Skipping non-channel directory: {d}")

    # 2. Process each Channel ID group
    for cid, folder_list in groups.items():
        # Even if there's only one folder, we check if it needs a name cleanup 
        # to match the strict underscore convention.
        
        # Decide canonical folder name
        # Preference: 
        # 1. Shortest folder name (usually the base channel folder)
        # 2. One that already uses underscores instead of spaces
        sorted_folders = sorted(folder_list, key=lambda x: (len(x), ' ' in x))
        best_existing = sorted_folders[0]
        
        # Construct the ideal canonical name: CID.CleanName
        # We try to extract the name part from the best existing folder
        parts = best_existing.split('.')
        if len(parts) >= 2:
            clean_name = clean_name_strict(parts[1])
            canonical_folder = f"{cid}.{clean_name}"
        else:
            # If it's just the ID, leave it as is or try to find a name in other folders
            found_name = ""
            for f in folder_list:
                f_parts = f.split('.')
                if len(f_parts) >= 2:
                    found_name = clean_name_strict(f_parts[1])
                    break
            if found_name:
                canonical_folder = f"{cid}.{found_name}"
            else:
                canonical_folder = cid

        canonical_path = os.path.join(base_dir, canonical_folder)
        
        # If we have multiple folders OR the only folder name isn't "canonical"
        if len(folder_list) > 1 or best_existing != canonical_folder:
            print(f"\nProcessing Channel ID: {cid}")
            if not os.path.exists(canonical_path):
                print(f"  Creating canonical folder: {canonical_folder}")
                os.makedirs(canonical_path, exist_ok=True)
            else:
                print(f"  Using existing canonical folder: {canonical_folder}")

            for folder in folder_list:
                source_path = os.path.join(base_dir, folder)
                if folder == canonical_folder:
                    continue
                
                print(f"  Merging files from: {folder} -> {canonical_folder}")
                for item in os.listdir(source_path):
                    src_item_path = os.path.join(source_path, item)
                    dest_item_path = os.path.join(canonical_path, item)
                    
                    # Handle name collisions (identical VideoIDs)
                    if os.path.exists(dest_item_path):
                        if os.path.isfile(src_item_path) and os.path.isfile(dest_item_path):
                            src_stat = os.stat(src_item_path)
                            dst_stat = os.stat(dest_item_path)
                            if src_stat.st_size == dst_stat.st_size:
                                # Same file, safe to remove source
                                os.remove(src_item_path)
                                continue
                        
                        # Different file or directory, add suffix
                        name_base, ext = os.path.splitext(item)
                        dest_item_path = os.path.join(canonical_path, f"{name_base}_merged{ext}")

                    try:
                        shutil.move(src_item_path, dest_item_path)
                    except Exception as e:
                        print(f"    Error moving {item}: {e}")
                
                # Safety: Only remove the directory if it's now empty
                try:
                    if not os.listdir(source_path):
                        os.rmdir(source_path)
                    else:
                        print(f"    WARNING: {folder} is not empty after merge, keeping it.")
                except Exception as e:
                    print(f"    Error removing empty directory {folder}: {e}")

    print("\n--- Consolidation complete ---")

if __name__ == "__main__":
    # Use absolute path for safety
    subtitles_directory = "/home/reikoku/Build From Source/Gemini Taylor/YtSubtitlesMissions/subtitles"
    consolidate_subtitles(subtitles_directory)
