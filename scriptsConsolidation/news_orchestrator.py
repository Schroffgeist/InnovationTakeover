#!/usr/bin/env python3
import os
import sys
import argparse
import subprocess
import glob
import re
import concurrent.futures
import shutil
import hashlib
import heapq
from typing import List

# --- Configuration ---
PROMPTS_FILE = "NEWS_PROMPTS.md"
TEMP_DIR = "news_temp"
NOTES_DIR = os.path.join(TEMP_DIR, "notes")
PARTIAL_SCRIPTS_DIR = os.path.join(TEMP_DIR, "partial_scripts")
RESEARCH_FILE = "notas_investigacion_compiladas.md"
OUTPUT_FILE = "guion_final.md"

# Chunking Configuration for Analysis
CHUNK_SIZE = 100000  # Characters (Analysis phase)
CHUNK_OVERLAP = 2000

# Batching Configuration for Synthesis
BATCH_TARGET_SIZE_CHARS = 800000 # ~1MB target per batch
SINGLE_PROMPT_LIMIT = 1000000     # If total content is less than this, go straight to final

def install_check():
    """Checks for necessary tools."""
    missing = []
    if not shutil.which("yt-dlp"): missing.append("yt-dlp")
    if not shutil.which("pdftotext"): missing.append("poppler-utils (pdftotext)")
    if not shutil.which("gemini"): missing.append("gemini-cli")
    if missing:
        print(f"[NewsRoom] Error: Missing dependencies: {', '.join(missing)}")
        sys.exit(1)

def get_prompts(prompt_file_path):
    """Reads the prompt templates."""
    prompts = {}
    try:
        with open(prompt_file_path, 'r', encoding='utf-8') as f:
            content = f.read()
        sections = content.split("--- PROMPT: ")
        for section in sections[1:]:
            if section.strip():
                try:
                    name, body = section.split(" ---", 1)
                    prompts[name.strip()] = body.strip()
                except ValueError:
                    pass
        return prompts
    except FileNotFoundError:
        print(f"[NewsRoom] Error: Prompt file '{prompt_file_path}' not found.")
        sys.exit(1)

def get_file_id(file_path):
    """Generates a unique, filesystem-safe ID for a file path."""
    hasher = hashlib.md5()
    hasher.update(file_path.encode('utf-8'))
    base = os.path.basename(file_path)
    safe_base = re.sub(r'[^a-zA-Z0-9]', '_', base)[:30]
    return f"{safe_base}_{hasher.hexdigest()[:8]}"

# --- Text Extraction & Cleaning ---
def clean_vtt_content(content):
    lines = content.splitlines()
    cleaned = []
    seen = set()
    timestamp_pat = re.compile(r'^\d{2}:\d{2}:\d{2}\.\d{3} --> \d{2}:\d{2}:\d{2}\.\d{3}')
    meta_pat = re.compile(r'^(WEBVTT|NOTE|Kind:|Language:|\s*\[.*\]|\s*\(.*\)|\s*<v .*?>.*</v>)$')
    for line in lines:
        line = line.strip()
        if not line or timestamp_pat.match(line) or meta_pat.match(line): continue
        line = re.sub(r'<[^>]*>', '', line).replace('&gt;&gt;', '')
        if line not in seen:
            cleaned.append(line)
            seen.add(line)
    return "\n".join(cleaned)

def extract_text(file_path):
    ext = os.path.splitext(file_path)[1].lower()
    try:
        if ext == '.pdf':
            res = subprocess.run(["pdftotext", "-layout", file_path, "-"], capture_output=True, text=True, check=True)
            return res.stdout
        elif ext in ['.vtt']:
            with open(file_path, 'r', encoding='utf-8') as f: return clean_vtt_content(f.read())
        else:
            with open(file_path, 'r', encoding='utf-8', errors='replace') as f: return f.read()
    except Exception as e:
        print(f"[NewsRoom] Error reading {file_path}: {e}")
        return None

