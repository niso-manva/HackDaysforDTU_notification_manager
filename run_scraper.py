import requests
import pdfplumber
import io
import json
import hashlib
import time
import os
import sqlite3
import logging # <-- 1. IMPORT LOGGING
from bs4 import BeautifulSoup
from urllib.parse import urljoin

# -------------------------------------------------------------------
# MODULE 4: DATABASE LAYER (SQLite)
# -------------------------------------------------------------------

DB_CONN = None

def initialize_database():
    """Creates the database file and the 'notices' table if they don't exist."""
    global DB_CONN
    try:
        DB_CONN = sqlite3.connect("notices.db")
        cursor = DB_CONN.cursor()
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS notices (
            doc_id TEXT PRIMARY KEY,
            pdf_url TEXT,
            title TEXT,
            summary TEXT,
            branch TEXT,
            year TEXT,
            type TEXT,
            actionable_roadmap TEXT,
            keywords TEXT,
            last_updated DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """)
        DB_CONN.commit()
        print("Successfully connected to SQLite database 'notices.db'.")
    except Exception as e:
        print(f"CRITICAL: Failed to initialize SQLite database: {e}")
        DB_CONN = None

def save_notice(item_data):
    """Saves a processed item to the SQLite database."""
    if not DB_CONN:
        print("Skipping save: Database not initialized.")
        return False
        
    try:
        doc_id = hashlib.md5(item_data['pdf_url'].encode()).hexdigest()
        keywords_str = json.dumps(item_data.get('keywords', []))
        
        cursor = DB_CONN.cursor()
        cursor.execute("""
        INSERT OR IGNORE INTO notices 
        (doc_id, pdf_url, title, summary, branch, year, type, actionable_roadmap, keywords)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            doc_id, item_data.get('pdf_url'), item_data.get('title'),
            item_data.get('summary'), item_data.get('branch'), item_data.get('year'),
            item_data.get('type'), item_data.get('actionable_roadmap'), keywords_str
        ))
        DB_CONN.commit()
        
        if cursor.rowcount > 0:
            print(f"Successfully saved new notice: {doc_id} ( {item_data.get('title')} )")
        else:
            print(f"Skipping: Notice {doc_id} already exists in database.")
        return True
    except Exception as e:
        print(f"Error saving to SQLite: {e}")
        return False

# -------------------------------------------------------------------
# MODULE 2: PDF PARSER LOGIC
# -------------------------------------------------------------------
def get_pdf_text(pdf_url):
    """Downloads a PDF and extracts all text from it."""
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
    }
    try:
        response = requests.get(pdf_url, headers=headers, timeout=20)
        response.raise_for_status()
        
        with io.BytesIO(response.content) as pdf_file:
            with pdfplumber.open(pdf_file) as pdf:
                full_text = ""
                for page in pdf.pages:
                    page_text = page.extract_text()
                    if page_text:
                        full_text += page_text + "\n"
                return full_text
    except Exception as e:
        print(f"Error parsing PDF {pdf_url}: {e}")
        return None

# -------------------------------------------------------------------
# MODULE 3: AI CATEGORIZER LOGIC
# -------------------------------------------------------------------
GEMINI_API_KEY = "" # Leave empty
GEMINI_API_URL = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-preview-09-2025:generateContent?key={GEMINI_API_KEY}"

SYSTEM_PROMPT = """
You are an expert AI assistant for a university. Your job is to analyze raw text from a university notice and return a single, valid JSON object. Do not add any text before or after the JSON object.
The JSON object must have these exact keys:
1. "title": A short, clear title for the notice.
2. "summary": A one-sentence summary.
3. "branch": The relevant branch (e.g., 'CSE', 'ECE', 'All').
4. "year": The relevant year (e.g., '1st Year', 'All').
5. "type": The notice type (e.g., 'Examination', 'Event', 'Academic').
6. "actionable_roadmap": A concise, step-by-step list (single string with \\n). Empty string if no actions.
7. "keywords": A list of 5-10 lowercase keywords (e.g., ["fee", "deadline"]). MUST be an array of strings.
"""

