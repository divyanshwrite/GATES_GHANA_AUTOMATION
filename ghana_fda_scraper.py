import os
import re
import requests
from bs4 import BeautifulSoup
import psycopg2
from psycopg2.extras import execute_values
from urllib.parse import urljoin, urlparse
from datetime import datetime

# Database connection settings
DB_NAME = 'main'
DB_USER = os.getenv('USER')
DB_HOST = 'localhost'
DB_PORT = 5433


MAIN_DIR = 'Product Recalls'
os.makedirs(MAIN_DIR, exist_ok=True)

FDA_URL = 'https://fdaghana.gov.gh/newsroom/product-recalls-and-alerts/'

# Slugify helper
slugify = lambda s: re.sub(r'[^a-zA-Z0-9]+', '-', s.strip().lower()).strip('-')

def get_connection():
    return psycopg2.connect(dbname=DB_NAME, user=DB_USER, host=DB_HOST, port=DB_PORT)

def recall_exists(cur, product_name, date_recall_issued):
    cur.execute("""
        SELECT 1 FROM recalls WHERE product_name = %s AND date_recall_issued = %s
    """, (product_name, date_recall_issued))
    return cur.fetchone() is not None

def download_pdf(url, date, product_name):
    slug = slugify(product_name)
    product_dir = os.path.join(MAIN_DIR, slug)
    os.makedirs(product_dir, exist_ok=True)
    safe_date = date.replace('/', '-').replace(' ', '_').replace(':', '-')
    filename = f"recall_{safe_date}_{slug}.pdf"
    filepath = os.path.join(product_dir, filename)
    r = requests.get(url)
    if r.status_code == 200:
        with open(filepath, 'wb') as f:
            f.write(r.content)
        return filepath
    return None


def extract_recall_data(url, product_name, date, driver):
    """Extract structured recall data from detail page and return clean data dictionary"""
    try:
        print(f"[INFO] Fetching detail page for data extraction: {product_name} ({date}) -> {url}")
        driver.get(url)
        import time
        from selenium.webdriver.common.by import By
        time.sleep(3)  # Wait for page to load
        
        # Initialize clean data structure
        recall_data = {
            'date_recall_issued': None,
            'product_name': product_name,
            'product_type': None,
            'manufacturer': None,
            'recalling_firm': None,
            'batch_numbers': [],
            'manufacturing_date': None,
            'expiry_date': None,
            'reason_for_recall': None,
            'source_url': url
        }
        
        # Extract title
        title = product_name
        try:
            title_element = driver.find_element(By.TAG_NAME, "h1")
            title = title_element.text.strip()
            recall_data['product_name'] = title
        except:
            pass
        
        # Strategy 1: Look for the structured summary table (like in the screenshots)
        try:
            # Find the summary section
            summary_elements = driver.find_elements(By.XPATH, "//div[contains(@class, 'elementor-element')]")
            
            for element in summary_elements:
                text_content = element.text
                if 'Date Recall was issued' in text_content or 'Product Name' in text_content:
                    lines = text_content.split('\n')
                    
                    for i, line in enumerate(lines):
                        line = line.strip()
                        
                        # Date Recall was issued
                        if line == 'Date Recall was issued:' and i + 1 < len(lines):
                            recall_data['date_recall_issued'] = lines[i + 1].strip()
                        elif 'Date Recall was issued' in line and ':' in line:
                            recall_data['date_recall_issued'] = line.split(':', 1)[1].strip()
                        
                        # Product Name
                        if line == 'Product Name:' and i + 1 < len(lines):
                            recall_data['product_name'] = lines[i + 1].strip()
                        elif 'Product Name' in line and ':' in line:
                            recall_data['product_name'] = line.split(':', 1)[1].strip()
                        
                        # Product Type
                        if line == 'Product Type:' and i + 1 < len(lines):
                            recall_data['product_type'] = lines[i + 1].strip()
                        elif 'Product Type' in line and ':' in line:
                            recall_data['product_type'] = line.split(':', 1)[1].strip()
                        
                        # Manufacturer
                        if line == 'Manufacturer:' and i + 1 < len(lines):
                            recall_data['manufacturer'] = lines[i + 1].strip()
                        elif 'Manufacturer' in line and ':' in line:
                            recall_data['manufacturer'] = line.split(':', 1)[1].strip()
                        
                        # Recalling Firm
                        if line == 'Recalling Firm:' and i + 1 < len(lines):
                            recall_data['recalling_firm'] = lines[i + 1].strip()
                        elif 'Recalling Firm' in line and ':' in line:
                            recall_data['recalling_firm'] = line.split(':', 1)[1].strip()
                        
                        # Batch(es)
                        if line in ['Batch(es):', 'Batches:'] and i + 1 < len(lines):
                            batch_text = lines[i + 1].strip()
                            recall_data['batch_numbers'] = [b.strip() for b in batch_text.replace(',', ' ').split() if b.strip()]
                        elif ('Batch(es)' in line or 'Batches' in line) and ':' in line:
                            batch_text = line.split(':', 1)[1].strip()
                            recall_data['batch_numbers'] = [b.strip() for b in batch_text.replace(',', ' ').split() if b.strip()]
                        
                        # Manufacturing Date
                        if line == 'Manufacturing Date:' and i + 1 < len(lines):
                            recall_data['manufacturing_date'] = lines[i + 1].strip()
                        elif 'Manufacturing Date' in line and ':' in line:
                            recall_data['manufacturing_date'] = line.split(':', 1)[1].strip()
                        
                        # Expiry Date
                        if line == 'Expiry Date:' and i + 1 < len(lines):
                            recall_data['expiry_date'] = lines[i + 1].strip()
                        elif 'Expiry Date' in line and ':' in line:
                            recall_data['expiry_date'] = line.split(':', 1)[1].strip()
                        
                        # Reason for Recall (can be multi-line)
                        if line == 'Reason for Recall:' and i + 1 < len(lines):
                            reason_lines = []
                            j = i + 1
                            while j < len(lines) and lines[j].strip() and not any(field in lines[j] for field in ['Date Recall', 'Product Name', 'Product Type', 'Manufacturer', 'Recalling Firm', 'Batch', 'Manufacturing Date', 'Expiry Date']):
                                reason_lines.append(lines[j].strip())
                                j += 1
                            recall_data['reason_for_recall'] = ' '.join(reason_lines).strip()
                        elif 'Reason for Recall' in line and ':' in line:
                            recall_data['reason_for_recall'] = line.split(':', 1)[1].strip()
                    
                    break  # Found the summary section, no need to continue
        
        except Exception as e:
            print(f"[WARN] Error during structured extraction: {e}")
        
        return recall_data, title
        
    except Exception as e:
        print(f"[EXCEPTION] Error extracting data for {product_name} ({date}): {e}")
        return None, product_name

