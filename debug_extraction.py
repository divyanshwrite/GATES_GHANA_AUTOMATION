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

# Test with one specific URL from your screenshots
url = "https://fdaghana.gov.gh/compound-sodium-lactate-infusion-bp-ringer-lactate-solution-for-injection/"
print(f"[INFO] Testing extraction from: {url}")

driver.get(url)
time.sleep(3)

# Get the page text and analyze structure
print("\n=== PAGE STRUCTURE ===")
body_text = driver.find_element(By.TAG_NAME, "body").text
lines = body_text.split('\n')

summary_started = False
for i, line in enumerate(lines):
    if 'Summary' in line:
        summary_started = True
        print(f"[{i:3d}] {line} <<<< SUMMARY START")
    elif summary_started and i < 50:  # Show first 50 lines after Summary
        print(f"[{i:3d}] {line}")
        if i > 30 and ('Date Recall' in line or 'Product Name' in line or 'Reason for Recall' in line):
            # Show some context around important fields
            for j in range(max(0, i-2), min(len(lines), i+3)):
                if j != i:
                    print(f"[{j:3d}] {lines[j]}")

driver.quit()
