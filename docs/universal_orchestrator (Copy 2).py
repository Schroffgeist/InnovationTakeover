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
from typing import List, Dict

# --- Configuration ---
PROMPTS_FILE = "NEWS_PROMPTS.md"
TEMP_DIR = "universal_temp"
NOTES_DIR = os.path.join(TEMP_DIR, "notes")
PARTIAL_SCRIPTS_DIR = os.path.join(TEMP_DIR, "partial_scripts")
OUTPUT_FILE = "universal_output.md"

# Initial Analysis Configuration
ANALYSIS_BATCH_TARGET_CHARS = 250000 # Batch small files together
CHUNK_SIZE = 150000                  # Max size for a single LLM call in analysis
CHUNK_OVERLAP = 5000

# Synthesis Configuration
BATCH_TARGET_SIZE_CHARS = 800000
SINGLE_PROMPT_LIMIT = 1000000

def install_check():
    """Checks for necessary tools."""
    missing = []
    if not shutil.which("yt-dlp"): missing.append("yt-dlp")
    if not shutil.which("pdftotext"): missing.append("poppler-utils (pdftotext)")
    if not shutil.which("pandoc"): missing.append("pandoc")
    if missing:
        print(f"[UniversalOrchestrator] Warning: Missing optional dependencies: {', '.join(missing)}")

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
        print(f"[UniversalOrchestrator] Error: Prompt file '{prompt_file_path}' not found.")
        sys.exit(1)

def get_id(data_string):
    """Generates a unique ID."""
    hasher = hashlib.md5()
    hasher.update(data_string.encode('utf-8'))
    return hasher.hexdigest()[:12]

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
        elif ext == '.vtt':
            with open(file_path, 'r', encoding='utf-8') as f: return clean_vtt_content(f.read())
        elif ext in ['.docx', '.pptx', '.xlsx', '.odt', '.epub', '.html']:
            res = subprocess.run(["pandoc", "-f", "auto", "-t", "plain", file_path], capture_output=True, text=True, check=True)
            return res.stdout
        else:
            with open(file_path, 'r', encoding='utf-8', errors='replace') as f: return f.read()
    except Exception as e:
        print(f"[UniversalOrchestrator] Error reading {file_path}: {e}")
        return ""

def download_video_subs(url, output_dir):
    print(f"[UniversalOrchestrator] Downloading subs for: {url}")
    cmd = ["yt-dlp", "--skip-download", "--write-auto-sub", "--sub-lang", "es,en",
           "--output", f"{output_dir}/%(title)s.%(ext)s", url]
    try:
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
        files = glob.glob(os.path.join(output_dir, "*.vtt"))
        if files: return max(files, key=os.path.getctime)
    except Exception:
        print(f"[UniversalOrchestrator] Failed to download subs for {url}")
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

# --- LLM Execution ---
def run_llm(prompt, args):
    """Executes the chosen LLM CLI."""
    if args.cli == 'gemini':
        cmd = ["gemini", "--approval-mode", "yolo", "-p", ""]
        if args.model: cmd.extend(["--model", args.model])
    elif args.cli == 'copilot':
        cmd = ["copilot", "-p", ""]
        if args.model: cmd.extend(["--model", args.model])
        cmd.append("--allow-all-tools")
    elif args.cli == 'codex':
        cmd = ["codex", "exec", "", "--full-auto"]
        if args.model: cmd.extend(["--model", args.model])
    else:
        sys.exit(1)

    try:
        res = subprocess.run(cmd, input=prompt, capture_output=True, text=True, check=True)
        return res.stdout
    except Exception as e:
        print(f"[UniversalOrchestrator] LLM execution failed: {e}")
        return None

# --- Intelligent Batching & Analysis ---
def analyze_batch(file_group: List[str], prompt_template: str, args):
    """Processes a group of files or chunks of a large file."""
    group_id = get_id("".join(file_group))
    note_file_path = os.path.join(NOTES_DIR, f"batch_{group_id}.md")
    
    if os.path.exists(note_file_path) and os.path.getsize(note_file_path) > 10:
        return note_file_path

    combined_input = ""
    for f in file_group:
        txt = extract_text(f)
        if txt:
            combined_input += f"\n\n--- SOURCE: {os.path.basename(f)} ---\n{txt}\n--- END SOURCE ---"

    if not combined_input.strip(): return None

    # Handle if the combined input is still too large for one call
    input_chunks = chunk_text(combined_input, CHUNK_SIZE, CHUNK_OVERLAP)
    chunk_results = []
    
    for i, chunk in enumerate(input_chunks):
        print(f"[UniversalOrchestrator] Analyzing Group {group_id} (Part {i+1}/{len(input_chunks)})...")
        prompt = (
            f"{prompt_template}\n\n"
            f"**INSTRUCTIONS:** You are analyzing a batch of intelligence documents.\n"
            f"Perform Lossless Structural Extraction for each source found below.\n\n"
            f"--- BATCH CONTENT (PART {i+1}/{len(input_chunks)}) ---\n"
            f"{chunk}\n"
            f"--- END BATCH CONTENT ---"
        )
        res = run_llm(prompt, args)
        if res: chunk_results.append(res)

    if chunk_results:
        final_notes = "\n\n".join(chunk_results)
        with open(note_file_path, 'w', encoding='utf-8') as f:
            f.write(final_notes)
        return note_file_path
    return None

