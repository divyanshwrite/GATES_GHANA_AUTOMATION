#!/usr/bin/env python3
"""
Test script to check table structure and extraction
"""
import time
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.support.ui import Select
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

def setup_driver():
    chrome_options = webdriver.ChromeOptions()
    chrome_options.add_argument('--no-sandbox')
    chrome_options.add_argument('--disable-dev-shm-usage')
    chrome_options.add_argument('--disable-gpu')
    chrome_options.add_argument('--window-size=1920,1080')
    
    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=chrome_options)
    return driver

def main():
    print("[INFO] Setting up driver...")
    driver = setup_driver()
    
    try:
        print("[INFO] Loading FDA page...")
        driver.get('https://fdaghana.gov.gh/newsroom/product-recalls-and-alerts/')
        
        wait = WebDriverWait(driver, 10)
        wait.until(EC.presence_of_element_located((By.ID, 'table_1')))
        
        print("[INFO] Finding table...")
        table = driver.find_element(By.ID, 'table_1')
        
        # Check pagination and select All
        try:
            pagination_select = driver.find_element(By.NAME, 'table_1_length')
            select = Select(pagination_select)
            options = [option.get_attribute('value') for option in select.options]
            print(f"[INFO] Pagination options: {options}")
            
            if '-1' in options:
                select.select_by_value('-1')
                print("[INFO] Selected 'All' entries")
                time.sleep(3)
                
        except Exception as e:
            print(f"[WARN] Pagination error: {e}")
        
        # Extract table headers first
        try:
            thead = table.find_element(By.TAG_NAME, 'thead')
            header_row = thead.find_element(By.TAG_NAME, 'tr')
            headers = [th.text.strip() for th in header_row.find_elements(By.TAG_NAME, 'th')]
            print(f"[INFO] Table headers ({len(headers)}): {headers}")
        except Exception as e:
            print(f"[WARN] Could not extract headers: {e}")
        
        # Extract first few rows to check structure
        tbody = table.find_element(By.TAG_NAME, 'tbody')
        rows = tbody.find_elements(By.TAG_NAME, 'tr')[:3]  # Just first 3 rows
        
        print(f"[INFO] Found {len(tbody.find_elements(By.TAG_NAME, 'tr'))} total rows")
        print("[INFO] First 3 rows structure:")
        
        for i, row in enumerate(rows):
            cols = row.find_elements(By.TAG_NAME, 'td')
            print(f"[ROW {i+1}] {len(cols)} columns:")
            for j, col in enumerate(cols):
                text = col.text.strip()[:50] + "..." if len(col.text.strip()) > 50 else col.text.strip()
                print(f"   Col {j}: {text}")
            print()
            
        # Look specifically for Endure Pregnancy Test Strip
        print("[INFO] Looking for Endure Pregnancy Test Strip...")
        all_rows = tbody.find_elements(By.TAG_NAME, 'tr')
        for row in all_rows:
            cols = row.find_elements(By.TAG_NAME, 'td')
            if len(cols) > 1 and 'Endure' in cols[1].text:
                print(f"[FOUND] Endure row with {len(cols)} columns:")
                for j, col in enumerate(cols):
                    print(f"   Col {j}: {col.text.strip()}")
                break
                
    finally:
        driver.quit()

if __name__ == "__main__":
    main()
