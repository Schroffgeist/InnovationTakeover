#!/usr/bin/env python3
import os
import sys
import argparse
import subprocess
import glob
import re
import concurrent.futures
import shutil

# --- Configuration ---
PROMPTS_FILE = "NEWS_PROMPTS.md"
TEMP_DIR = "news_temp"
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

def clean_vtt_content(content):
    """Cleans VTT content for analysis (removes timestamps/metadata)."""
    lines = content.splitlines()
    cleaned = []
    seen = set()
    
    # Regex to filter
    timestamp_pat = re.compile(r'^\d{2}:\d{2}:\d{2}\.\d{3} --> \d{2}:\d{2}:\d{2}\.\d{3}')
    meta_pat = re.compile(r'^(WEBVTT|NOTE|Kind:|Language:|\s*\[.*\]|\s*\(.*\)|\s*<v .*?>.*</v>)$')

    for line in lines:
        line = line.strip()
        if not line or timestamp_pat.match(line) or meta_pat.match(line):
            continue
        line = re.sub(r'<[^>]*>', '', line) # HTML tags
        line = line.replace('&gt;&gt;', '')
        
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
            # Assume plain text for everything else (md, txt, py, tex, rmd)
            with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
                return f.read()
    except Exception as e:
        print(f"[NewsRoom] Error reading {file_path}: {e}")
        return None

def download_video_subs(url, output_dir):
    """Downloads subtitles for a video."""
    print(f"[NewsRoom] Downloading subs for: {url}")
    cmd = [
        "yt-dlp",
        "--skip-download",
        "--write-auto-sub",
        "--sub-lang", "es,en",
        "--output", f"{output_dir}/%(title)s.%(ext)s",
        url
    ]
    try:
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
        files = glob.glob(os.path.join(output_dir, "*.vtt"))
        if files:
            return max(files, key=os.path.getctime)
    except subprocess.CalledProcessError:
        print(f"[NewsRoom] Failed to download subs for {url}")
    return None

def chunk_text(text, chunk_size, overlap):
    """Splits text into overlapping chunks."""
    if len(text) <= chunk_size:
        return [text]
    
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunks.append(text[start:end])
        start += (chunk_size - overlap)
    return chunks

def analyze_source(file_path, prompt_template, model):
    """Sends source text to LLM for research notes (with chunking)."""
    full_text = extract_text(file_path)
    if not full_text: return None
    
    file_name = os.path.basename(file_path)
    chunks = chunk_text(full_text, CHUNK_SIZE, CHUNK_OVERLAP)
    
    notes = []
    
    for i, chunk in enumerate(chunks):
        print(f"[NewsRoom] Analyzing {file_name} (Part {i+1}/{len(chunks)})...")
        
        chunk_prompt = (
            f"{prompt_template}\n\n"
            f"--- DOCUMENT CONTENT ({file_name}, PART {i+1}/{len(chunks)}) ---\n"
            f"{chunk}\n"
            f"--- END DOCUMENT PART ---\n"
        )
        
        cmd = ["gemini", "--approval-mode", "yolo", chunk_prompt]
        if model: cmd.extend(["--model", model])
        
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, check=True)
            notes.append(res.stdout)
        except Exception as e:
            print(f"[NewsRoom] Analysis failed for {file_name} Part {i+1}: {e}")

    return "\n\n".join(notes)

def main():
    parser = argparse.ArgumentParser(description="News Production Orchestrator")
    parser.add_argument('--inputs', nargs='+', help="Files to analyze (PDF, TXT, etc)")
    parser.add_argument('--urls', nargs='+', help="YouTube URLs to process")
    parser.add_argument('--url-file', help="File containing list of YouTube URLs")
    parser.add_argument('--model', default="default", help="LLM Model to use")
    parser.add_argument('--clean', action='store_true', help="Clean temp files after run")
    args = parser.parse_args()

    install_check()
    prompts = get_prompts(PROMPTS_FILE)
    
    os.makedirs(TEMP_DIR, exist_ok=True)
    source_files = []

    # 1. Gather Sources
    if args.inputs:
        for item in args.inputs:
            if os.path.isdir(item):
                print(f"[NewsRoom] Scanning directory: {item}")
                # Common research file extensions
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
        with concurrent.futures.ThreadPoolExecutor() as executor:
            futures = [executor.submit(download_video_subs, url, TEMP_DIR) for url in args.urls]
            for f in concurrent.futures.as_completed(futures):
                if f.result(): source_files.append(f.result())

    if not source_files:
        print("[NewsRoom] No sources found. Provide --inputs, --urls, or --url-file.")
        sys.exit(1)

    print(f"[NewsRoom] Processing {len(source_files)} sources...")

    # 2. Analyze Sources (The "Reporter" Phase)
    research_notes = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
        future_map = {
            executor.submit(analyze_source, src, prompts['Researcher'], args.model): src 
            for src in source_files
        }
        
        for future in concurrent.futures.as_completed(future_map):
            note = future.result()
            if note:
                research_notes.append(note)
    
    # Save Research Notes
    full_research = "\n\n".join(research_notes)
    with open(RESEARCH_FILE, 'w', encoding='utf-8') as f:
        f.write("# Notas de Investigación Consolidadas\n\n")
        f.write(full_research)
    print(f"[NewsRoom] Research phase complete. Notes saved to {RESEARCH_FILE}.")

    # 3. Write Script (The "Anchor" Phase)
    print("[NewsRoom] Writing final script...")
    
    anchor_prompt = (
        f"{prompts['Anchor']}\n\n"
        f"--- NOTAS DE INVESTIGACIÓN ---\n"
        f"{full_research}\n"
        f"--- FIN DE NOTAS ---\n"
    )

    cmd = ["gemini", "--approval-mode", "yolo", anchor_prompt]
    if args.model: cmd.extend(["--model", args.model])
    
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, check=True)
        with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
            f.write(res.stdout)
        print(f"[NewsRoom] SUCCESS! Script saved to: {OUTPUT_FILE}")
    except Exception as e:
        print(f"[NewsRoom] Script generation failed: {e}")

    # Cleanup
    if args.clean:
        shutil.rmtree(TEMP_DIR)

if __name__ == "__main__":
    main()