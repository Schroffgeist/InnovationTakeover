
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
    """Extracts the ChannelID (starts with UC) from the folder name."""
    if folder_name.startswith('UC'):
        parts = folder_name.split('.')
        return parts[0]
    return None

def consolidate_subtitles(base_dir):
    if not os.path.exists(base_dir):
        print(f"Directory {base_dir} not found.")
        return

    # 1. Get all directories and group by ChannelID
    all_items = os.listdir(base_dir)
    dirs = [d for d in all_items if os.path.isdir(os.path.join(base_dir, d))]
    
    groups = {}
    for d in dirs:
        cid = get_channel_id(d)
        if cid:
            if cid not in groups:
                groups[cid] = []
            groups[cid].append(d)

    # 2. Process each group
    for cid, folder_list in groups.items():
        if len(folder_list) <= 1:
            # Check if it needs renaming to strict convention even if alone
            # But the user asked for consolidation. 
            # Let's check if the existing folder follows the convention.
            current_folder = folder_list[0]
            # Simple heuristic: if it has spaces or doesn't look like UCxxx.Uploader
            # we might want to canonicalize it.
            # For now, let's focus on consolidation as requested.
            continue
        
        print(f"
Consolidating folders for Channel ID: {cid}")
        
        # Decide canonical folder name
        # Preference: 
        # 1. Shortest folder name (usually the base channel folder)
        # 2. One that already uses underscores instead of spaces
        
        # Sort by length and then by presence of spaces (prefer no spaces)
        sorted_folders = sorted(folder_list, key=lambda x: (len(x), ' ' in x))
        canonical_folder = sorted_folders[0]
        
        # If the canonical folder name has spaces, let's suggest a cleaner version
        if ' ' in canonical_folder:
             # Try to construct a clean version: CID.Uploader
             parts = canonical_folder.split('.')
             if len(parts) >= 2:
                 canonical_folder = f"{parts[0]}.{clean_name_strict(parts[1])}"
             else:
                 canonical_folder = clean_name_strict(canonical_folder)

        canonical_path = os.path.join(base_dir, canonical_folder)
        os.makedirs(canonical_path, exist_ok=True)
        
        print(f"Canonical folder: {canonical_folder}")
        
        for folder in folder_list:
            source_path = os.path.join(base_dir, folder)
            if source_path == canonical_path:
                continue
            
            print(f"  Moving files from: {folder}")
            for item in os.listdir(source_path):
                src_item_path = os.path.join(source_path, item)
                dest_item_path = os.path.join(canonical_path, item)
                
                # Handle potential name collisions
                if os.path.exists(dest_item_path):
                    # If it's the exact same file (size/mtime), we can just remove the source
                    # Otherwise, maybe append a suffix.
                    # For VTTs in this project, VideoID is unique, so collision likely means same file.
                    src_stat = os.stat(src_item_path)
                    dst_stat = os.stat(dest_item_path)
                    if src_stat.st_size == dst_stat.st_size:
                        # Probably same file, just remove source
                        if os.path.isdir(src_item_path):
                            shutil.rmtree(src_item_path)
                        else:
                            os.remove(src_item_path)
                        continue
                    else:
                        # Collision but different size, rename with suffix
                        name_base, ext = os.path.splitext(item)
                        dest_item_path = os.path.join(canonical_path, f"{name_base}_dup{ext}")

                try:
                    shutil.move(src_item_path, dest_item_path)
                except Exception as e:
                    print(f"    Error moving {item}: {e}")
            
            # Remove the now empty folder
            try:
                if not os.listdir(source_path):
                    os.rmdir(source_path)
                else:
                    print(f"    Warning: Folder {folder} is not empty after move.")
            except Exception as e:
                print(f"    Error removing folder {folder}: {e}")

if __name__ == "__main__":
    subtitles_directory = "/home/reikoku/Build From Source/Gemini Taylor/YtSubtitlesMissions/subtitles"
    consolidate_subtitles(subtitles_directory)
