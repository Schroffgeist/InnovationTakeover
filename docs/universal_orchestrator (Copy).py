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
TEMP_DIR = "universal_temp"
NOTES_DIR = os.path.join(TEMP_DIR, "notes")
PARTIAL_SCRIPTS_DIR = os.path.join(TEMP_DIR, "partial_scripts")
OUTPUT_FILE = "universal_output.md"

# Chunking Configuration for Analysis
CHUNK_SIZE = 100000  # Characters
CHUNK_OVERLAP = 2000

# Batching Configuration for Synthesis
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

def get_file_id(file_path):
    """Generates a unique ID for a file path."""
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
        elif ext == '.vtt':
            with open(file_path, 'r', encoding='utf-8') as f: return clean_vtt_content(f.read())
        elif ext in ['.docx', '.pptx', '.xlsx', '.odt', '.epub', '.html']:
            # Use pandoc for office and other formats
            res = subprocess.run(["pandoc", "-f", "auto", "-t", "plain", file_path], capture_output=True, text=True, check=True)
            return res.stdout
        else:
            # Fallback to plain text
            with open(file_path, 'r', encoding='utf-8', errors='replace') as f: return f.read()
    except Exception as e:
        print(f"[UniversalOrchestrator] Error reading {file_path}: {e}")
        return None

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
        print(f"Error: Unknown CLI {args.cli}")
        sys.exit(1)

    try:
        # Pass prompt via stdin
        res = subprocess.run(cmd, input=prompt, capture_output=True, text=True, check=True)
        return res.stdout
    except Exception as e:
        print(f"[UniversalOrchestrator] LLM execution failed: {e}")
        return None

# --- Analysis Logic ---
def analyze_source(file_path, prompt_template, args):
    file_id = get_file_id(file_path)
    note_file_path = os.path.join(NOTES_DIR, f"{file_id}.md")
    partials_dir = os.path.join(TEMP_DIR, "partials", file_id)

    if os.path.exists(note_file_path) and os.path.getsize(note_file_path) > 10:
        print(f"[UniversalOrchestrator] Skipping (Already Analyzed): {os.path.basename(file_path)}")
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
            with open(chunk_path, 'r', encoding='utf-8') as f: chunk_notes.append(f.read())
            continue

        print(f"[UniversalOrchestrator] Analyzing {file_name} (Part {i+1}/{len(chunks)})...")
        chunk_prompt = (
            f"{prompt_template}\n\n"
            f"--- DOCUMENT CONTENT ({file_name}, PART {i+1}/{len(chunks)}) ---\n"
            f"{chunk}\n"
            f"--- END DOCUMENT PART ---\n"
        )
        
        result_text = run_llm(chunk_prompt, args)
        if result_text:
            with open(chunk_path, 'w', encoding='utf-8') as f: f.write(result_text)
            chunk_notes.append(result_text)
        else:
            return None

    full_note_content = "\n\n".join(chunk_notes)
    with open(note_file_path, 'w', encoding='utf-8') as f:
        f.write(f"## Research Notes: {file_name}\n\n{full_note_content}")
    return full_note_content

# --- Batching Logic ---
class _Bin:
    __slots__ = ("paths", "size")
    def __init__(self):
        self.paths = []
        self.size = 0
    def __lt__(self, other):
        return self.size < other.size

def create_balanced_batches(file_paths, target_size):
    sized_files = [(os.path.getsize(f), f) for f in file_paths if os.path.exists(f)]
    total_size = sum(s for s, f in sized_files)
    if total_size <= target_size * 1.2: return [[f for s, f in sized_files]]
    
    sized_files.sort(reverse=True)
    num_batches = max(1, int(total_size / target_size) + 1)
    bins = [_Bin() for _ in range(num_batches)]
    heapq.heapify(bins)
    for size, path in sized_files:
        b = heapq.heappop(bins); b.paths.append(path); b.size += size; heapq.heappush(bins, b)
    return [b.paths for b in bins if b.paths]