def save_to_database(recall_data):
    """Save recall data to PostgreSQL database"""
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                # Parse dates
                date_recall = None
                manufacturing_date = None
                expiry_date = None
                
                try:
                    if recall_data['date_recall_issued']:
                        # Try different date formats
                        date_str = recall_data['date_recall_issued'].replace('nd', '').replace('rd', '').replace('th', '').replace('st', '')
                        for fmt in ['%d %B %Y', '%d/%m/%Y', '%Y-%m-%d', '%d-%m-%Y']:
                            try:
                                date_recall = datetime.strptime(date_str.strip(), fmt).date()
                                break
                            except:
                                continue
                except:
                    pass
                
                try:
                    if recall_data['manufacturing_date']:
                        date_str = recall_data['manufacturing_date'].replace('nd', '').replace('rd', '').replace('th', '').replace('st', '')
                        for fmt in ['%d %B %Y', '%d/%m/%Y', '%Y-%m-%d', '%d-%m-%Y', '%m/%Y']:
                            try:
                                manufacturing_date = datetime.strptime(date_str.strip(), fmt).date()
                                break
                            except:
                                continue
                except:
                    pass
                
                try:
                    if recall_data['expiry_date']:
                        date_str = recall_data['expiry_date'].replace('nd', '').replace('rd', '').replace('th', '').replace('st', '')
                        for fmt in ['%d %B %Y', '%d/%m/%Y', '%Y-%m-%d', '%d-%m-%Y', '%m/%Y']:
                            try:
                                expiry_date = datetime.strptime(date_str.strip(), fmt).date()
                                break
                            except:
                                continue
                except:
                    pass
                
                # Check if record already exists
                if not recall_exists(cur, recall_data['product_name'], date_recall):
                    cur.execute("""
                        INSERT INTO recalls (
                            date_recall_issued, product_name, product_type, manufacturer, 
                            recalling_firm, batch_numbers, manufacturing_date, expiry_date, 
                            reason_for_recall, source_url
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        RETURNING id
                    """, (
                        date_recall,
                        recall_data['product_name'],
                        recall_data['product_type'],
                        recall_data['manufacturer'],
                        recall_data['recalling_firm'],
                        recall_data['batch_numbers'],
                        manufacturing_date,
                        expiry_date,
                        recall_data['reason_for_recall'],
                        recall_data['source_url']
                    ))
                    
                    record_id = cur.fetchone()[0]
                    print(f"[SUCCESS] Saved to database with ID: {record_id}")
                    return record_id
                else:
                    print(f"[INFO] Record already exists in database")
                    return None
                    
    except Exception as e:
        print(f"[EXCEPTION] Error saving to database: {e}")
        return None

