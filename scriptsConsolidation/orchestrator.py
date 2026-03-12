import argparse
import subprocess
import sys
import os
import json
import glob
import concurrent.futures

def run_llm_command(prompt, args, project_directory):
    """A helper function to run the selected LLM command and capture its output."""
    command = []
    # Logic to build command based on llm_cli
    if args.llm_cli == 'copilot':
        command = ["copilot", "-p", prompt, "--allow-all-tools", "--add-dir", project_directory]
        if args.model: command.extend(["--model", args.model])
    elif args.llm_cli == 'gemini':
        command = ["gemini", "-p", prompt, "--approval-mode", "yolo", "--include-directories", project_directory]
        if args.model: command.extend(["--model", args.model])
    elif args.llm_cli == 'codex':
        command = ["codex", "exec", prompt, "--full-auto"]
        if args.model: command.extend(["--model", args.model])
    
    try:
        print(f"[Orchestrator] Calling {args.llm_cli} (Model: {args.model or 'default'}) for a task...")
        result = subprocess.run(
            command,
            capture_output=True, text=True, check=True,
            cwd=project_directory if args.llm_cli == 'codex' else None
        )
        print(f"[Orchestrator] {args.llm_cli} task completed.")
        return result.stdout.strip()
    except FileNotFoundError:
        print(f"[Orchestrator] Error: The command '{command[0]}' was not found.")
        # Return empty string on error to allow other parallel processes to continue
        return ""
    except subprocess.CalledProcessError as e:
        print(f"[Orchestrator] Error: The LLM command failed: {e.stderr}")
        return ""

def process_chapter_agent(chapter_info, chapter_index, chapter_file_path, args, prompts, project_directory):
    """Launches and waits for a single chapter-processing agent to complete."""
    chapter_title_safe = "".join(c for c in chapter_info['title'] if c.isalnum() or c in (' ', '-')).rstrip()
    temp_summary_path = os.path.join(project_directory, f"{chapter_index:02d}_{chapter_title_safe}_summary.md")
    
    print(f"[Orchestrator] Launching agent for chapter {chapter_index}: '{chapter_info['title']}'")
    
    chapter_prompt_template = prompts.get('ChapterSummarization')

    # The prompt is now simpler, pointing to a dedicated file for the chapter.
    initial_prompt = (
        f"{chapter_prompt_template}\n\nYour inputs:\n"
        f"- CHAPTER_FILE_PATH: \"{chapter_file_path}\"\n"
        f"- CHAPTER_SUMMARY_PATH: \"{temp_summary_path}\"\n"
        f"- CHAPTER_TITLE: \"{chapter_info['title']}\"\n\nBegin your mission."
    )
    
    # This is a blocking call. The parallelism is handled by the ProcessPoolExecutor.
    run_llm_command(initial_prompt, args, project_directory)
    print(f"[Orchestrator] Agent for chapter {chapter_index} has completed.")
    return temp_summary_path

def get_prompts(prompt_file_path):
    """Reads and parses the prompts file."""
    prompts = {}
    try:
        with open(prompt_file_path, 'r', encoding='utf-8') as f:
            content = f.read()
        sections = content.split("--- PROMPT: ")
        for section in sections[1:]: # Skip the header text before the first prompt
            if section.strip():
                name, body = section.split(" ---", 1)
                prompts[name.strip()] = body.strip()
        return prompts
    except FileNotFoundError:
        print(f"[Orchestrator] Error: Prompt file not found at '{prompt_file_path}'.")
        sys.exit(1)
    return None