def get_ai_analysis(pdf_text):
    """Sends text to Gemini and gets a JSON analysis back."""
    if not pdf_text or pdf_text.strip() == "":
        print("Skipping AI analysis: PDF text is empty.")
        return None
    payload = {
        "contents": [{ "parts": [{ "text": pdf_text }] }],
        "systemInstruction": { "parts": [{ "text": SYSTEM_PROMPT }] },
        "generationConfig": { "responseMimeType": "application/json" }
    }
    try:
        response = requests.post(GEMINI_API_URL, json=payload, timeout=30)
        response.raise_for_status()
        candidate = response.json().get('candidates', [{}])[0]
        part = candidate.get('content', {}).get('parts', [{}])[0]
        raw_json_text = part.get('text')
        
        if not raw_json_text:
            print(f"Error calling Gemini: Empty response. Full response: {response.json()}")
            return None
        data = json.loads(raw_json_text)
        if 'keywords' not in data or not isinstance(data['keywords'], list):
            data['keywords'] = []
        return data
    except Exception as e:
        print(f"Error calling or parsing Gemini API: {e}")
        return None

# -------------------------------------------------------------------
# MODULE 1: WEB SCRAPER (BeautifulSoup)
# -------------------------------------------------------------------
def find_pdf_links(start_url):
    """Finds all unique PDF links on a given page."""
    print(f"Starting scrape of: {start_url}")
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
    }
    try:
        response = requests.get(start_url, headers=headers, timeout=30)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, 'html.parser')
        pdf_links = set()
        
        # --- DEBUGGING UPDATES ---
        # Find the main table body where links are kept
        table_body = soup.find('tbody')
        
        search_area = None # We will define what to search
        
        if table_body:
            print("[DEBUG] Successfully found <table> body (tbody).")
            search_area = table_body
        else:
            print("[DEBUG] Could not find <table> body (tbody).")
            print("[DEBUG] Searching entire page. This may be slow or inaccurate.")
            search_area = soup 
            
        all_links_in_area = search_area.find_all('a')
        print(f"[DEBUG] Found {len(all_links_in_area)} total <a> links in search area.")

        # Find all <a> tags *within* that table body
        for a_tag in all_links_in_area:
            href = a_tag.get('href')
            
            # Check if href exists and ends with .pdf
            if href and href.lower().endswith('.pdf'):
                # If it's a PDF, create the full absolute URL
                full_url = urljoin(start_url, href)
                pdf_links.add(full_url)
        # --- END DEBUGGING UPDATES ---
        
        print(f"Found {len(pdf_links)} unique PDF links.")
        return list(pdf_links)
    except Exception as e:
        print(f"Error scraping {start_url}: {e}")
        return []

# -------------------------------------------------------------------
# MAIN EXECUTION
# -------------------------------------------------------------------
def main():
    # --- 2. ADD THIS LINE ---
    # This suppresses warnings, but not critical errors.
    logging.getLogger("pdfminer").setLevel(logging.ERROR)
    
    initialize_database()
    if not DB_CONN:
        print("Exiting: SQLite database is not connected.")
        return
        
    # --- UPDATED URL ---
    # This is the correct page for notices on dtu.ac.in
    START_URL = "https://dtu.ac.in/"
    
    all_links = find_pdf_links(START_URL)
    if not all_links:
        print("No PDF links found. Exiting.")
        if DB_CONN: DB_CONN.close()
        return
        
    print(f"\nProcessing {len(all_links)} links...")
    processed_count = 0
    skipped_count = 0
    
    for i, link in enumerate(all_links):
        print(f"\n--- Processing link {i+1}/{len(all_links)} ---")
        print(f"URL: {link}")
        
        pdf_text = get_pdf_text(link)
        if not pdf_text:
            print(f"Skipping: Could not get text from {link}")
            skipped_count += 1
            continue
            
        analysis = get_ai_analysis(pdf_text)
        if not analysis:
            print(f"Skipping: Could not get AI analysis for {link}")
            skipped_count += 1
            continue
            
        item_data = {
            'pdf_url': link,
            'title': analysis.get('title'),
            'summary': analysis.get('summary'),
            'branch': analysis.get('branch'),
            'year': analysis.get('year'),
            'type': analysis.get('type'),
            'actionable_roadmap': analysis.get('actionable_roadmap'),
            'keywords': analysis.get('keywords')
        }
        
        if save_notice(item_data):
            processed_count += 1
        else:
            skipped_count += 1
        time.sleep(1) 
            
    print("\n--- Scraping Complete ---")
    print(f"Successfully processed and saved: {processed_count}")
    print(f"Skipped (or already exist): {skipped_count}")
    
    if DB_CONN:
        DB_CONN.close()
        print("Database connection closed.")

if __name__ == "__main__":
    main()