#!/usr/bin/env python3
import os
import subprocess
import argparse
import re
import shutil
import json
import multiprocessing
from concurrent.futures import ProcessPoolExecutor

# --- Imports from existing scripts (or re-implementing for self-containment) ---

def update_archive(output_path):
    """From archive_updater_final_v4.py"""
    subtitles_dir = os.path.abspath(output_path)
    archive_path = os.path.join(subtitles_dir, "ytdl-archive.txt")
    if not os.path.exists(subtitles_dir):
        os.makedirs(subtitles_dir)

    vtt_files = []
    for root, _, files in os.walk(subtitles_dir):
        for file in files:
            if file.endswith(".vtt"):
                vtt_files.append(os.path.join(root, file))

    print(f"Found {len(vtt_files)} .vtt files for archive update.")
    vtt_ids = set()
    regex = r'\(\d{8}\)\.\[([a-zA-Z0-9_-]{11})\s*'

    for vtt_file in vtt_files:
        match = re.search(regex, vtt_file)
        if match:
            vtt_ids.add(match.group(1))

    new_archive_content = ""
    for video_id in sorted(list(vtt_ids)):
        new_archive_content += f"youtube {video_id}\n"

    with open(archive_path, 'w') as f:
        f.write(new_archive_content)
    print(f"Successfully updated ytdl-archive.txt with {len(vtt_ids)} entries.")

def sanitize_filename(filename):
    """From subtitle_downloader_with_cleaning-restored.py"""
    unsafe_chars = r'[$&|!*\'"`@~#]'
    sanitized = re.sub(unsafe_chars, '_', filename)
    sanitized = re.sub(r'\s+', ' ', sanitized).strip()
    return sanitized

def clean_filename_strict(name):
    """From fix_stuck_vtts.py / consolidate_subtitles.py"""
    if name is None or name.strip() == "":
        return ""
    cleaned_name = re.sub(r'[^a-zA-Z0-9._-]', '_', name)
    cleaned_name = re.sub(r'_+', '_', cleaned_name)
    cleaned_name = cleaned_name.strip('_')
    return cleaned_name

def clean_vtt_file_python(input_filepath, output_filepath):
    """Standard VTT cleaning logic used in multiple scripts"""
    seen_lines = set()
    try:
        with open(input_filepath, 'r', encoding='utf-8') as infile, \
             open(output_filepath, 'w', encoding='utf-8') as outfile:
            for line in infile:
                if line.strip() == 'WEBVTT' or 'Kind:' in line or 'Language:' in line:
                    continue
                if '-->' in line:
                    continue
                line = re.sub(r'<[^>]*>', '', line)
                line = line.replace('&gt;&gt;', '')
                line = re.sub(r'\s+', ' ', line).strip()
                if not line:
                    continue
                line_to_check = f'- {line}'
                if line_to_check not in seen_lines:
                    outfile.write(line_to_check + '\n')
                    seen_lines.add(line_to_check)
        return True
    except Exception as e:
        print(f"Error cleaning {input_filepath}: {e}")
        return False

def run_yt_dlp_chunk(batch_file_chunk, datebefore, dateafter, sub_langs, temp_dir, archive_path):
    """Runs yt-dlp on a single chunk of URLs"""
    download_command = [
        'yt-dlp',
        '--windows-filenames',
        '--restrict-filenames',
        '--batch-file', batch_file_chunk,
        '--datebefore', datebefore,
        '--break-match-filters', f"upload_date >= {dateafter}",
        '--download-archive', archive_path,
        '--force-write-archive',
        '--sleep-interval', '5', # Slightly faster since we have multiple workers
        '--max-sleep-interval', '10',
        '--sleep-requests', '1',
        '--sleep-subtitles', '5',
        '--retries', '3',
        '--retry-sleep', 'exp=5:10',
        '--skip-download',
        '--match-filter', "availability ='public'",
        '--write-auto-subs',
        '--sub-langs', sub_langs,
        '--paths', temp_dir,
        '-o', '%(id)s.%(ext)s',
        '--write-info-json',
        '--break-per-input'
    ]
    
    print(f"Worker starting: {batch_file_chunk}")
    try:
        subprocess.run(download_command, check=False, capture_output=True)
    except Exception as e:
        print(f"Error in worker {batch_file_chunk}: {e}")
    print(f"Worker finished: {batch_file_chunk}")

