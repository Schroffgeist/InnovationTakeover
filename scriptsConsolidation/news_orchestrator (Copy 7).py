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

# --- Configuration ---
PROMPTS_FILE = "NEWS_PROMPTS.md"
TEMP_DIR = "news_temp"
NOTES_DIR = os.path.join(TEMP_DIR, "notes") # New: Dedicated folder for completed notes
OUTPUT_FILE = "guion_final.md"
RESEARCH_FILE = "notas_investigacion_compiladas.md"

# Chunking Configuration
CHUNK_SIZE = 100000  # Characters per chunk (approx 25k tokens)
CHUNK_OVERLAP = 2000 # Overlap to preserve context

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
    # We use a hash of the full path to ensure uniqueness even if filenames are identical in different folders
    hasher = hashlib.md5()
    hasher.update(file_path.encode('utf-8'))
    # Combine filename (for readability) and hash (for uniqueness)
    base = os.path.basename(file_path)
    safe_base = re.sub(r'[^a-zA-Z0-9]', '_', base)[:30]
    return f"{safe_base}_{hasher.hexdigest()[:8]}"

def clean_vtt_content(content):
    """Cleans VTT content for analysis."""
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
    """Universal text extractor."""
    ext = os.path.splitext(file_path)[1].lower()
    try:
        if ext == '.pdf':
            res = subprocess.run(["pdftotext", "-layout", file_path, "-"], 
                               capture_output=True, text=True, check=True)
            return res.stdout
        elif ext in ['.vtt']:
            with open(file_path, 'r', encoding='utf-8') as f:
                return clean_vtt_content(f.read())
        else:
            with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
                return f.read()
    except Exception as e:
        print(f"[NewsRoom] Error reading {file_path}: {e}")
        return None

def download_video_subs(url, output_dir):
    """Downloads subtitles for a video."""
    # Check if we already have this URL processed (simple check based on title might fail, sticking to download)
    print(f"[NewsRoom] Checking/Downloading subs for: {url}")
    cmd = [
        "yt-dlp", "--skip-download", "--write-auto-sub", "--sub-lang", "es,en",
        "--output", f"{output_dir}/%(title)s.%(ext)s", url
    ]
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

def analyze_source_persistent(file_path, prompt_template, model):
    """
    Analyzes a source file with CHUNK-LEVEL PERSISTENCE.
    1. Checks if final note exists. If yes, returns it.
    2. If no, checks for partial chunk files in 'news_temp/partials/{file_id}/'.
    3. Processes missing chunks only, saving immediately.
    4. Assembles final note and cleans up partials.
    """
    file_id = get_file_id(file_path)
    note_file_path = os.path.join(NOTES_DIR, f"{file_id}.md")
    
    # Directory for partial chunk results
    partials_dir = os.path.join(TEMP_DIR, "partials", file_id)

    # --- 1. FINAL SUCCESS CHECK ---
    if os.path.exists(note_file_path):
        if os.path.getsize(note_file_path) > 10: 
            print(f"[NewsRoom] Skipping (Already Analyzed): {os.path.basename(file_path)}")
            with open(note_file_path, 'r', encoding='utf-8') as f:
                return f.read()

    # --- 2. PREPARE CHUNKS ---
    full_text = extract_text(file_path)
    if not full_text: return None
    
    file_name = os.path.basename(file_path)
    chunks = chunk_text(full_text, CHUNK_SIZE, CHUNK_OVERLAP)
    
    os.makedirs(partials_dir, exist_ok=True)
    
    chunk_notes = []
    
    # --- 3. PROCESS CHUNKS ---
    for i, chunk in enumerate(chunks):
        chunk_path = os.path.join(partials_dir, f"chunk_{i:04d}.md")
        
        # Check if this specific chunk is already done
        if os.path.exists(chunk_path) and os.path.getsize(chunk_path) > 0:
            print(f"[NewsRoom] Resuming {file_name} (Chunk {i+1}/{len(chunks)} OK)")
            with open(chunk_path, 'r', encoding='utf-8') as f:
                chunk_notes.append(f.read())
            continue

        # If not done, process it
        print(f"[NewsRoom] Analyzing {file_name} (Part {i+1}/{len(chunks)})...")
        chunk_prompt = (
            f"{prompt_template}\n\n"
            f"--- DOCUMENT CONTENT ({file_name}, PART {i+1}/{len(chunks)}) ---\n"
            f"{chunk}\n"
            f"--- END DOCUMENT PART ---\n"
        )
        
        cmd = ["gemini", "--approval-mode", "yolo", chunk_prompt]
        if model and model != "default": cmd.extend(["--model", model])
        
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, check=True)
            result_text = res.stdout
            
            # Save IMMEDIATELY
            with open(chunk_path, 'w', encoding='utf-8') as f:
                f.write(result_text)
            
            chunk_notes.append(result_text)
            
        except Exception as e:
            print(f"[NewsRoom] Analysis failed for {file_name} Part {i+1}: {e}")
            return None # Fail safely, but keep existing partials for next run

    # --- 4. ASSEMBLE & CLEANUP ---
    full_note_content = "\n\n".join(chunk_notes)
    
    try:
        with open(note_file_path, 'w', encoding='utf-8') as f:
            f.write(f"## Research Notes: {file_name}\n\n{full_note_content}")
        
        # Cleanup partials only on success
        # shutil.rmtree(partials_dir) # Disabled for resilience
        return full_note_content
        
    except Exception as e:
        print(f"[NewsRoom] Error saving final checkpoint for {file_name}: {e}")
        return full_note_content

