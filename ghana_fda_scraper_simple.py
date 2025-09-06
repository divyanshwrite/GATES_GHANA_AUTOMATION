#!/usr/bin/env python3
"""
Simple FDA Ghana Product Recall Scraper - Fetch all 41 entries
Just extracts the main table data without detailed page visits to avoid session issues
"""

import requests
import os
import re
import time
import psycopg2
from datetime import datetime

# Database connection settings
DB_NAME = 'main'
DB_USER = os.getenv('USER')
DB_HOST = 'localhost'
DB_PORT = 5433

FDA_URL = 'https://fdaghana.gov.gh/newsroom/product-recalls-and-alerts/'

def get_connection():
    return psycopg2.connect(dbname=DB_NAME, user=DB_USER, host=DB_HOST, port=DB_PORT)

def setup_driver():
    """Setup Chrome WebDriver with minimal options"""
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service
    from selenium.webdriver.chrome.options import Options
    from webdriver_manager.chrome import ChromeDriverManager
    
    chrome_options = Options()
    chrome_options.add_argument('--headless')
    chrome_options.add_argument('--no-sandbox')
    chrome_options.add_argument('--disable-dev-shm-usage')
    chrome_options.add_argument('--disable-gpu')
    chrome_options.add_argument('--window-size=1920,1080')
    
    return webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=chrome_options)

def extract_all_recalls():
    """Extract all recall data from main table"""
    print("[INFO] Starting simple FDA scraper...")
    print("[INFO] Setting up Selenium WebDriver...")
    
    driver = setup_driver()
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import Select
    
    try:
        print("[INFO] Loading FDA page...")
        driver.get(FDA_URL)
        time.sleep(5)
        
        print("[INFO] Finding table...")
        table = driver.find_element(By.ID, 'table_1')
        
        # Handle pagination on main recalls page - select "All" entries
        print("[INFO] Checking for pagination on main recalls page...")
        try:
            # Find the select element for pagination
            select_element = driver.find_element(By.CSS_SELECTOR, "select[name='table_1_length'], select.length_menu")
            select = Select(select_element)
            
            # Get available options
            options = [option.get_attribute('value') for option in select.options]
            print(f"[INFO] Main page pagination options: {options}")
            
            if '-1' in options:  # DataTables uses -1 for "All"
                select.select_by_value('-1')
                print("[INFO] Selected 'All' entries on main page")
            elif 'All' in options:
                select.select_by_visible_text('All')
                print("[INFO] Selected 'All' entries on main page")
            else:
                # Select the highest number available
                numeric_options = [int(opt) for opt in options if opt.isdigit()]
                if numeric_options:
                    highest = max(numeric_options)
                    select.select_by_value(str(highest))
                    print(f"[INFO] Selected {highest} entries on main page")
            
            time.sleep(3)  # Wait for table to update with all entries
            
            # Re-get the table after pagination change
            table = driver.find_element(By.ID, 'table_1')
            
        except Exception as e:
            print(f"[INFO] No pagination controls found on main page or error selecting: {e}")
        
        # Extract all table rows
        tbody = table.find_element(By.TAG_NAME, 'tbody')
        rows = tbody.find_elements(By.TAG_NAME, 'tr')
        print(f"[INFO] Found {len(rows)} recall entries")
        
        recalls_data = []
        for i, row in enumerate(rows, 1):
            try:
                cols = row.find_elements(By.TAG_NAME, 'td')
                if len(cols) < 4:
                    continue
                    
                date_recall_issued = cols[0].text.strip()
                product_name = cols[1].text.strip()
                product_type = cols[2].text.strip()
                manufacturer = cols[3].text.strip()
                
                # Try to get the link
                href = None
                try:
                    link_elem = cols[1].find_element(By.TAG_NAME, 'a')
                    href = link_elem.get_attribute('href')
                except:
                    pass
                
                recall_data = {
                    'row_number': i,
                    'date_recall_issued': date_recall_issued,
                    'product_name': product_name,
                    'product_type': product_type,
                    'manufacturer': manufacturer,
                    'href': href,
                    'recalling_firm': manufacturer,  # Default to manufacturer
                    'batch_numbers': [],
                    'manufacturing_date': '',
                    'expiry_date': '',
                    'reason_for_recall': ''
                }
                
                recalls_data.append(recall_data)
                print(f"[INFO] Row {i:2}: {date_recall_issued} | {product_name[:50]}...")
                
            except Exception as e:
                print(f"[WARN] Error processing row {i}: {e}")
                continue
        
        return recalls_data
        
    finally:
        driver.quit()

def save_simple_recall(recall_data):
    """Save basic recall data to database"""
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                # Check if record already exists
                cur.execute("""
                    SELECT 1 FROM recalls WHERE product_name = %s AND date_recall_issued = %s
                """, (recall_data['product_name'], recall_data['date_recall_issued']))
                
                if cur.fetchone():
                    print(f"[INFO] Record already exists: {recall_data['product_name']}")
                    return None
                
                # Parse date
                date_recall_issued = None
                if recall_data['date_recall_issued']:
                    try:
                        # Try different date formats - convert DD/MM/YYYY to YYYY-MM-DD
                        date_str = recall_data['date_recall_issued'].strip()
                        if '/' in date_str:
                            parts = date_str.split('/')
                            if len(parts) == 3:
                                # DD/MM/YYYY format
                                day, month, year = parts
                                date_recall_issued = f"{year}-{month.zfill(2)}-{day.zfill(2)}"
                        else:
                            date_recall_issued = date_str
                    except:
                        date_recall_issued = None
                
                # Insert new record (without created_at column)
                cur.execute("""
                    INSERT INTO recalls (
                        date_recall_issued, product_name, product_type, manufacturer,
                        recalling_firm, batch_numbers, manufacturing_date, expiry_date,
                        reason_for_recall
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id
                """, (
                    date_recall_issued,
                    recall_data['product_name'],
                    recall_data['product_type'],
                    recall_data['manufacturer'],
                    recall_data['recalling_firm'],
                    recall_data['batch_numbers'],
                    recall_data['manufacturing_date'],
                    recall_data['expiry_date'],
                    recall_data['reason_for_recall']
                ))
                
                record_id = cur.fetchone()[0]
                print(f"[SUCCESS] Saved to database with ID: {record_id}")
                return record_id
                
    except Exception as e:
        print(f"[ERROR] Database error: {e}")
        return None

def main():
    """Main function"""
    # Extract all recall data
    recalls_data = extract_all_recalls()
    
    if not recalls_data:
        print("[ERROR] No recall data extracted!")
        return
    
    print(f"\n[INFO] Processing {len(recalls_data)} recalls...")
    
    # Save to database
    saved_count = 0
    for i, recall in enumerate(recalls_data, 1):
        print(f"\n[PROGRESS] Processing {i}/{len(recalls_data)}: {recall['product_name']}")
        
        record_id = save_simple_recall(recall)
        if record_id:
            saved_count += 1
    
    print(f"\n[INFO] Processing completed!")
    print(f"[INFO] New records saved: {saved_count}")
    
    # Show database summary
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM recalls")
                total_records = cur.fetchone()[0]
                print(f"[INFO] Total records in database: {total_records}")
    except Exception as e:
        print(f"[WARN] Could not get database summary: {e}")

if __name__ == '__main__':
    main()