def organize_subtitles(output_path):
    """Consolidated organization logic from downloader and fix_stuck scripts"""
    temp_dir = os.path.join(output_path, 'temp_subtitles')
    if not os.path.exists(temp_dir):
        return

    print("--- Organizing subtitles ---")
    for filename in os.listdir(temp_dir):
        if filename.endswith('.info.json'):
            json_path = os.path.join(temp_dir, filename)
            video_id_candidate = filename.replace('.info.json', '')
            
            # Find associated VTT
            vtt_path = None
            for f in os.listdir(temp_dir):
                if video_id_candidate in f and f.endswith('.vtt') and '.cleaned.' not in f:
                    vtt_path = os.path.join(temp_dir, f)
                    break
            
            if not vtt_path:
                # Check if it was already cleaned
                for f in os.listdir(temp_dir):
                    if video_id_candidate in f and '.cleaned.vtt' in f:
                         vtt_path = os.path.join(temp_dir, f)
                         break

            if vtt_path:
                try:
                    with open(json_path, 'r', encoding='utf-8') as f:
                        metadata = json.load(f)
                    
                    upload_date = metadata.get('upload_date', 'unknown')
                    video_id = metadata.get('id', video_id_candidate)
                    playlist = metadata.get('playlist', 'unknown')
                    uploader_id = metadata.get('uploader_id', 'unknown')
                    channel_id = metadata.get('channel_id', 'unknown')
                    title = metadata.get('title', 'unknown')
                    
                    # Use strict cleaning to match existing structure
                    playlist_clean = clean_filename_strict(playlist)
                    uploader_id_clean = clean_filename_strict(uploader_id.replace('@', ''))
                    channel_id_clean = clean_filename_strict(channel_id)
                    title_clean = clean_filename_strict(title)

                    final_filename = f"({upload_date}).[{video_id}].{playlist_clean}.{uploader_id_clean}.{channel_id_clean}.{title_clean}.es.cleaned.vtt"
                    folder_name = f"{channel_id_clean}.{uploader_id_clean}.{playlist_clean}"
                    
                    if not folder_name:
                        continue

                    cleaned_vtt_path = vtt_path
                    if '.cleaned.' not in vtt_path:
                        cleaned_vtt_path = os.path.join(temp_dir, f"{video_id}.cleaned.vtt")
                        if clean_vtt_file_python(vtt_path, cleaned_vtt_path):
                            os.remove(vtt_path)
                        else:
                            continue
                    
                    channel_dir = os.path.join(output_path, folder_name)
                    os.makedirs(channel_dir, exist_ok=True)
                    dest_path = os.path.join(channel_dir, final_filename)
                    
                    shutil.move(cleaned_vtt_path, dest_path)
                    os.remove(json_path)
                except Exception as e:
                    print(f"Error processing {filename}: {e}")

def get_channel_id(folder_name):
    if folder_name.startswith('UC'):
        parts = folder_name.split('.')
        if len(parts[0]) >= 20: 
            return parts[0]
    return None