def main():
    parser = argparse.ArgumentParser(description="News Production Orchestrator (Scale-Ready)")
    parser.add_argument('--inputs', nargs='+', help="Files or Directories to scan")
    parser.add_argument('--urls', nargs='+', help="YouTube URLs to process")
    parser.add_argument('--url-file', help="File containing list of YouTube URLs")
    parser.add_argument('--model', default="default", help="LLM Model to use")
    parser.add_argument('--workers', type=int, default=10, help="Parallel workers (increase for 3000 files)")
    parser.add_argument('--clean', action='store_true', help="Clean ALL temp files (resets progress)")
    args = parser.parse_args()

    install_check()
    prompts = get_prompts(PROMPTS_FILE)
    
    # Setup directories
    if args.clean and os.path.exists(TEMP_DIR):
        shutil.rmtree(TEMP_DIR)
        print("[NewsRoom] Cleaned previous session data.")
    
    os.makedirs(TEMP_DIR, exist_ok=True)
    os.makedirs(NOTES_DIR, exist_ok=True)

    source_files = []

    # 1. Gather Sources (Recursive Scan)
    if args.inputs:
        for item in args.inputs:
            if os.path.isdir(item):
                print(f"[NewsRoom] Scanning directory: {item}")
                valid_extensions = ('.pdf', '.vtt', '.txt', '.md', '.rmd', '.tex', '.py')
                for root, _, files in os.walk(item):
                    for file in files:
                        if file.lower().endswith(valid_extensions):
                            source_files.append(os.path.join(root, file))
            elif os.path.isfile(item):
                source_files.append(item)
            else:
                print(f"[NewsRoom] Warning: Input '{item}' not found.")
        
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

    # Remove duplicates
    source_files = list(set(source_files))
    
    if not source_files:
        print("[NewsRoom] No sources found.")
        sys.exit(1)

    print(f"[NewsRoom] Starting analysis pipeline for {len(source_files)} files.")
    print(f"[NewsRoom] Notes will be saved to: {NOTES_DIR}")
    print(f"[NewsRoom] You can interrupt this script (Ctrl+C) and restart it safely.")

    # 2. Analyze Sources (Parallel & Persistent)
    completed_notes = []
    
    # We use more workers now because we are just waiting on API calls mostly
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
        future_map = {
            executor.submit(analyze_source_persistent, src, prompts['Researcher'], args.model): src 
            for src in source_files
        }
        
        processed_count = 0
        for future in concurrent.futures.as_completed(future_map):
            src = future_map[future]
            processed_count += 1
            try:
                note = future.result()
                if note:
                    completed_notes.append(note)
                
                # Progress bar equivalent
                if processed_count % 10 == 0:
                    print(f"[NewsRoom] Progress: {processed_count}/{len(source_files)} files processed.")
            except Exception as e:
                print(f"[NewsRoom] Critical Error processing {src}: {e}")

    # 3. Final Synthesis
    print(f"[NewsRoom] Compiling {len(completed_notes)} research notes...")
    full_research = "\n\n".join(completed_notes)
    
    # Write the MEGA research file
    with open(RESEARCH_FILE, 'w', encoding='utf-8') as f:
        f.write("# Notas de Investigación Consolidadas\n\n")
        f.write(full_research)
    
    # 4. Write Script
    # SAFETY CHECK: If text is too massive for one prompt, we might need a different strategy.
    # For now, we assume Gemini 1.5 Pro can handle it.
    print("[NewsRoom] Sending to Anchor (Scriptwriter)...")
    
    anchor_prompt = (
        f"{prompts['Anchor']}\n\n"
        f"--- NOTAS DE INVESTIGACIÓN ---\n"
        f"{full_research}\n"
        f"--- FIN DE NOTAS ---\n"
    )

    cmd = ["gemini", "--approval-mode", "yolo", anchor_prompt]
    if args.model and args.model != "default": cmd.extend(["--model", args.model])
    
    try:
        # We redirect stdout to file directly to handle massive outputs better
        with open(OUTPUT_FILE, 'w', encoding='utf-8') as outfile:
            subprocess.run(cmd, stdout=outfile, check=True, text=True)
        print(f"[NewsRoom] SUCCESS! Script saved to: {OUTPUT_FILE}")
    except subprocess.CalledProcessError as e:
        print(f"[NewsRoom] Script generation failed: {e}")

if __name__ == "__main__":
    main()
