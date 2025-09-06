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

url = "https://fdaghana.gov.gh/morning-mills-and-ritebrand-products/"
print(f"[INFO] Checking for pagination/dynamic content: {url}")

driver.get(url)
time.sleep(3)

# Look for pagination controls
print("\n=== CHECKING FOR PAGINATION ===")
pagination_elements = driver.find_elements(By.XPATH, "//*[contains(text(), 'entries') or contains(text(), 'Show') or contains(text(), 'All') or contains(@class, 'page')]")
for elem in pagination_elements:
    print(f"Pagination element: {elem.text} (tag: {elem.tag_name}, class: {elem.get_attribute('class')})")

# Look for dropdown to show all entries
show_elements = driver.find_elements(By.XPATH, "//select[contains(@name, 'length') or contains(@class, 'length')]")
for elem in show_elements:
    print(f"Length selector found: {elem.get_attribute('outerHTML')[:100]}...")
    
    # Try to select "All" or maximum entries
    options = elem.find_elements(By.TAG_NAME, "option")
    print(f"Available options: {[opt.text for opt in options]}")
    
    # Select the last (usually largest) option
    if options:
        largest_option = options[-1]
        print(f"Selecting: {largest_option.text}")
        largest_option.click()
        time.sleep(2)

# Check if there are more entries now
print("\n=== RECHECKING TABLE AFTER PAGINATION ===")
tables = driver.find_elements(By.TAG_NAME, "table")
for idx, table in enumerate(tables):
    if 'Product Description' in table.text:
        rows = table.find_elements(By.TAG_NAME, "tr")
        print(f"Table {idx + 1} now has {len(rows)} rows (including header)")
        
        for i, row in enumerate(rows):
            cells = row.find_elements(By.TAG_NAME, "td")
            if not cells:
                cells = row.find_elements(By.TAG_NAME, "th")
            
            if cells and i > 0:  # Skip header
                cell_data = [cell.text.strip() for cell in cells]
                print(f"Row {i:2d}: {cell_data}")

driver.quit()