def synthesize_batch(batch_files, batch_index, total_batches, round_num, prompt_template, args):
    output_filename = f"round_{round_num}_batch_{batch_index}.md"
    output_path = os.path.join(PARTIAL_SCRIPTS_DIR, output_filename)
    
    if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
         return output_path

    print(f"[UniversalOrchestrator] [Round {round_num}] Synthesizing Batch {batch_index+1}/{total_batches}...")
    
    combined_content = ""
    for fpath in batch_files:
        with open(fpath, 'r', encoding='utf-8') as f: combined_content += f.read() + "\n\n"

    context_prompt = (
        f"{prompt_template}\n\n"
        f"**CONTEXT:** Round {round_num} of distillation. Synthesize multiple notes into a higher-level summary/script.\n"
        f"Retain specific details and quotes.\n\n"
        f"--- INPUT MATERIAL ---\n"
        f"{combined_content}\n"
        f"--- END INPUT ---\n"
    )

    result_text = run_llm(context_prompt, args)
    if result_text:
        with open(output_path, 'w', encoding='utf-8') as f: f.write(result_text)
        return output_path
    return None

def recursive_synthesis_loop(initial_files, anchor_prompt, args):
    current_files = initial_files
    round_num = 1
    while True:
        total_size = sum(os.path.getsize(f) for f in current_files if os.path.exists(f))
        if total_size < SINGLE_PROMPT_LIMIT: return current_files
        
        batches = create_balanced_batches(current_files, BATCH_TARGET_SIZE_CHARS)
        print(f"\n[UniversalOrchestrator] Round {round_num} Start. Split into {len(batches)} batches.")
        
        next_round_files = []
        for i, batch in enumerate(batches):
            res = synthesize_batch(batch, i, len(batches), round_num, anchor_prompt, args)
            if res: next_round_files.append(res)
        
        current_files = next_round_files
        round_num += 1
        if not current_files: return None

def main():
    parser = argparse.ArgumentParser(description="Universal Document & News Orchestrator")
    parser.add_argument('--inputs', nargs='+', help="Files or Directories to process")
    parser.add_argument('--urls', nargs='+', help="YouTube URLs")
    parser.add_argument('--cli', default="gemini", choices=['gemini', 'copilot', 'codex'], help="LLM CLI to use")
    parser.add_argument('--model', help="LLM Model ID")
    parser.add_argument('--workers', type=int, default=10, help="Parallel workers")
    parser.add_argument('--clean', action='store_true', help="Clean temp files")
    args = parser.parse_args()

    install_check()
    prompts = get_prompts(PROMPTS_FILE)
    
    if args.clean and os.path.exists(TEMP_DIR): shutil.rmtree(TEMP_DIR)
    os.makedirs(NOTES_DIR, exist_ok=True)
    os.makedirs(PARTIAL_SCRIPTS_DIR, exist_ok=True)

    source_files = []
    if args.inputs:
        for item in args.inputs:
            if os.path.isdir(item):
                valid_exts = ('.pdf', '.vtt', '.txt', '.md', '.docx', '.pptx', '.xlsx', '.odt', '.epub')
                for root, _, files in os.walk(item):
                    for f in files:
                        if f.lower().endswith(valid_exts): source_files.append(os.path.join(root, f))
            elif os.path.isfile(item): source_files.append(item)
        
    if args.urls:
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as exec:
            futures = [exec.submit(download_video_subs, url, TEMP_DIR) for url in args.urls]
            for f in concurrent.futures.as_completed(futures):
                if f.result(): source_files.append(f.result())

    source_files = list(set(source_files))
    if not source_files: print("No sources found."); sys.exit(1)

    print(f"[UniversalOrchestrator] Starting pipeline with {len(source_files)} files.")

    note_files = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(analyze_source, src, prompts['Researcher'], args): src for src in source_files}
        for f in concurrent.futures.as_completed(futures):
            try:
                if f.result():
                    file_id = get_file_id(futures[f])
                    p = os.path.join(NOTES_DIR, f"{file_id}.md")
                    if os.path.exists(p): note_files.append(p)
            except Exception as e: print(f"Error processing {futures[f]}: {e}")

    final_stage_files = recursive_synthesis_loop(note_files, prompts['Anchor'], args)
    if not final_stage_files: sys.exit(1)

    print("[UniversalOrchestrator] Assembling Final Output...")
    combined = ""
    for f in final_stage_files:
        with open(f, 'r', encoding='utf-8') as src: combined += src.read() + "\n\n"
    
    final_prompt = f"{prompts['Anchor']}\n\n**FINAL ASSEMBLY:** Synthesize into a seamless show/script.\n\n{combined}"
    final_result = run_llm(final_prompt, args)
    if final_result:
        with open(OUTPUT_FILE, 'w', encoding='utf-8') as f: f.write(final_result)
        print(f"[UniversalOrchestrator] SUCCESS! Saved to: {OUTPUT_FILE}")

if __name__ == "__main__":
    main()
