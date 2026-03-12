import re
import os

INPUT_FILE = "Comprehensive_Project_Analysis_Full.md"
OUTPUT_FILE = "Consolidated_Study_Guide.md"

def clean_text(text):
    # Remove the specific MCP error noise
    text = text.replace("MCP server 'github' requires authentication using: /mcp auth github", "")
    return text.strip()

def categorize_entry(filename, content):
    filename_lower = filename.lower()
    content_lower = content.lower()
    
    if "examen/ensayo" in filename_lower or "trabajo final" in content_lower:
        return "Final Project (Ensayo)"
    if "tareas/" in filename_lower or "asign" in filename_lower or "actividad" in filename_lower:
        return "Assignments & Coursework"
    if "b-1" in filename_lower or "c-1" in filename_lower or "pib" in filename_lower or "indexes" in filename_lower or "trade" in filename_lower:
        return "Economic Data & Statistics"
    if "material/" in filename_lower or ".pdf" in filename_lower:
        # Fallback for PDFs in Material that didn't match above
        return "Core Readings & Theory"
    
    return "Other Resources"

def parse_and_group(file_path):
    with open(file_path, 'r', encoding='utf-8') as f:
        data = f.read()

    # Split by the separator used in the orchestrator
    # The orchestrator uses "---" but also "## Analysis of:"
    # We will split by "## Analysis of:" to get entries
    
    # First, split the header from the body
    parts = data.split("## Analysis of: ")
    
    header = parts[0] # Keep the original header info if needed
    entries = parts[1:]
    
    grouped_data = {
        "Final Project (Ensayo)": [],
        "Assignments & Coursework": [],
        "Economic Data & Statistics": [],
        "Core Readings & Theory": [],
        "Other Resources": []
    }

    for entry in entries:
        # Extract filename (first line)
        lines = entry.split('\n', 1)
        filename = lines[0].strip()
        body = lines[1] if len(lines) > 1 else ""
        
        # Clean body
        clean_body = clean_text(body)
        
        # Categorize
        category = categorize_entry(filename, clean_body)
        
        # Store
        if category in grouped_data:
            grouped_data[category].append((filename, clean_body))
        else:
            grouped_data["Other Resources"].append((filename, clean_body))

    return grouped_data

def write_consolidated_report(grouped_data, output_path):
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write("# Consolidated Study Guide: Economía Mexicana 1\n\n")
        f.write("This document organizes the analyzed files into thematic sections for easier study.\n\n")
        
        # Define specific order
        order = [
            "Final Project (Ensayo)",
            "Economic Data & Statistics",
            "Assignments & Coursework",
            "Core Readings & Theory",
            "Other Resources"
        ]
        
        for category in order:
            items = grouped_data.get(category, [])
            if not items:
                continue
                
            f.write(f"## {category}\n")
            f.write("-" * len(category) + "\n\n")
            
            for filename, content in items:
                # Add a smaller header for the file
                f.write(f"### File: `{filename}`\n")
                # The content often has its own ### header, so we adjust level if needed, 
                # or just print it. The previous script output Markdown.
                f.write(content)
                f.write("\n\n---\n\n")

if __name__ == "__main__":
    if not os.path.exists(INPUT_FILE):
        print(f"Error: {INPUT_FILE} not found.")
    else:
        groups = parse_and_group(INPUT_FILE)
        write_consolidated_report(groups, OUTPUT_FILE)
        print(f"Successfully created {OUTPUT_FILE}")
