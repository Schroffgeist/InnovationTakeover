#!/usr/bin/env python3
import json
import requests
from bs4 import BeautifulSoup
import time
import os
from urllib.parse import urljoin
import re

def clean_text(text):
    """Clean and normalize text content"""
    if not text:
        return ""
    # Remove extra whitespace and normalize
    text = re.sub(r'\s+', ' ', text.strip())
    return text

def fetch_article_content(url):
    """Fetch the full content of an article"""
    try:
        print(f"Fetching: {url}")
        headers = {
            'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }
        
        response = requests.get(url, headers=headers, timeout=30)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.content, 'html.parser')
        
        # Extract article content - La Jornada uses different selectors
        content_selectors = [
            'div.noticia-contenido',
            'div.nota-contenido', 
            'div.contenido-nota',
            'div.texto-nota',
            'article.nota',
            'div.nota-texto',
            '.nota-cuerpo',
            '.contenido-principal'
        ]
        
        article_content = None
        for selector in content_selectors:
            article_content = soup.select_one(selector)
            if article_content:
                break
        
        if not article_content:
            # Try to find content by looking for paragraph tags in main content areas
            main_content = soup.find('main') or soup.find('div', class_=re.compile(r'content|main|nota'))
            if main_content:
                paragraphs = main_content.find_all('p')
                if paragraphs:
                    article_content = main_content
        
        if not article_content:
            return {
                'success': False,
                'error': 'Could not locate article content',
                'raw_html': str(soup)[:1000] + "..." if len(str(soup)) > 1000 else str(soup)
            }
        
        # Extract text content
        # Remove script and style elements
        for script in article_content(["script", "style", "nav", "header", "footer"]):
            script.decompose()
        
        # Get text content
        text_content = article_content.get_text()
        text_content = clean_text(text_content)
        
        # Also try to get the article title from the page
        title_selectors = [
            'h1.titulo-nota',
            'h1.noticia-titulo', 
            'h1.nota-titulo',
            'h1',
            '.titulo-principal',
            '.headline'
        ]
        
        page_title = None
        for selector in title_selectors:
            title_elem = soup.select_one(selector)
            if title_elem:
                page_title = clean_text(title_elem.get_text())
                break
        
        if not page_title:
            title_tag = soup.find('title')
            if title_tag:
                page_title = clean_text(title_tag.get_text())
        
        # Extract publication info
        pub_info = {}
        date_elem = soup.find('span', class_='nota-fecha') or soup.find('time')
        if date_elem:
            pub_info['date'] = clean_text(date_elem.get_text())
        
        author_elem = soup.find('span', class_='nota-autor') or soup.find(class_=re.compile(r'autor|author'))
        if author_elem:
            pub_info['author'] = clean_text(author_elem.get_text())
        
        return {
            'success': True,
            'title': page_title,
            'content': text_content,
            'publication_info': pub_info,
            'word_count': len(text_content.split()) if text_content else 0
        }
        
    except requests.RequestException as e:
        return {
            'success': False,
            'error': f'Request error: {str(e)}'
        }
    except Exception as e:
        return {
            'success': False,
            'error': f'Parsing error: {str(e)}'
        }

