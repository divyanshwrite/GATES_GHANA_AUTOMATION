from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager
import time

chrome_options = Options()
chrome_options.add_argument('--headless')
chrome_options.add_argument('--no-sandbox')
chrome_options.add_argument('--disable-dev-shm-usage')

driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=chrome_options)

# Test with Morning Mills URL
url = "https://fdaghana.gov.gh/morning-mills-and-ritebrand-products/"
print(f"[INFO] Testing table extraction from: {url}")

driver.get(url)
time.sleep(3)

print("\n=== LOOKING FOR PRODUCT TABLE ===")
tables = driver.find_elements(By.TAG_NAME, "table")
print(f"Found {len(tables)} tables on the page")

for idx, table in enumerate(tables):
    table_text = table.text
    print(f"\n--- TABLE {idx + 1} ---")
    print(f"Table text preview: {table_text[:200]}...")
    
    if ('Product Description' in table_text or 'Batch Numbers' in table_text):
        print(f"*** FOUND PRODUCT TABLE {idx + 1} ***")
        
        # Extract all rows
        rows = table.find_elements(By.TAG_NAME, "tr")
        print(f"Total rows in table: {len(rows)}")
        
        for i, row in enumerate(rows):
            cells = row.find_elements(By.TAG_NAME, "td")
            if not cells:  # Try th tags for headers
                cells = row.find_elements(By.TAG_NAME, "th")
            
            if cells:
                cell_data = [cell.text.strip() for cell in cells]
                print(f"Row {i:2d}: {cell_data}")

driver.quit()