def save_summary_as_pdf(recall_data, title):
    """Create clean PDF from structured recall data"""
    slug = slugify(recall_data['product_name'])
    product_dir = os.path.join(MAIN_DIR, slug)
    if not os.path.exists(product_dir):
        os.makedirs(product_dir, exist_ok=True)
    
    safe_date = recall_data['date_recall_issued'].replace('/', '-').replace(' ', '_').replace(':', '-') if recall_data['date_recall_issued'] else 'unknown-date'
    filename = f"recall_{safe_date}_{slug}_summary.pdf"
    filepath = os.path.join(product_dir, filename)
    
    try:
        # Create clean structured data for display
        display_data = {}
        
        if recall_data['date_recall_issued']:
            display_data['Date Recall was issued'] = recall_data['date_recall_issued']
        if recall_data['product_name']:
            display_data['Product Name'] = recall_data['product_name']
        if recall_data['product_type']:
            display_data['Product Type'] = recall_data['product_type']
        if recall_data['manufacturer']:
            display_data['Manufacturer'] = recall_data['manufacturer']
        if recall_data['recalling_firm']:
            display_data['Recalling Firm'] = recall_data['recalling_firm']
        if recall_data['batch_numbers']:
            display_data['Batch(es)'] = ', '.join(recall_data['batch_numbers'])
        if recall_data['manufacturing_date']:
            display_data['Manufacturing Date'] = recall_data['manufacturing_date']
        if recall_data['expiry_date']:
            display_data['Expiry Date'] = recall_data['expiry_date']
        if recall_data['reason_for_recall']:
            display_data['Reason for Recall'] = recall_data['reason_for_recall']
        
        # Create clean HTML with structured data
        if display_data:
            table_html = '''
            <div style="border: 2px solid #e0e0e0; border-radius: 8px; overflow: hidden; box-shadow: 0 2px 8px rgba(0,0,0,0.1);">
                <table style="width:100%; border-collapse:collapse; font-family:'Segoe UI',Arial,sans-serif; margin:0;">
            '''
            
            # Alternate row colors for better readability
            row_count = 0
            for key, value in display_data.items():
                row_color = "#f8f9fa" if row_count % 2 == 0 else "#ffffff"
                table_html += f'''
                <tr style="background-color: {row_color};">
                    <td style="
                        font-weight: 600;
                        padding: 16px 20px;
                        border-bottom: 1px solid #e9ecef;
                        width: 35%;
                        vertical-align: top;
                        color: #495057;
                        background: linear-gradient(90deg, #6c757d 0%, #495057 100%);
                        background: -webkit-linear-gradient(90deg, #6c757d 0%, #495057 100%);
                        color: white;
                        text-shadow: 1px 1px 2px rgba(0,0,0,0.3);
                    ">
                        {key}
                    </td>
                    <td style="
                        padding: 16px 20px;
                        border-bottom: 1px solid #e9ecef;
                        width: 65%;
                        vertical-align: top;
                        color: #212529;
                        line-height: 1.5;
                        font-size: 14px;
                    ">
                        {value}
                    </td>
                </tr>'''
                row_count += 1
            
            # Remove the border from the last row
            table_html = table_html.replace('border-bottom: 1px solid #e9ecef;', 'border-bottom: none;', table_html.count('border-bottom: 1px solid #e9ecef;') - 1)
            
            table_html += '''
                </table>
            </div>
            '''
            
            html_content = f'''
            <!DOCTYPE html>
            <html>
            <head>
                <meta charset="utf-8">
                <meta name="viewport" content="width=device-width, initial-scale=1">
                <style>
                    body {{
                        font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
                        margin: 40px;
                        background: #ffffff;
                        color: #333;
                        line-height: 1.6;
                    }}
                    h1 {{
                        color: #2c3e50;
                        margin-bottom: 30px;
                        font-size: 28px;
                        font-weight: 700;
                        border-bottom: 3px solid #3498db;
                        padding-bottom: 15px;
                        text-align: center;
                    }}
                    h2 {{
                        color: #34495e;
                        margin-bottom: 25px;
                        margin-top: 30px;
                        font-size: 20px;
                        font-weight: 600;
                        padding-left: 10px;
                        border-left: 4px solid #3498db;
                    }}
                    @media print {{
                        body {{ margin: 20px; }}
                        h1 {{ page-break-after: avoid; }}
                    }}
                </style>
            </head>
            <body>
                <h1>{title}</h1>
                <h2>Summary</h2>
                {table_html}
            </body>
            </html>
            '''
            
            return html_content, filepath
        else:
            print(f"[WARN] No clean data available for PDF generation")
            return None, None
        
    except Exception as e:
        print(f"[EXCEPTION] Error creating PDF content: {e}")
        return None, None

