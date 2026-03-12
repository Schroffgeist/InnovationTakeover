#!/usr/bin/env python3
import os
import re
import json
import time
import argparse
import requests
from bs4 import BeautifulSoup
from datetime import datetime
from urllib.parse import urljoin

class JalifeScraper:
    def __init__(self, year, start_month, end_month, output_dir="articles_content"):
        self.year = year
        self.start_month = start_month
        self.end_month = end_month
        self.output_dir = output_dir
        self.base_url = "https://www.jornada.com.mx/autores/Alfredo%20Jalife-Rahme"
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }
        self.month_names = {
            'enero': 1, 'febrero': 2, 'marzo': 3, 'abril': 4, 'mayo': 5, 'junio': 6,
            'julio': 7, 'agosto': 8, 'septiembre': 9, 'octubre': 10, 'noviembre': 11, 'diciembre': 12
        }
        os.makedirs(self.output_dir, exist_ok=True)

    def clean_text(self, text):
        if not text: return ""
        return re.sub(r'\s+', ' ', text.strip())

    def parse_date(self, date_text):
        # Format: "Domingo 5 de octubre 2025 a las 8:24"
        match = re.search(r'(\d+)\s+de\s+(\w+)\s+(\d{4})', date_text)
        if match:
            day = int(match.group(1))
            month_name = match.group(2).lower()
            year = int(match.group(3))
            month = self.month_names.get(month_name)
            if month:
                return year, month, day
        return None

    def get_article_links(self):
        print(f"Searching for articles in {self.year} from month {self.start_month} to {self.end_month}...")
        articles = []
        current_url = self.base_url
        page_count = 1
        
        while current_url:
            print(f"Fetching author page {page_count}: {current_url}")
            response = requests.get(current_url, headers=self.headers)
            response.raise_for_status()
            soup = BeautifulSoup(response.content, 'html.parser')
            
            containers = soup.find_all('div', class_='nota-txt')
            if not containers:
                print("No more articles found on this page.")
                break
                
            reached_end_of_range = False
            for container in containers:
                title_elem = container.find('h3', class_='nota-titulo')
                link_elem = title_elem.find('a') if title_elem else None
                date_elem = container.find('span', class_='nota-fecha')
                
                if not (title_elem and link_elem and date_elem):
                    continue
                    
                title = link_elem.get_text(strip=True)
                url = urljoin(self.base_url, link_elem.get('href'))
                date_text = date_elem.get_text(strip=True)
                
                date_info = self.parse_date(date_text)
                if not date_info:
                    continue
                    
                y, m, d = date_info
                
                # Check if we are still within or ahead of the range
                if y > self.year or (y == self.year and m > self.end_month):
                    continue # Ahead of range, keep looking
                    
                if y < self.year or (y == self.year and m < self.start_month):
                    reached_end_of_range = True
                    break # Behind range, stop looking
                
                if y == self.year and self.start_month <= m <= self.end_month:
                    desc_elem = container.find('div', class_='nota-descripcion')
                    articles.append({
                        'title': title,
                        'url': url,
                        'date': f"{y}-{m:02d}-{d:02d}",
                        'date_text': date_text,
                        'description': desc_elem.get_text(strip=True) if desc_elem else ""
                    })

            if reached_end_of_range:
                break
            
            # Find pagination link
            # Look for a link containing "Siguiente" or similar
            next_link = soup.find('a', string=re.compile(r'Siguiente|Next', re.I))
            if not next_link:
                # Try to find link with specific class or pattern
                next_link = soup.find('a', class_='siguiente')
            
            if next_link and next_link.get('href'):
                current_url = urljoin(self.base_url, next_link.get('href'))
                page_count += 1
            else:
                break
                
        return sorted(articles, key=lambda x: x['date'], reverse=True)

    def fetch_full_content(self, url):
        try:
            response = requests.get(url, headers=self.headers, timeout=30)
            response.raise_for_status()
            soup = BeautifulSoup(response.content, 'html.parser')
            
            content_selectors = ['div.noticia-contenido', 'div.nota-contenido', 'div.contenido-nota', 'div.texto-nota', 'article.nota']
            article_content = None
            for selector in content_selectors:
                article_content = soup.select_one(selector)
                if article_content: break
            
            if not article_content:
                main_content = soup.find('main') or soup.find('div', class_=re.compile(r'content|main|nota'))
                if main_content: article_content = main_content
            
            if not article_content: return None
            
            for script in article_content(["script", "style", "nav", "header", "footer"]):
                script.decompose()
            
            return self.clean_text(article_content.get_text())
        except Exception as e:
            print(f"Error fetching content for {url}: {e}")
            return None

    def run(self):
        articles = self.get_article_links()
        print(f"Found {len(articles)} articles in the target range.")
        
        results = []
        for i, article in enumerate(articles, 1):
            print(f"[{i}/{len(articles)}] Fetching: {article['title']} ({article['date']})")
            content = self.fetch_full_content(article['url'])
            
            if content:
                article['full_content'] = content
                article['word_count'] = len(content.split())
                
                filename = os.path.join(self.output_dir, f"article_{article['date']}_{i:02d}.txt")
                with open(filename, 'w', encoding='utf-8') as f:
                    f.write(f"Title: {article['title']}\n")
                    f.write(f"Date: {article['date_text']}\n")
                    f.write(f"URL: {article['url']}\n")
                    f.write("="*80 + "\n\n")
                    f.write(content)
                print(f"  ✓ Saved ({article['word_count']} words)")
            else:
                print(f"  ✗ Failed to fetch content")
            
            results.append(article)
            time.sleep(1) # Be respectful

        # Save metadata
        output_prefix = f"jalife_articles_{self.year}_{self.start_month}_{self.end_month}"
        with open(f"{output_prefix}.json", 'w', encoding='utf-8') as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
            
        print(f"\nDone! Results saved in {output_prefix}.json and {self.output_dir}/")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Automated scraper for Alfredo Jalife-Rahme articles.")
    parser.add_argument("--year", type=int, default=2025, help="Target year")
    parser.add_argument("--start-month", type=int, default=7, help="Starting month (1-12)")
    parser.add_argument("--end-month", type=int, default=10, help="Ending month (1-12)")
    parser.add_argument("--output-dir", type=str, default="articles_content_new", help="Directory for text files")
    
    args = parser.parse_args()
    scraper = JalifeScraper(args.year, args.start_month, args.end_month, args.output_dir)
    scraper.run()
