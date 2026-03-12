import re
import sys

def extract_text_from_vtt(vtt_filepath):
    with open(vtt_filepath, 'r', encoding='utf-8') as f:
        content = f.read()

    # Remove WEBVTT header and any style/note blocks
    content = re.sub(r'WEBVTT\n(?:Kind:.*\n)?(?:Language:.*\n)?\n', '', content)
    content = re.sub(r'NOTE [^\n]*\n', '', content) # Remove NOTE lines
    content = re.sub(r'STYLE [^\n]*\n[\s\S]*?(?=\n\n\d{2}:\d{2}:\d{2}\.\d{3} -->)', '', content) # Remove style blocks

    # Remove cue identifiers (numbers on their own line)
    content = re.sub(r'^\d+\n', '', content, flags=re.MULTILINE)

    # Remove timestamp lines (e.g., 00:00:00.000 --> 00:00:00.000)
    content = re.sub(r'^\d{2}:\d{2}:\d{2}\.\d{3} --> \d{2}:\d{2}:\d{2}\.\d{3}.*\n', '', content, flags=re.MULTILINE)

    # Remove HTML-like tags (e.g., <c>, </c>, <v.speaker>, etc.) and other VTT specific tags
    content = re.sub(r'<[^>]+>', '', content)

    # Split into lines, strip whitespace, and filter out empty lines
    lines = [line.strip() for line in content.split('\n') if line.strip()]

    # Deduplicate consecutive identical lines
    deduplicated_lines = []
    if lines:
        deduplicated_lines.append(lines[0])
        for i in range(1, len(lines)):
            if lines[i] != lines[i-1]:
                deduplicated_lines.append(lines[i])

    return '\n'.join(deduplicated_lines)

if __name__ == '__main__':
    if len(sys.argv) != 2:
        print("Usage: python extract_text_from_vtt.py <path_to_vtt_file>")
        sys.exit(1)

    vtt_file = sys.argv[1]
    extracted_text = extract_text_from_vtt(vtt_file)
    print(extracted_text)