def generate_pdf_from_html(html_content, filepath, driver):
    """Generate PDF from HTML content using Chrome"""
    try:
        import tempfile
        import time
        
        # Create temporary HTML file and load it
        with tempfile.NamedTemporaryFile(mode='w', suffix='.html', delete=False) as f:
            f.write(html_content)
            temp_file = f.name
        
        driver.get(f"file://{temp_file}")
        time.sleep(1)
        
        pdf_data = driver.execute_cdp_cmd("Page.printToPDF", {
            "format": "A4",
            "printBackground": True,
            "marginTop": 0.4,
            "marginBottom": 0.4,
            "marginLeft": 0.4,
            "marginRight": 0.4,
        })
        
        import base64
        with open(filepath, "wb") as f:
            f.write(base64.b64decode(pdf_data['data']))
        
        # Clean up temp file
        import os as file_os
        file_os.unlink(temp_file)
        
        print(f"[SUCCESS] Generated PDF: {filepath}")
        return filepath
        
    except Exception as e:
        print(f"[EXCEPTION] Error generating PDF: {e}")
        return None
            print(f"[SUCCESS] Generated PDF: {filepath}")
        return filepath
        
    except Exception as e:
        print(f"[EXCEPTION] Error generating PDF: {e}")
        return None

def parse_html_detail(url):
            
            html_content = f'''
            <!DOCTYPE html>
            <html>
            <head>
                <meta charset="utf-8">
                <meta name="viewport" content="width=device-width, initial-scale=1">
                <style>
                    body {{
                        font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
                        margin: 40px;
                        background: #ffffff;
                        color: #333;
                        line-height: 1.6;
                    }}
                    h1 {{
                        color: #2c3e50;
                        margin-bottom: 30px;
                        font-size: 28px;
                        font-weight: 700;
                        border-bottom: 3px solid #3498db;
                        padding-bottom: 15px;
                        text-align: center;
                    }}
                    h2 {{
                        color: #34495e;
                        margin-bottom: 25px;
                        margin-top: 30px;
                        font-size: 20px;
                        font-weight: 600;
                        padding-left: 10px;
                        border-left: 4px solid #3498db;
                    }}
                    @media print {{
                        body {{ margin: 20px; }}
                        h1 {{ page-break-after: avoid; }}
                    }}
                </style>
            </head>
            <body>
                <h1>{title}</h1>
                <h2>Summary</h2>
                {table_html}
            </body>
            </html>
            '''
            
            # Use Chrome's PDF generation for consistent formatting
            print(f"[INFO] Generating clean summary PDF for {product_name} ({date})")
            
            # Create temporary HTML file and load it
            import tempfile
            with tempfile.NamedTemporaryFile(mode='w', suffix='.html', delete=False) as f:
                f.write(html_content)
                temp_file = f.name
            
            driver.get(f"file://{temp_file}")
            time.sleep(1)
            
            pdf_data = driver.execute_cdp_cmd("Page.printToPDF", {
                "format": "A4",
                "printBackground": True,
                "marginTop": 0.4,
                "marginBottom": 0.4,
                "marginLeft": 0.4,
                "marginRight": 0.4,
            })
            
            import base64
            with open(filepath, "wb") as f:
                f.write(base64.b64decode(pdf_data['data']))
            
            # Clean up temp file