def main():
    parser = argparse.ArgumentParser(description="Universal Orchestrator with Intelligent Batching")
    parser.add_argument('--inputs', nargs='+', help="Files/Dirs to process")
    parser.add_argument('--urls', nargs='+', help="YouTube URLs")
    parser.add_argument('--cli', default="gemini", choices=['gemini', 'copilot', 'codex'])
    parser.add_argument('--model', help="LLM Model ID")
    parser.add_argument('--workers', type=int, default=10)
    parser.add_argument('--clean', action='store_true')
    args = parser.parse_args()

    install_check()
    prompts = get_prompts(PROMPTS_FILE)
    
    if args.clean and os.path.exists(TEMP_DIR): shutil.rmtree(TEMP_DIR)
    os.makedirs(NOTES_DIR, exist_ok=True)
    os.makedirs(PARTIAL_SCRIPTS_DIR, exist_ok=True)

    # 1. GATHER
    source_files = []
    if args.inputs:
        for item in args.inputs:
            if os.path.isdir(item):
                valid = ('.pdf', '.vtt', '.txt', '.md', '.docx', '.pptx', '.xlsx', '.odt', '.epub')
                for r, _, fs in os.walk(item):
                    for f in fs:
                        if f.lower().endswith(valid): source_files.append(os.path.join(r, f))
            elif os.path.isfile(item): source_files.append(item)
    
    if args.urls:
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as exec:
            futures = [exec.submit(download_video_subs, url, TEMP_DIR) for url in args.urls]
            for f in concurrent.futures.as_completed(futures):
                if f.result(): source_files.append(f.result())

    source_files = list(set(source_files))
    if not source_files: print("No sources."); sys.exit(1)

    # 2. INTELLIGENT BATCHING
    print(f"[UniversalOrchestrator] Batching {len(source_files)} files...")
    source_files.sort(key=lambda x: os.path.getsize(x))
    
    batches = []
    current_batch = []
    current_size = 0
    
    for f in source_files:
        f_size = os.path.getsize(f)
        if f_size > CHUNK_SIZE: # Large files get their own batch
            if current_batch: batches.append(current_batch)
            batches.append([f])
            current_batch = []
            current_size = 0
        elif current_size + f_size > ANALYSIS_BATCH_TARGET_CHARS:
            batches.append(current_batch)
            current_batch = [f]
            current_size = f_size
        else:
            current_batch.append(f)
            current_size += f_size
    if current_batch: batches.append(current_batch)

    print(f"[UniversalOrchestrator] Optimized into {len(batches)} analysis groups.")

    # 3. ANALYZE (Parallel)
    note_files = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(analyze_batch, b, prompts['Researcher'], args): b for b in batches}
        for f in concurrent.futures.as_completed(futures):
            try:
                res = f.result()
                if res: note_files.append(res)
            except Exception as e: print(f"Error: {e}")

    # 4. RECURSIVE SYNTHESIS (Uses the balanced batching from before)
    print(f"[UniversalOrchestrator] Starting Recursive Synthesis on {len(note_files)} notes...")
    
    # Nested batching logic for rounds
    def round_loop(files, round_num):
        total_sz = sum(os.path.getsize(f) for f in files if os.path.exists(f))
        if total_sz < SINGLE_PROMPT_LIMIT: return files
        
        round_batches = []
        sized = [(os.path.getsize(f), f) for f in files if os.path.exists(f)]
        sized.sort(reverse=True)
        bins = [[] for _ in range(max(1, int(total_sz / BATCH_TARGET_SIZE_CHARS) + 1))]
        bin_sizes = [0] * len(bins)
        for s, p in sized:
            idx = bin_sizes.index(min(bin_sizes))
            bins[idx].append(p); bin_sizes[idx] += s
        
        next_files = []
        for i, b_files in enumerate([b for b in bins if b]):
            out = os.path.join(PARTIAL_SCRIPTS_DIR, f"r{round_num}_b{i}.md")
            if os.path.exists(out) and os.path.getsize(out) > 0:
                next_files.append(out); continue
            print(f"[UniversalOrchestrator] Round {round_num} Batch {i+1} synthesis...")
            content = ""
            for bf in b_files:
                with open(bf, 'r') as src: content += src.read() + "\n\n"
            prompt = f"{prompts['Anchor']}\n\n**CONTEXT:** Round {round_num} distillation.\n\n{content}"
            res = run_llm(prompt, args)
            if res:
                with open(out, 'w') as f: f.write(res)
                next_files.append(out)
        return round_loop(next_files, round_num + 1)

    final_stage_files = round_loop(note_files, 1)

    # 5. FINAL ASSEMBLY
    print("[UniversalOrchestrator] Final Assembly...")
    combined = ""
    for f in final_stage_files:
        with open(f, 'r') as src: combined += src.read() + "\n\n"
    
    final_res = run_llm(f"{prompts['Anchor']}\n\n**FINAL ASSEMBLY:**\n\n{combined}", args)
    if final_res:
        with open(OUTPUT_FILE, 'w') as f: f.write(final_res)
        print(f"[UniversalOrchestrator] SUCCESS! Saved to: {OUTPUT_FILE}")

if __name__ == "__main__":
    main()
