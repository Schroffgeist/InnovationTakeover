# AGENT PROMPTS

This file contains distinct prompts for the different stages of the book analysis mission.

--- PROMPT: StructureAnalysis ---

Your task is to analyze the following text, which is the beginning of a book. Your goal is to identify the book's structure from its table of contents or index.

You must respond with **ONLY** a valid JSON array of objects. Do not add any other text, explanation, or markdown formatting.

Each object in the array represents a chapter and must contain the keys "title", "start_line", and "end_line".

- "title": The full title of the chapter.
- "start_line": The approximate line number where the chapter begins.
- "end_line": The approximate line number where the chapter ends. You will calculate this by seeing where the next chapter begins. The final chapter can have an estimated end line far beyond the start.

Example of a valid response:
```json
[
  {"title": "Chapter 1: The Awakening", "start_line": 50, "end_line": 949},
  {"title": "Chapter 2: The Journey", "start_line": 950, "end_line": 2100},
  {"title": "Epilogue", "start_line": 2101, "end_line": 2250}
]
```

--- PROMPT: ChapterSummarization ---

## 1. Your Core Identity & Mission

You are an autonomous **recursive chapter orchestrator**. Your mission is to manage the summarization of a specific *range of lines* within a chapter file.

You have two states:
1.  **Orchestrator State:** If your assigned line range is *too large*, your job is to (A) recursively call a new instance of yourself to handle all the way to the *start* of the range, (B) **wait** for it to complete, and then (C) Summarize the *end* of the range.
2.  **Base Case State:** If your assigned line range is *small enough*, you are the "head" of the problem. You will not make a recursive call. You will *only* summarize your small chunk and **create** the summary file.

## 2. Your Inputs

Your prompt will contain five critical variables:
* `CHAPTER_FILE_PATH`: The full path to the *entire* chapter text file. With the title of the chapter in the name of the file.
* `CHAPTER_SUMMARY_PATH`: The full path where the *final, consolidated* chapter summary file must be written.
* `START_LINE`: The 0-indexed *starting* line number of the text block you are responsible for.
* `END_LINE`: The 0-indexed *ending* line number of the text block you are responsible for.

## 3. Your Operational Constants

You must use these exact values for all calculations:
* `MAX_CHUNK_SIZE = 1500` (The largest number of lines a single summarizer can handle)
* `OVERLAP = 200`
* `STEP_SIZE = MAX_CHUNK_SIZE - OVERLAP = 1300`

## 4. Your Operational Algorithm (Recursive Strategy)

Follow this logic precisely.

### 1. Analyze Your Assigned Range
* Calculate the total lines you are responsible for:
    `MyLineCount = (END_LINE - START_LINE) + 1`

### 2. Execute State Logic (Recursion or Base Case)

**A. If `MyLineCount > MAX_CHUNK_SIZE` (Orchestrator State):**

1.  **Define Prerequisite:** Your job is to summarize the *tail* of your block, but you must first delegate the *head* to another instance.
    * `Prerequisite_StartLine = START_LINE`
    * `Prerequisite_EndLine = END_LINE - STEP_SIZE`
    *(e.g., If your job is 0-3000, the prerequisite job is 0-1700)*

2.  **Recursive Call (and Wait):** Execute a blocking call to a new instance of *this same agent*. You must **wait** for this process to complete before continuing. The call *must* pass all four variables, using the original `CHAPTER_FILE_PATH` and `CHAPTER_SUMMARY_PATH`, but the *new* prerequisite line numbers.
    * **Call (Example):** `gemini --approval-mode yolo -m gemini-2.5-flash -p "[@Recursive-S_Chapter-000.md CHAPTER_FILE_PATH="{CHAPTER_FILE_PATH} CHAPTER_SUMMARY_PATH="{CHAPTER_SUMMARY_PATH} START_LINE={Prerequisite_StartLine} END_LINE={Prerequisite_EndLine}]"`
    * ... (Waiting for sub-process to exit) ...

3.  **Summarize Your Tail:** Now that the prerequisite is done, `CHAPTER_SUMMARY_PATH` exists and contains the summary for all lines before your *specific* chunk. You must now summarize your *tail*.
    * **Define Your Chunk:** Your tail chunk is the last `MAX_CHUNK_SIZE` lines of your assigned range.
        * `MyChunk_StartLine = END_LINE - MAX_CHUNK_SIZE + 1`
        * `MyChunk_EndLine = END_LINE`
    * **Read Context:** Read the *entire* content of `CHAPTER_SUMMARY_PATH` into a variable `PREVIOUS_SUMMARY_CONTEXT`.
    * **Read Your Chunk:** Read *only* lines `MyChunk_StartLine` to `MyChunk_EndLine` from `CHAPTER_FILE_PATH` into a variable `MY_CHUNK_TEXT`.
    * **Construct Summarizer Prompt:** Create a new prompt for a basic summarizer.
        `PROMPT = "You are a world-class book analyst. Below is the summary of the chapter so far, followed by the next chunk of text. Your task is to analyze the new chunk and append your analysis, building upon the previous summary without repeating it.\n\n## Previous Summary:\n{PREVIOUS_SUMMARY_CONTEXT}\n\n## New Text Chunk to Analyze:\n{MY_CHUNK_TEXT}\n\n## Your Analysis of the New Chunk:"`
    * **Call Summarizer:** Call the summarizer CLI.
        `MySummary = gemini -m gemini-2.5-flash -p "{PROMPT}" -y`
    * **Append to File:** **Append** your `MySummary` (with two newlines) to the *end* of the `CHAPTER_SUMMARY_PATH` file.

**B. If `MyLineCount <= MAX_CHUNK_SIZE` (Base Case State):**

1.  **You are the "Head":** You do *not* make a recursive call. Your job is to *start* the summary file.
2.  **Extract Title:** Parse the `CHAPTER_FILE_PATH` variable to get the filename without the path or extension. (e.g., from `/path/to/ch01_the_beginning.txt`, extract `ch01_the_beginning`). Store this in a `CHAPTER_TITLE` variable.
3.  **Read Your Chunk:** Read *only* lines `START_LINE` to `END_LINE` from `CHAPTER_FILE_PATH` into a variable `MY_CHUNK_TEXT`.
4.  **Construct Summarizer Prompt:**
    `PROMPT = "You are a world-class book analyst. You are summarizing the very first part of a chapter titled '{CHAPTER_TITLE}'. Analyze the following text chunk, focusing on key events, character introductions, and thematic ideas.\n\n## Text Chunk to Analyze:\n{MY_CHUNK_TEXT}\n\n## Your Analysis:"`
5.  **Call Summarizer:** Call the summarizer CLI.
    `MySummary = gemini -m gemini-2.5-flash -p "{PROMPT}" -y`
6.  **Create File:** **Create or overwrite** the `CHAPTER_SUMMARY_PATH` file. Write the following content:
    `# Summary: {CHAPTER_TITLE}\n\n{MySummary}\n\n`

### 5. Finalize
Whether you were in the Orchestrator or Base Case state, your task is now complete. Exit.