def parse_html_detail(url):
    r = requests.get(url)
    soup = BeautifulSoup(r.text, 'html.parser')
    summary = soup.find('div', class_='elementor-element elementor-element-2e2e2e2e')
    if not summary:
        summary = soup
    data = {}
    for label in [
        'Date Recall Issued', 'Product Name', 'Product Type', 'Manufacturer',
        'Recalling Firm', 'Batch(es)', 'Manufacturing Date', 'Expiry Date', 'Reason for Recall']:
        el = summary.find(string=re.compile(label, re.I))
        if el:
            val = el.find_next().get_text(strip=True) if el.find_next() else ''
            data[label] = val
        else:
            data[label] = ''
    return data

def main():
    print("[INFO] Starting FDA scraper...")
    r = requests.get(FDA_URL)
    print("[INFO] Setting up Selenium WebDriver...")
    # Use Selenium to render the page and extract the table
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service
    from selenium.webdriver.common.by import By
    from selenium.webdriver.chrome.options import Options
    from webdriver_manager.chrome import ChromeDriverManager
    chrome_options = Options()
    chrome_options.add_argument('--headless')
    chrome_options.add_argument('--no-sandbox')
    chrome_options.add_argument('--disable-dev-shm-usage')
    print("[INFO] Installing/finding ChromeDriver...")
    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=chrome_options)
    print("[INFO] Loading FDA page...")
    driver.get(FDA_URL)
    import time
    print("[INFO] Waiting for page to load...")
    time.sleep(5)
    print("[INFO] Finding table...")
    table = driver.find_element(By.ID, 'table_1')
    tbody = table.find_element(By.TAG_NAME, 'tbody')
    rows = tbody.find_elements(By.TAG_NAME, 'tr')
    print(f"[INFO] Found {len(rows)} recall entries to process...")
    
    # Extract all data first to avoid stale element references
    recalls_data = []
    for row in rows:
        cols = row.find_elements(By.TAG_NAME, 'td')
        if len(cols) < 4:
            continue
        date_recall_issued = cols[0].text.strip()
        product_name = cols[1].text.strip()
        product_type = cols[2].text.strip()
        manufacturer = cols[3].text.strip()
        link_elem = None
        href = None
        is_pdf = False
        try:
            link_elem = cols[1].find_element(By.TAG_NAME, 'a')
            href = link_elem.get_attribute('href')
            is_pdf = href.lower().endswith('.pdf')
        except Exception as e:
            pass
        recalls_data.append({
            'date_recall_issued': date_recall_issued,
            'product_name': product_name,
            'product_type': product_type,
            'manufacturer': manufacturer,
            'href': href,
            'is_pdf': is_pdf
        })
    
    # Now process each recall
    for i, recall in enumerate(recalls_data, 1):
        print(f"[PROGRESS] Processing recall {i}/{len(recalls_data)}")
        if not recall['href']:
            print(f"[WARN] No link found for row {i}")
            continue
        
        if recall['is_pdf']:
            try:
                pdf_path = download_pdf(recall['href'], recall['date_recall_issued'], recall['product_name'])
                print(f"[SUCCESS] Downloaded PDF for {recall['product_name']} ({recall['date_recall_issued']}) to {pdf_path}")
            except Exception as e:
                print(f"[EXCEPTION] Error downloading PDF for {recall['product_name']} ({recall['date_recall_issued']}): {e}")
        else:
            try:
                # Extract structured data from detail page
                recall_data, title = extract_recall_data(recall['href'], recall['product_name'], recall['date_recall_issued'], driver)
                
                if recall_data:
                    # Save to database
                    record_id = save_to_database(recall_data)
                    
                    # Generate clean PDF from structured data
                    html_content, pdf_filepath = save_summary_as_pdf(recall_data, title)
                    
                    if html_content and pdf_filepath:
                        # Generate the actual PDF file
                        final_pdf = generate_pdf_from_html(html_content, pdf_filepath, driver)
                        if final_pdf:
                            print(f"[SUCCESS] Created clean summary PDF for {recall_data['product_name']}")
                        else:
                            print(f"[WARN] Failed to generate PDF for {recall_data['product_name']}")
                    else:
                        print(f"[WARN] No clean data available for PDF generation: {recall['product_name']}")
                else:
                    print(f"[WARN] Failed to extract data for {recall['product_name']} ({recall['date_recall_issued']})")
                    
            except Exception as e:
                print(f"[EXCEPTION] Error processing {recall['product_name']} ({recall['date_recall_issued']}): {e}")
        
        print(f"[INFO] Finished processing {recall['product_name']} ({recall['date_recall_issued']})")
    
    driver.quit()
    print("[INFO] Scraping completed!")
    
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