def main():
    # Load the articles list
    with open('jalife_articles_jul_oct_2025.json', 'r', encoding='utf-8') as f:
        articles = json.load(f)
    
    print(f"Starting to fetch content for {len(articles)} articles...")
    
    # Create directory for individual articles
    os.makedirs('articles_content', exist_ok=True)
    
    enriched_articles = []
    failed_articles = []
    
    for i, article in enumerate(articles, 1):
        print(f"\n[{i}/{len(articles)}] Processing: {article['title']}")
        print(f"Date: {article['date']}")
        
        content_result = fetch_article_content(article['url'])
        
        # Create enriched article object
        enriched_article = article.copy()
        enriched_article['content_fetch'] = content_result
        
        if content_result['success']:
            enriched_article['full_content'] = content_result['content']
            enriched_article['page_title'] = content_result['title']
            enriched_article['publication_info'] = content_result['publication_info']
            enriched_article['word_count'] = content_result['word_count']
            
            print(f"✓ Success - {content_result['word_count']} words")
            
            # Save individual article to file
            filename = f"articles_content/article_{article['date']}_{i:02d}.txt"
            with open(filename, 'w', encoding='utf-8') as f:
                f.write(f"Title: {content_result['title']}\n")
                f.write(f"Date: {article['date_text']}\n")
                f.write(f"URL: {article['url']}\n")
                f.write(f"Description: {article['description']}\n")
                f.write("="*80 + "\n\n")
                f.write(content_result['content'])
            
        else:
            print(f"✗ Failed: {content_result['error']}")
            failed_articles.append({
                'article': article,
                'error': content_result['error']
            })
        
        enriched_articles.append(enriched_article)
        
        # Add delay to be respectful to the server
        time.sleep(2)
    
    # Save enriched articles with content
    with open('jalife_articles_with_content.json', 'w', encoding='utf-8') as f:
        json.dump(enriched_articles, f, ensure_ascii=False, indent=2)
    
    # Create a comprehensive markdown report
    with open('jalife_articles_full_report.md', 'w', encoding='utf-8') as f:
        f.write("# Artículos Completos de Alfredo Jalife-Rahme (Julio - Octubre 2025)\n\n")
        f.write(f"Total de artículos: {len(articles)}\n")
        f.write(f"Artículos descargados exitosamente: {len([a for a in enriched_articles if a['content_fetch']['success']])}\n")
        f.write(f"Artículos fallidos: {len(failed_articles)}\n\n")
        
        # Statistics
        successful_articles = [a for a in enriched_articles if a['content_fetch']['success']]
        if successful_articles:
            total_words = sum(a.get('word_count', 0) for a in successful_articles)
            avg_words = total_words / len(successful_articles)
            f.write(f"Total de palabras: {total_words:,}\n")
            f.write(f"Promedio de palabras por artículo: {avg_words:.0f}\n\n")
        
        f.write("---\n\n")
        
        # Write full articles
        current_month = None
        for article in enriched_articles:
            article_date = article['date']
            month_year = article_date[:7]  # YYYY-MM
            
            if current_month != month_year:
                current_month = month_year
                f.write(f"## {month_year}\n\n")
            
            f.write(f"### {article.get('page_title', article['title'])}\n\n")
            f.write(f"**Fecha:** {article['date_text']}\n\n")
            f.write(f"**URL:** {article['url']}\n\n")
            f.write(f"**Descripción:** {article['description']}\n\n")
            
            if article['content_fetch']['success']:
                f.write(f"**Palabras:** {article.get('word_count', 0):,}\n\n")
                f.write("**Contenido completo:**\n\n")
                f.write(article['full_content'])
                f.write("\n\n")
            else:
                f.write(f"**Error al obtener contenido:** {article['content_fetch']['error']}\n\n")
            
            f.write("---\n\n")
    
    # Summary
    print(f"\n" + "="*50)
    print("SUMMARY")
    print("="*50)
    print(f"Total articles processed: {len(articles)}")
    print(f"Successfully downloaded: {len([a for a in enriched_articles if a['content_fetch']['success']])}")
    print(f"Failed downloads: {len(failed_articles)}")
    
    if successful_articles:
        total_words = sum(a.get('word_count', 0) for a in successful_articles)
        print(f"Total words downloaded: {total_words:,}")
        print(f"Average words per article: {total_words/len(successful_articles):.0f}")
    
    print(f"\nFiles created:")
    print(f"  - jalife_articles_with_content.json (complete data)")
    print(f"  - jalife_articles_full_report.md (readable report)")
    print(f"  - articles_content/ directory (individual text files)")
    
    if failed_articles:
        print(f"\nFailed articles:")
        for fail in failed_articles:
            print(f"  - {fail['article']['date']}: {fail['error']}")

if __name__ == "__main__":
    main()