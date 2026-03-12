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
import time
from typing import List

# --- Configuration ---
PROMPTS_FILE = "NEWS_PROMPTS.md"
TEMP_DIR = "universal_temp"
NOTES_DIR = os.path.join(TEMP_DIR, "notes")
PARTIALS_DIR = os.path.join(TEMP_DIR, "partials")
PARTIAL_SCRIPTS_DIR = os.path.join(TEMP_DIR, "partial_scripts")
OUTPUT_FILE = "universal_output.md"
BIB_FILE = "universal_bibliography.bib"

# Initial Analysis Configuration
ANALYSIS_BATCH_TARGET_CHARS = 150000 # Smaller batches for more detail
CHUNK_SIZE = 100000                  
CHUNK_OVERLAP = 5000

# Synthesis Configuration
BATCH_TARGET_SIZE_CHARS = 300000     # Force smaller bins for synthesis to preserve length
SINGLE_PROMPT_LIMIT = 400000         

MAX_RETRIES = 3
RETRY_DELAY = 5

def install_check():
    """Checks for necessary tools."""
    missing = []
    if not shutil.which("yt-dlp"): missing.append("yt-dlp")
    if not shutil.which("pdftotext"): missing.append("poppler-utils (pdftotext)")
    if not shutil.which("pandoc"): missing.append("pandoc")
    if missing:
        print(f"[UniversalOrchestrator] Warning: Missing dependencies: {', '.join(missing)}")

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
    hasher = hashlib.md5()
    hasher.update(data_string.encode('utf-8'))
    return hasher.hexdigest()[:12]

# --- Helper Functions ---
def chunk_text(text, chunk_size, overlap):
    if len(text) <= chunk_size: return [text]
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunks.append(text[start:end])
        start += (chunk_size - overlap)
    return chunks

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

def run_llm(prompt, args):
    """Executes the chosen LLM CLI with retries and better error detection."""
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
    else: sys.exit(1)

    for attempt in range(MAX_RETRIES):
        try:
            res = subprocess.run(cmd, input=prompt, capture_output=True, text=True, check=True)
            
            # Robust error detection in output
            stdout_lower = res.stdout.lower()
            critical_errors = ["gaxioserror", "socket hang up", "quota exceeded", "rate limit"]
            if any(err in stdout_lower for err in critical_errors):
                raise subprocess.CalledProcessError(1, cmd, output=res.stdout, stderr="Detected API error in stdout")
            
            return res.stdout
        except subprocess.CalledProcessError as e:
            # Check if it was just a "YOLO mode enabled" message (success but exit code 1?) 
            # Or if it's a real failure. We assume non-zero is always a failure for now but log more.
            print(f"[UniversalOrchestrator] LLM attempt {attempt+1} failed.")
            if e.stderr: 
                # If stderr contains standard boot info, it might not be a real error
                if "YOLO mode is enabled" in e.stderr and len(e.output) > 100:
                    return e.output # It actually succeeded
                print(f"  Error Detail: {e.stderr.strip()[:300]}")
            
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_DELAY * (attempt + 1))
            else:
                return None
        except Exception as e:
            print(f"[UniversalOrchestrator] Unexpected error: {e}")
            return None
    return None

# --- Analysis Logic ---
def analyze_batch(file_group: List[str], prompt_template: str, args):
    group_id = get_id("".join(file_group))
    note_file_path = os.path.join(NOTES_DIR, f"batch_{group_id}.md")
    group_partials = os.path.join(PARTIALS_DIR, group_id)
    
    if os.path.exists(note_file_path) and os.path.getsize(note_file_path) > 500: # Ensure valid note
        return note_file_path

    os.makedirs(group_partials, exist_ok=True)
    combined_input = ""
    for f in file_group:
        txt = extract_text(f)
        if txt: combined_input += f"\n\n--- SOURCE: {os.path.basename(f)} ---\n{txt}\n--- END SOURCE ---"

    if not combined_input.strip(): return None

    input_chunks = chunk_text(combined_input, CHUNK_SIZE, CHUNK_OVERLAP)
    chunk_results = []
    
    for i, chunk in enumerate(input_chunks):
        chunk_path = os.path.join(group_partials, f"chunk_{i:04d}.md")
        if os.path.exists(chunk_path) and os.path.getsize(chunk_path) > 100:
            with open(chunk_path, 'r') as f: chunk_results.append(f.read())
            continue

        print(f"[UniversalOrchestrator] Analyzing Group {group_id} (Part {i+1}/{len(input_chunks)})...")
        prompt = f"{prompt_template}\n\n**IMPORTANT:** Be exhaustive. Extract every specific name, date, and figure found in the following content.\n\n--- CONTENT ---\n{chunk}\n--- END CONTENT ---"
        res = run_llm(prompt, args)
        if res:
            with open(chunk_path, 'w') as f: f.write(res)
            chunk_results.append(res)
        else:
            return None 

    final_notes = "\n\n".join(chunk_results)
    with open(note_file_path, 'w', encoding='utf-8') as f: f.write(final_notes)
    return note_file_path

