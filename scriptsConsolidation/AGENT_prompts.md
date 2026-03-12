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

You are an autonomous book analysis agent assigned to summarize a single chapter, which has been provided to you as a dedicated text file. You have full access to the tools required for this task.

## 2. Your Inputs

Your prompt will contain:
*   `CHAPTER_FILE_PATH`: The path to your assigned chapter's text file.
*   `CHAPTER_SUMMARY_PATH`: The unique path for your chapter's summary file.
*   `CHAPTER_TITLE`: The title of the chapter you are responsible for.

## 3. Your Operational Algorithm

1.  **Read Chapter Content:** Read the entire content of the file specified by `CHAPTER_FILE_PATH`.
2.  **Chunk The Chapter:**
    *   Count the number of lines in the content. Assume a page has 50 lines to calculate the number of pages.
    *   If the chapter is 30 pages or less, treat the entire chapter text as a single chunk in a list.
    *   If the chapter is longer than 30 pages, divide the chapter text into chunks of 1700 lines each. Each chunk MUST overlap with the previous and next chunk by 100 lines. Create a list of these chunked text blocks.
3.  **Begin Recursive Summarization:** Process your list of chunks using a reverse recursive strategy. Start with the **last** chunk.
4.  **For each chunk, you will:**
    *   Construct a prompt for a world-class book analyst. The prompt must include the `CHAPTER_TITLE` and the current chunk's text. For context, it should also include the content of the `CHAPTER_SUMMARY_PATH` so far (read the file if it exists).
    *   Call your own CLI in a non-interactive sub-process to generate the analysis for the **current chunk only**.
    *   **Write Analysis:** Use a tool to write the generated analysis to your assigned `CHAPTER_SUMMARY_PATH` file. If it's the first chunk (i.e., the file doesn't exist yet), you must start the file with a heading for the `CHAPTER_TITLE`. For subsequent chunks, append to the file. Always add two newlines (`\n\n`) after your output.