def download_video_subs(url, output_dir):
    print(f"[NewsRoom] Checking/Downloading subs for: {url}")
    cmd = ["yt-dlp", "--skip-download", "--write-auto-sub", "--sub-lang", "es,en",
           "--output", f"{output_dir}/%(title)s.%(ext)s", url]
    try:
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
        files = glob.glob(os.path.join(output_dir, "*.vtt"))
        if files: return max(files, key=os.path.getctime)
    except subprocess.CalledProcessError:
        print(f"[NewsRoom] Failed to download subs for {url}")
    return None

def chunk_text(text, chunk_size, overlap):
    if len(text) <= chunk_size: return [text]
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunks.append(text[start:end])
        start += (chunk_size - overlap)
    return chunks

# --- Core Analysis Logic (Level 1) ---
def analyze_source_persistent(file_path, prompt_template, model):
    file_id = get_file_id(file_path)
    note_file_path = os.path.join(NOTES_DIR, f"{file_id}.md")
    partials_dir = os.path.join(TEMP_DIR, "partials", file_id)

    if os.path.exists(note_file_path) and os.path.getsize(note_file_path) > 10:
        print(f"[NewsRoom] Skipping (Already Analyzed): {os.path.basename(file_path)}")
        with open(note_file_path, 'r', encoding='utf-8') as f: return f.read()

    full_text = extract_text(file_path)
    if not full_text: return None
    
    file_name = os.path.basename(file_path)
    chunks = chunk_text(full_text, CHUNK_SIZE, CHUNK_OVERLAP)
    
    os.makedirs(partials_dir, exist_ok=True)
    chunk_notes = []
    
    for i, chunk in enumerate(chunks):
        chunk_path = os.path.join(partials_dir, f"chunk_{i:04d}.md")
        if os.path.exists(chunk_path) and os.path.getsize(chunk_path) > 0:
            print(f"[NewsRoom] Resuming {file_name} (Chunk {i+1}/{len(chunks)} OK)")
            with open(chunk_path, 'r', encoding='utf-8') as f: chunk_notes.append(f.read())
            continue

        print(f"[NewsRoom] Analyzing {file_name} (Part {i+1}/{len(chunks)})...")
        chunk_prompt = (
            f"{prompt_template}\n\n"
            f"--- DOCUMENT CONTENT ({file_name}, PART {i+1}/{len(chunks)}) ---\n"
            f"{chunk}\n"
            f"--- END DOCUMENT PART ---\n"
        )
        cmd = ["gemini", "--approval-mode", "yolo", "-p", chunk_prompt]
        if model and model != "default": cmd.extend(["--model", model])
        
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, check=True)
            result_text = res.stdout
            with open(chunk_path, 'w', encoding='utf-8') as f: f.write(result_text)
            chunk_notes.append(result_text)
        except Exception as e:
            print(f"[NewsRoom] Analysis failed for {file_name} Part {i+1}: {e}")
            return None

    full_note_content = "\n\n".join(chunk_notes)
    try:
        with open(note_file_path, 'w', encoding='utf-8') as f:
            f.write(f"## Research Notes: {file_name}\n\n{full_note_content}")
        # shutil.rmtree(partials_dir) # Disabled for resilience
        return full_note_content
    except Exception as e:
        print(f"[NewsRoom] Error saving final checkpoint: {e}")
        return full_note_content

# --- Advanced Batching Logic (Heap-Based / Balanced) ---
class _Bin:
    __slots__ = ("paths", "size")
    def __init__(self):
        self.paths = []
        self.size = 0
    def __lt__(self, other):
        return self.size < other.size

def create_balanced_batches(file_paths, target_batch_size_chars):
    if not file_paths: return []
    sized_files = []
    total_size = 0
    for f in file_paths:
        try:
            size = os.path.getsize(f)
            sized_files.append((size, f))
            total_size += size
        except OSError: pass
    
    if total_size <= target_batch_size_chars * 1.5:
        return [file_paths] # Fit in one batch if close enough

    sized_files.sort(reverse=True, key=lambda t: t[0])
    num_batches = max(1, int(total_size / target_batch_size_chars) + 1)
    
    bins = [_Bin() for _ in range(num_batches)]
    heapq.heapify(bins)

    for size, path in sized_files:
        smallest_bin = heapq.heappop(bins)
        smallest_bin.paths.append(path)
        smallest_bin.size += size
        heapq.heappush(bins, smallest_bin)

    return [b.paths for b in bins if b.paths]