def main():
    parser = argparse.ArgumentParser(description="Universal Orchestrator (Long-Form Edition)")
    parser.add_argument('--inputs', nargs='+', help="Files/Dirs")
    parser.add_argument('--cli', default="gemini", choices=['gemini', 'copilot', 'codex'])
    parser.add_argument('--model', help="LLM Model")
    parser.add_argument('--workers', type=int, default=10)
    parser.add_argument('--clean', action='store_true')
    args = parser.parse_args()

    install_check()
    prompts = get_prompts(PROMPTS_FILE)
    
    if args.clean and os.path.exists(TEMP_DIR): shutil.rmtree(TEMP_DIR)
    for d in [NOTES_DIR, PARTIALS_DIR, PARTIAL_SCRIPTS_DIR]: os.makedirs(d, exist_ok=True)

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
    
    source_files = list(set(source_files))
    if not source_files: print("No sources."); sys.exit(1)

    # 2. BATCHING
    source_files.sort(key=lambda x: os.path.getsize(x))
    batches, cur_b, cur_sz = [], [], 0
    for f in source_files:
        sz = os.path.getsize(f)
        if sz > CHUNK_SIZE or cur_sz + sz > ANALYSIS_BATCH_TARGET_CHARS:
            if cur_b: batches.append(cur_b)
            cur_b, cur_sz = [f], sz
        else: cur_b.append(f); cur_sz += sz
    if cur_b: batches.append(cur_b)

    print(f"[UniversalOrchestrator] {len(source_files)} files -> {len(batches)} groups.")

    # 3. ANALYZE
    note_files = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(analyze_batch, b, prompts['Researcher'], args): b for b in batches}
        for f in concurrent.futures.as_completed(futures):
            try:
                res = f.result()
                if res: note_files.append(res)
            except Exception as e: print(f"Error: {e}")

    # 4. RECURSIVE SYNTHESIS
    def round_loop(files, round_num):
        files = sorted([f for f in files if os.path.exists(f)])
        total_sz = sum(os.path.getsize(f) for f in files)
        # If we have very few files and they are small enough, stop.
        if total_sz < SINGLE_PROMPT_LIMIT and len(files) <= 2: return files
        
        print(f"\n[UniversalOrchestrator] Round {round_num} Synthesis ({len(files)} notes, {total_sz/1024:.1f} KB)...")
        sized = sorted([(os.path.getsize(f), f) for f in files], reverse=True)
        # Target more bins to preserve length
        num_bins = max(2, int(total_sz / BATCH_TARGET_SIZE_CHARS) + 1)
        bins = [[] for _ in range(num_bins)]
        bin_sz = [0] * num_bins
        for s, p in sized:
            idx = bin_sz.index(min(bin_sz))
            bins[idx].append(p); bin_sz[idx] += s
        
        next_files = []
        for i, b_files in enumerate([b for b in bins if b]):
            group_id = get_id("".join(b_files))
            out = os.path.join(PARTIAL_SCRIPTS_DIR, f"r{round_num}_{group_id}.md")
            if os.path.exists(out) and os.path.getsize(out) > 500:
                next_files.append(out); continue
            
            content = ""
            for bf in b_files:
                with open(bf, 'r') as src: content += f"\n\n--- RESEARCH NOTE ---\n{src.read()}\n"
            
            # High-detail synthesis prompt
            synthesis_prompt = (
                f"{prompts['Anchor']}\n\n"
                f"**MISSION:** Synthesize the following research notes into a LONG-FORM narrative segment.\n"
                f"DO NOT SUMMARIZE AGGRESSIVELY. Retain all specific names, dates, figures, and technical details.\n"
                f"Your goal is to build a massive, detailed component of the final script.\n\n"
                f"{content}"
            )
            
            res = run_llm(synthesis_prompt, args)
            if res:
                with open(out, 'w') as f: f.write(res)
                next_files.append(out)
        
        if not next_files: return files
        return round_loop(next_files, round_num + 1)

    final_stage_files = round_loop(note_files, 1)

    # 5. FINAL ASSEMBLY
    print("[UniversalOrchestrator] Final Assembly into Strategic Briefing...")
    combined = ""
    for f in sorted(final_stage_files):
        with open(f, 'r') as src: combined += src.read() + "\n\n"
    
    final_res = run_llm(f"{prompts['Anchor']}\n\n**FINAL MISSION:** Create the definitive Strategic Intelligence Briefing (News Script).\n"
                        f"Target Length: EXHAUSTIVE. Use every detail provided in the materials below.\n"
                        f"Group the information into a massive, multi-part cohesive narrative.\n\n"
                        f"--- MATERIALS ---\n{combined}", args)
    
    if final_res:
        with open(OUTPUT_FILE, 'w') as f: f.write(final_res)
        print(f"[UniversalOrchestrator] SUCCESS! Final result in: {OUTPUT_FILE}")
        
        # Bibliography phase
        print("[UniversalOrchestrator] Extracting Bibliography...")
        bib_prompt = "Extract all mentioned sources and references from the following text and format them as a valid BibTeX file. Respond ONLY with the BibTeX content.\n\n" + final_res[:20000]
        bib_res = run_llm(bib_prompt, args)
        if bib_res:
            with open(BIB_FILE, 'w') as f: f.write(bib_res)
            print(f"[UniversalOrchestrator] Bibliography saved to: {BIB_FILE}")

if __name__ == "__main__":
    main()