def run_consolidation(base_dir):
    """From consolidate_subtitles.py"""
    if not os.path.exists(base_dir): return
    print("--- Consolidating Channel Folders ---")
    all_items = os.listdir(base_dir)
    dirs = [d for d in all_items if os.path.isdir(os.path.join(base_dir, d))]
    
    groups = {}
    for d in dirs:
        cid = get_channel_id(d)
        if cid:
            groups.setdefault(cid, []).append(d)

    for cid, folder_list in groups.items():
        sorted_folders = sorted(folder_list, key=lambda x: (len(x), ' ' in x))
        best_existing = sorted_folders[0]
        
        parts = best_existing.split('.')
        if len(parts) >= 2:
            clean_name = clean_filename_strict(parts[1])
            canonical_folder = f"{cid}.{clean_name}"
        else:
            canonical_folder = cid

        canonical_path = os.path.join(base_dir, canonical_folder)
        
        if len(folder_list) > 1 or best_existing != canonical_folder:
            os.makedirs(canonical_path, exist_ok=True)
            for folder in folder_list:
                if folder == canonical_folder: continue
                source_path = os.path.join(base_dir, folder)
                for item in os.listdir(source_path):
                    src_item_path = os.path.join(source_path, item)
                    dest_item_path = os.path.join(canonical_path, item)
                    if os.path.exists(dest_item_path):
                         name_base, ext = os.path.splitext(item)
                         dest_item_path = os.path.join(canonical_path, f"{name_base}_merged{ext}")
                    try:
                        shutil.move(src_item_path, dest_item_path)
                    except: pass
                try:
                    if not os.listdir(source_path): os.rmdir(source_path)
                except: pass

def main():
    parser = argparse.ArgumentParser(description='Consolidated YouTube Subtitle Pipeline.')
    parser.add_argument('--batch-file', required=True, help='File with list of URLs.')
    parser.add_argument('--datebefore', required=True, help='End date (YYYYMMDD).')
    parser.add_argument('--dateafter', required=True, help='Start date (YYYYMMDD).')
    parser.add_argument('--sub-langs', default='es', help='Subtitle languages.')
    parser.add_argument('--output-path', default='subtitles', help='Base directory.')
    parser.add_argument('--workers', type=int, default=1, help='Number of parallel workers for downloading.')

    args = parser.parse_args()

    # 1. Update Archive
    print("\n[STEP 1/5] Updating Archive...")
    update_archive(args.output_path)

    # 2. Parallel Download
    print(f"\n[STEP 2/5] Downloading Subtitles with {args.workers} workers...")
    temp_dir = os.path.join(args.output_path, 'temp_subtitles')
    os.makedirs(temp_dir, exist_ok=True)
    archive_path = os.path.abspath(os.path.join(args.output_path, 'ytdl-archive.txt'))

    with open(args.batch_file, 'r') as f:
        urls = [line.strip() for line in f if line.strip()]

    if args.workers > 1 and len(urls) > 1:
        # Split URLs into chunks
        chunk_size = (len(urls) + args.workers - 1) // args.workers
        chunks = [urls[i:i + chunk_size] for i in range(0, len(urls), chunk_size)]
        
        chunk_files = []
        for i, chunk in enumerate(chunks):
            chunk_file = f"{args.batch_file}.chunk_{i}"
            with open(chunk_file, 'w') as f:
                f.write('\n'.join(chunk))
            chunk_files.append(chunk_file)

        try:
            with ProcessPoolExecutor(max_workers=args.workers) as executor:
                futures = [executor.submit(run_yt_dlp_chunk, cf, args.datebefore, args.dateafter, args.sub_langs, temp_dir, archive_path) for cf in chunk_files]
                for future in futures:
                    future.result()
        finally:
            for cf in chunk_files:
                if os.path.exists(cf):
                    os.remove(cf)
    else:
        run_yt_dlp_chunk(args.batch_file, args.datebefore, args.dateafter, args.sub_langs, temp_dir, archive_path)

    # 3. Organize Subtitles
    print("\n[STEP 3/5] Organizing and Cleaning Downloads...")
    organize_subtitles(args.output_path)

    # 4. Fix Stuck/Leftover VTTs
    print("\n[STEP 4/5] Checking for leftover/stuck files...")
    organize_subtitles(args.output_path) # Running it again handles leftovers effectively

    # 5. Final Consolidation
    print("\n[STEP 5/5] Final Folder Consolidation...")
    run_consolidation(args.output_path)

    print("\nPipeline finished successfully!")

if __name__ == '__main__':
    main()