def synthesize_batch(batch_files, batch_index, total_batches, round_num, prompt_template, model):
    """Synthesizes a batch of files into a condensed output."""
    # Output file for this synthesis step
    output_filename = f"round_{round_num}_batch_{batch_index}.md"
    output_path = os.path.join(PARTIAL_SCRIPTS_DIR, output_filename)
    
    if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
         print(f"[NewsRoom] Resuming Round {round_num} Batch {batch_index+1} (Previously done)")
         return output_path

    print(f"[NewsRoom] [Round {round_num}] Synthesizing Batch {batch_index+1}/{total_batches} ({len(batch_files)} inputs)...")
    
    combined_content = ""
    for fpath in batch_files:
        with open(fpath, 'r', encoding='utf-8') as f:
            combined_content += f.read() + "\n\n"

    # Contextual Prompt
    context_prompt = (
        f"{prompt_template}\n\n"
        f"**CONTEXT:** You are in Round {round_num} of a distillation process.\n"
        f"You are synthesizing multiple research notes or script segments into a higher-level summary/script.\n"
        f"Retain specific details, quotes, and narrative threads.\n"
        f"Do NOT make it generic.\n\n"
        f"--- INPUT MATERIAL ---\n"
        f"{combined_content}\n"
        f"--- END INPUT ---\n"
    )

    # Pass prompt via stdin to avoid Argument list too long
    cmd = ["gemini", "--approval-mode", "yolo", "-p", ""]
    if model and model != "default": cmd.extend(["--model", model])

    try:
        res = subprocess.run(cmd, input=context_prompt, capture_output=True, text=True, check=True)
        with open(output_path, 'w', encoding='utf-8') as f: f.write(res.stdout)
        return output_path
    except Exception as e:
        print(f"[NewsRoom] Synthesis failed for Round {round_num} Batch {batch_index}: {e}")
        return None

# --- Main Recursive Loop ---
def recursive_synthesis_loop(initial_files, anchor_prompt, model):
    current_files = initial_files
    round_num = 1
    
    while True:
        # Calculate total size
        total_size = sum([os.path.getsize(f) for f in current_files if os.path.exists(f)])
        print(f"\n[NewsRoom] Round {round_num} Start. {len(current_files)} files. Total Size: {total_size/1024/1024:.2f} MB")
        
        # STOP CONDITION: If small enough for one prompt, break loop
        if total_size < SINGLE_PROMPT_LIMIT:
            print("[NewsRoom] Content fits in single prompt. Proceeding to Final Assembly.")
            return current_files
        
        # Batching
        batches = create_balanced_batches(current_files, BATCH_TARGET_SIZE_CHARS)
        print(f"[NewsRoom] Content too large. Split into {len(batches)} batches for synthesis.")
        
        next_round_files = []
        # Process batches
        for i, batch in enumerate(batches):
            result_file = synthesize_batch(batch, i, len(batches), round_num, anchor_prompt, model)
            if result_file:
                next_round_files.append(result_file)
        
        current_files = next_round_files
        round_num += 1
        
        if not current_files:
             print("[NewsRoom] Error: No files produced in this round. Aborting.")
             return None