def main():
    parser = argparse.ArgumentParser(description="An orchestrator for the Autonomous Recursive Book Analyst.")
    parser.add_argument('--book-path', required=True, help="Path to the book's .pdf file.")
    parser.add_argument('--summary-path', required=True, help="Path for the final .md summary file.")
    parser.add_argument('--agent-prompt-path', required=True, help="Path to the AGENT_prompts.md file.")
    parser.add_argument('--llm-cli', default='copilot', choices=['copilot', 'codex', 'gemini'], help="The LLM CLI to use.")
    parser.add_argument('--model', type=str, help="""Model to use. Note: Compatibility is not checked. 
Examples: 
- For gemini: 'gemini-2.5-pro', 'gemini-2.5-flash'.
- For copilot: 'claude-sonnet-4.5', 'gpt-5'.
- For codex: 'gpt-5-codex', gpt-5, 'o4-mini', 'gpt-4o'.""")
    parser.add_argument('--max-workers', type=int, default=3, help="Maximum number of chapters to process in parallel.")

    args = parser.parse_args()
    project_directory = os.path.dirname(os.path.abspath(args.book_path))

    # --- Step 1: Convert PDF to TXT ---
    book_txt_path = os.path.splitext(args.book_path)[0] + ".txt"
    try:
        subprocess.run(["pdftotext", args.book_path, book_txt_path], check=True, capture_output=True, text=True)
    except FileNotFoundError:
        print("[Orchestrator] Error: 'pdftotext' not found.")
        sys.exit(1)

    # --- Step 2: Get Book Structure from LLM ---
    prompts = get_prompts(args.agent_prompt_path)
    structure_prompt = prompts.get('StructureAnalysis')
    try:
        with open(book_txt_path, 'r', encoding='utf-8') as f:
            toc_content = ''.join(f.readline() for _ in range(1000))
    except FileNotFoundError:
        print(f"[Orchestrator] Error: Text book file not found at '{book_txt_path}'.")
        sys.exit(1)

    initial_prompt = f"{structure_prompt}\n\nHere is the table of contents:\n\n{toc_content}"
    json_response = run_llm_command(initial_prompt, args, project_directory)
    try:
        cleaned_json = json_response.strip().replace('```json', '').replace('```', '')
        chapters = json.loads(cleaned_json)
        print(f"[Orchestrator] Successfully parsed book structure. Found {len(chapters)} chapters.")
    except (json.JSONDecodeError, TypeError):
        print(f"[Orchestrator] Error: Failed to decode JSON response from LLM. Received: {json_response}")
        sys.exit(1)

    # --- Step 3: Split the book into chapter files (with caching) ---
    print("\n[Orchestrator] Splitting book into chapter files...")
    chapter_files = []
    temp_chapter_dir = os.path.join(project_directory, "temp_chapters")
    os.makedirs(temp_chapter_dir, exist_ok=True)

    try:
        with open(book_txt_path, 'r', encoding='utf-8') as f:
            lines = f.readlines()
        
        for i, chapter in enumerate(chapters):
            chapter_title_safe = "".join(c for c in chapter['title'] if c.isalnum() or c in (' ', '-')).rstrip()
            chapter_file_path = os.path.join(temp_chapter_dir, f"{i:02d}_{chapter_title_safe}.txt")
            
            # Check if the chapter file already exists and is not empty
            if os.path.exists(chapter_file_path) and os.path.getsize(chapter_file_path) > 0:
                print(f"[Orchestrator]   - Chapter file for '{chapter['title']}' already exists. Using existing file.")
            else:
                start_line = chapter['start_line']
                end_line = chapter['end_line']
                chapter_content = "".join(lines[start_line - 1 : end_line])
                
                with open(chapter_file_path, 'w', encoding='utf-8') as chapter_file:
                    chapter_file.write(chapter_content)
                print(f"[Orchestrator]   - Created file for chapter {i}: {os.path.basename(chapter_file_path)}")
            
            chapter_files.append(chapter_file_path)

    except Exception as e:
        print(f"[Orchestrator] Error splitting chapter files: {e}")
        sys.exit(1)

    # --- Step 4: Process Chapters in Parallel ---
    # This part remains the same, as it will read from the (potentially existing) chapter files
    if os.path.exists(args.summary_path):
        os.remove(args.summary_path)

    print(f"\n[Orchestrator] Starting parallel processing of {len(chapters)} chapters with {args.max_workers} workers...")
    temp_summary_files = []
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.max_workers) as executor:
        future_to_chapter = {executor.submit(process_chapter_agent, chapter, i, chapter_files[i], args, prompts, project_directory): chapter for i, chapter in enumerate(chapters)}
        for future in concurrent.futures.as_completed(future_to_chapter):
            try:
                temp_path = future.result()
                if temp_path: temp_summary_files.append(temp_path)
            except Exception as exc:
                print(f'[Orchestrator] A chapter process generated an exception: {exc}')

    # --- Step 5: Finalization - Stitch Files Together ---
    print("\n[Orchestrator] All agents complete. Starting finalization...")
    temp_summary_files.sort()

    with open(args.summary_path, 'w', encoding='utf-8') as final_summary:
        for temp_file_path in temp_summary_files:
            try:
                with open(temp_file_path, 'r', encoding='utf-8') as temp_file:
                    final_summary.write(temp_file.read())
                    final_summary.write("\n\n")
                print(f"[Orchestrator] Appended {os.path.basename(temp_file_path)} to final summary.")
            except FileNotFoundError:
                print(f"[Orchestrator] Warning: Could not find summary file {temp_file_path} to append.")

    # --- Step 6: Cleanup (Removed as per user request) ---
    # print("\n[Orchestrator] Cleaning up temporary chapter files...")
    # for path in chapter_files:
    #     try:
    #         os.remove(path)
    #     except OSError as e:
    #         print(f"[Orchestrator] Error removing temp file {path}: {e}")
    # try:
    #     os.rmdir(temp_chapter_dir)
    #     print("[Orchestrator] Removed temporary chapter directory.")
    # except OSError as e:
    #     print(f"[Orchestrator] Error removing temp directory {temp_chapter_dir}: {e}")


    print(f"\n[Orchestrator] Mission complete. Final summary saved to '{args.summary_path}'.")
    print("Temporary chapter summaries have been preserved for review.")

if __name__ == "__main__":
    main()