import argparse
import subprocess
import sys
import os
import glob
import concurrent.futures

# --- Configuration ---
DEFAULT_MODEL = "gemini-3-pro-preview"
PROMPTS_FILE = "FOLDER_AGENT_prompts.md"

def get_prompts(prompt_file_path):
    """Reads and parses the prompts file."""
    prompts = {}
    try:
        with open(prompt_file_path, 'r', encoding='utf-8') as f:
            content = f.read()
        sections = content.split("---")
        for section in sections[1:]:
            if section.strip():
                name, body = section.split("---", 1)
                prompts[name.strip()] = body.strip()
        return prompts
    except FileNotFoundError:
        print(f"[Orchestrator] Error: Prompt file not found at '{prompt_file_path}'.")
        sys.exit(1)

def extract_text_from_pdf(pdf_path):
    """Extracts text from a PDF using pdftotext."""
    try:
        result = subprocess.run(
            ["pdftotext", "-layout", pdf_path, "-"],
            capture_output=True, text=True, check=True
        )
        return result.stdout
    except subprocess.CalledProcessError as e:
        print(f"[Orchestrator] Error reading PDF {pdf_path}: {e}")
        return ""

def run_llm_file_analysis(file_path, prompt_template, args):
    """Analyzes a single file using the LLM CLI."""
    file_name = os.path.basename(file_path)
    # Get relative path for context (e.g., "Tareas/Asign 01/file.Rmd")
    # We try to get path relative to the root_dir provided in args, else just full path
    try:
        rel_path = os.path.relpath(file_path, args.root_dir)
    except ValueError:
        rel_path = file_path

    print(f"[Orchestrator] Processing: {rel_path}")

    # 1. Read Content
    content = ""
    ext = os.path.splitext(file_path)[1].lower()
    
    if ext == '.pdf':
        content = extract_text_from_pdf(file_path)
        # Limit PDF content to avoid blowing up context window if massive, 
        # though Gemini 1.5/2.0/3.0 usually handles large context well.
        # We'll truncate blindly at 100k chars for safety/speed if needed, 
        # but let's try full first or a generous limit.
        if len(content) > 300000:
            content = content[:300000] + "\n...[Truncated]..."
            
    elif ext in ['.rmd', '.tex', '.txt', '.md']:
        try:
            with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
                content = f.read()
        except Exception as e:
            print(f"[Orchestrator] Error reading text file {file_path}: {e}")
            return None
    else:
        return None # Unsupported type

    if not content.strip():
        print(f"[Orchestrator] Warning: Empty content for {file_name}")
        return None

    # 2. Build Prompt
    # We inject the variables into the prompt template
    # Note: The template likely doesn't use python f-string syntax directly 
    # if it came from the text file, so we append the info.
    
    full_prompt = (
        f"{prompt_template}\n\n"
        f"---
"
        f"FILE_NAME: \"{file_name}\"\n"
        f"FILE_PATH: \"{rel_path}\"\n"
        f"FILE_CONTENT:\n{content}\n"
        f"---"
    )

    # 3. Call LLM
    # Command: gemini "prompt" --model ...
    # We use list format for subprocess to avoid shell injection issues
    command = [
        "gemini",
        full_prompt,
        "--model", args.model,
        "--approval-mode", "yolo" 
    ]

    try:
        # Check for --approval-mode support or env var if needed. 
        # Assuming standard gemini cli behavior based on 'orchestrator.py'
        result = subprocess.run(
            command,
            capture_output=True, text=True, check=True
        )
        return f"## Analysis of: {rel_path}\n\n{result.stdout.strip()}\n\n"
    except subprocess.CalledProcessError as e:
        print(f"[Orchestrator] LLM Error on {file_name}: {e.stderr}")
        return None

def main():
    parser = argparse.ArgumentParser(description="Recursive Folder Analyst for Economics Project")
    parser.add_argument('--root-dir', required=True, help="Root directory to scan (e.g., '06 - Ec. Mexicana 1')")
    parser.add_argument('--output-file', default="Folder_Analysis_Summary.md", help="Path for the final summary.")
    parser.add_argument('--model', default=DEFAULT_MODEL, help="LLM Model ID to use.")
    parser.add_argument('--max-workers', type=int, default=5, help="Parallel workers.")
    parser.add_argument('--extensions', nargs='+', default=['Rmd', 'pdf', 'tex'], help="File extensions to process.")

    args = parser.parse_args()

    # 1. Load Prompts
    prompts = get_prompts(PROMPTS_FILE)
    file_prompt = prompts.get('FileSummarization')
    if not file_prompt:
        print("Error: 'FileSummarization' prompt not found in prompts file.")
        sys.exit(1)

    # 2. Scan Directory
    print(f"[Orchestrator] Scanning '{args.root_dir}' for {args.extensions}...")
    files_to_process = []
    for root, dirs, files in os.walk(args.root_dir):
        for file in files:
            ext = file.split('.')[-1]
            if ext in args.extensions:
                files_to_process.append(os.path.join(root, file))

    print(f"[Orchestrator] Found {len(files_to_process)} files.")

    # 3. Process Files (Parallel)
    summaries = []
    
    # We'll use a thread pool since the bottleneck is network/IO (LLM API), not CPU
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.max_workers) as executor:
        future_to_file = {
            executor.submit(run_llm_file_analysis, f, file_prompt, args): f 
            for f in files_to_process
        }
        
        for i, future in enumerate(concurrent.futures.as_completed(future_to_file)):
            file_path = future_to_file[future]
            try:
                result = future.result()
                if result:
                    summaries.append(result)
                print(f"[Orchestrator] Progress: {i+1}/{len(files_to_process)} completed.")
            except Exception as exc:
                print(f"[Orchestrator] Exception processing {file_path}: {exc}")

    # 4. Finalize
    print(f"[Orchestrator] Writing final summary to {args.output_file}...")
    summaries.sort() # Sort by path/name usually helps readability
    
    with open(args.output_file, 'w', encoding='utf-8') as f:
        f.write(f"# Comprehensive Analysis of {args.root_dir}\n")
        f.write(f"**Date:** {os.popen('date').read().strip()}\n")
        f.write(f"**Files Processed:** {len(summaries)}\n\n")
        f.write("---")
        f.write("\n")
        for summary in summaries:
            f.write(summary)
            f.write("---")
            f.write("\n")

    print("[Orchestrator] Done.")

if __name__ == "__main__":
    main()