def main():
    parser = argparse.ArgumentParser(description="News Production Orchestrator (Recursive Edition)")
    parser.add_argument('--inputs', nargs='+', help="Files or Directories to scan")
    parser.add_argument('--urls', nargs='+', help="YouTube URLs to process")
    parser.add_argument('--url-file', help="File containing list of YouTube URLs")
    parser.add_argument('--model', default="default", help="LLM Model to use")
    parser.add_argument('--workers', type=int, default=10, help="Parallel workers")
    parser.add_argument('--clean', action='store_true', help="Clean ALL temp files")
    args = parser.parse_args()

    install_check()
    prompts = get_prompts(PROMPTS_FILE)
    
    if args.clean and os.path.exists(TEMP_DIR):
        shutil.rmtree(TEMP_DIR)
        print("[NewsRoom] Cleaned previous session data.")
    
    os.makedirs(NOTES_DIR, exist_ok=True)
    os.makedirs(PARTIAL_SCRIPTS_DIR, exist_ok=True)

    # 1. GATHER SOURCES
    source_files = []
    if args.inputs:
        for item in args.inputs:
            if os.path.isdir(item):
                print(f"[NewsRoom] Scanning directory: {item}")
                valid_extensions = ('.pdf', '.vtt', '.txt', '.md', '.rmd', '.tex', '.py')
                for root, _, files in os.walk(item):
                    for file in files:
                        if file.lower().endswith(valid_extensions):
                            source_files.append(os.path.join(root, file))
            elif os.path.isfile(item): source_files.append(item)
        
    if args.url_file:
        with open(args.url_file, 'r') as f:
            for line in f:
                if line.strip(): args.urls = (args.urls or []) + [line.strip()]

    if args.urls:
        print(f"[NewsRoom] Processing {len(args.urls)} URLs...")
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            futures = [executor.submit(download_video_subs, url, TEMP_DIR) for url in args.urls]
            for f in concurrent.futures.as_completed(futures):
                if f.result(): source_files.append(f.result())

    source_files = list(set(source_files))
    if not source_files:
        print("[NewsRoom] No sources found."); sys.exit(1)

    print(f"[NewsRoom] Pipeline Start: {len(source_files)} files.")

    # 2. ANALYZE SOURCES (Parallel & Persistent)
    note_files_created = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
        future_map = {executor.submit(analyze_source_persistent, src, prompts['Researcher'], args.model): src for src in source_files}
        processed_count = 0
        for future in concurrent.futures.as_completed(future_map):
            src = future_map[future]
            processed_count += 1
            try:
                if future.result():
                    file_id = get_file_id(src)
                    note_path = os.path.join(NOTES_DIR, f"{file_id}.md")
                    if os.path.exists(note_path): note_files_created.append(note_path)
                if processed_count % 10 == 0: print(f"[NewsRoom] Analysis Progress: {processed_count}/{len(source_files)}")
            except Exception as e: print(f"[NewsRoom] Error processing {src}: {e}")

    # 3. RECURSIVE SYNTHESIS
    print(f"[NewsRoom] Analysis Complete. Found {len(note_files_created)} note files. Starting Recursive Synthesis.")
    
    # This loop will keep compressing until files fit in one prompt
    final_stage_files = recursive_synthesis_loop(note_files_created, prompts['Anchor'], args.model)
    
    if not final_stage_files:
        print("[NewsRoom] Error in synthesis loop.")
        sys.exit(1)

    # 4. FINAL SHOW ASSEMBLY
    print("[NewsRoom] Assembling Final Show...")
    
    combined_final_content = ""
    for fpath in final_stage_files:
        with open(fpath, 'r', encoding='utf-8') as f:
            combined_final_content += f.read() + "\n\n"
    
    final_assembly_prompt = (
        f"{prompts['Anchor']}\n\n"
        f"**IMPORTANT INSTRUCTION:** You are the Lead Editor/Host.\n"
        f"Synthesize the following materials into one seamless, high-production value show.\n"
        f"1. Write a powerful Main Intro that sets the stage.\n"
        f"2. Ensure the narrative flows logically between topics.\n"
        f"3. Write a Grand Conclusion.\n\n"
        f"--- SHOW MATERIALS ---\n"
        f"{combined_final_content}\n"
        f"--- END MATERIALS ---\n"
    )

    # Pass prompt via stdin
    cmd = ["gemini", "--approval-mode", "yolo", "-p", ""]
    if args.model and args.model != "default": cmd.extend(["--model", args.model])

    try:
        res = subprocess.run(cmd, input=final_assembly_prompt, capture_output=True, text=True, check=True)
        with open(OUTPUT_FILE, 'w', encoding='utf-8') as outfile:
            outfile.write(res.stdout)
        print(f"[NewsRoom] SUCCESS! Final Script saved to: {OUTPUT_FILE}")
    except subprocess.CalledProcessError as e:
        print(f"[NewsRoom] Final Assembly failed: {e}")

if __name__ == "__main__":
    main()
