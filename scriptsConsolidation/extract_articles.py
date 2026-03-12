#!/usr/bin/env python3
import re
from bs4 import BeautifulSoup
from datetime import datetime
import json

def extract_articles_from_period(html_file, start_month=7, end_month=10, year=2025):
    """Extract articles from July to October 2025"""
    
    with open(html_file, 'r', encoding='utf-8') as f:
        content = f.read()
    
    soup = BeautifulSoup(content, 'html.parser')
    articles = []
    
    # Find all article containers
    article_containers = soup.find_all('div', class_='nota-txt')
    
    month_names = {
        'enero': 1, 'febrero': 2, 'marzo': 3, 'abril': 4, 'mayo': 5, 'junio': 6,
        'julio': 7, 'agosto': 8, 'septiembre': 9, 'octubre': 10, 'noviembre': 11, 'diciembre': 12
    }
    
    for container in article_containers:
        try:
            # Extract title and URL
            title_elem = container.find('h3', class_='nota-titulo')
            if not title_elem:
                continue
                
            link_elem = title_elem.find('a')
            if not link_elem:
                continue
                
            title = link_elem.get_text(strip=True)
            url = link_elem.get('href')
            
            # Extract date
            date_elem = container.find('span', class_='nota-fecha')
            if not date_elem:
                continue
                
            date_text = date_elem.get_text(strip=True)
            
            # Parse date - format: "Domingo 5 de octubre 2025 a las 8:24"
            date_match = re.search(r'(\d+)\s+de\s+(\w+)\s+(\d{4})', date_text)
            if not date_match:
                continue
                
            day = int(date_match.group(1))
            month_name = date_match.group(2)
            year_parsed = int(date_match.group(3))
            
            if month_name not in month_names:
                continue
                
            month = month_names[month_name]
            
            # Check if date is in our target period
            if year_parsed == year and start_month <= month <= end_month:
                # Extract description
                desc_elem = container.find('div', class_='nota-descripcion')
                description = desc_elem.get_text(strip=True) if desc_elem else ""
                
                article = {
                    'title': title,
                    'url': url,
                    'date': f"{year_parsed}-{month:02d}-{day:02d}",
                    'date_text': date_text,
                    'description': description
                }
                articles.append(article)
                
        except Exception as e:
            print(f"Error processing article: {e}")
            continue
    
    # Sort by date (newest first)
    articles.sort(key=lambda x: x['date'], reverse=True)
    return articles

def save_articles(articles, output_file):
    """Save articles to JSON file"""
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(articles, f, ensure_ascii=False, indent=2)

def create_markdown_report(articles, output_file):
    """Create a markdown report of the articles"""
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write("# Artículos de Alfredo Jalife-Rahme (Julio - Octubre 2025)\n\n")
        f.write(f"Total de artículos encontrados: {len(articles)}\n\n")
        
        current_month = None
        for article in articles:
            article_date = datetime.strptime(article['date'], '%Y-%m-%d')
            month_year = article_date.strftime('%B %Y')
            
            if current_month != month_year:
                current_month = month_year
                f.write(f"## {month_year.title()}\n\n")
            
            f.write(f"### {article['title']}\n")
            f.write(f"**Fecha:** {article['date_text']}\n\n")
            f.write(f"**URL:** {article['url']}\n\n")
            if article['description']:
                f.write(f"**Descripción:** {article['description']}\n\n")
            f.write("---\n\n")

if __name__ == "__main__":
    articles = extract_articles_from_period('author_page.html')
    
    print(f"Found {len(articles)} articles from July to October 2025")
    
    # Save to JSON
    save_articles(articles, 'jalife_articles_jul_oct_2025.json')
    
    # Create markdown report
    create_markdown_report(articles, 'jalife_articles_jul_oct_2025.md')
    
    # Print summary
    print("\nArticles by month:")
    month_counts = {}
    for article in articles:
        month = article['date'][:7]  # YYYY-MM format
        month_counts[month] = month_counts.get(month, 0) + 1
    
    for month, count in sorted(month_counts.items()):
        print(f"  {month}: {count} articles")
    
    print(f"\nFiles created:")
    print(f"  - jalife_articles_jul_oct_2025.json")
    print(f"  - jalife_articles_jul_oct_2025.md")