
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

def extract_recall_data(url, product_name, date, driver, main_table_data=None):
    """Extract structured recall data from detail page and return clean data dictionary"""
    try:
        print(f"[INFO] Fetching detail page for data extraction: {product_name} ({date}) -> {url}")
        driver.get(url)
        import time
        from selenium.webdriver.common.by import By
        time.sleep(3)  # Wait for page to load
        
        # Initialize clean data structure with main table data if available
        base_recall_data = {
            'date_recall_issued': main_table_data.get('date_recall_issued', None) if main_table_data else None,
            'product_name': product_name,
            'product_type': main_table_data.get('product_type', None) if main_table_data else None,
            'manufacturer': main_table_data.get('manufacturer', None) if main_table_data else None,
            'recalling_firm': main_table_data.get('recalling_firm', None) if main_table_data else None,
            'batch_numbers': main_table_data.get('batch_numbers', []) if main_table_data else [],
            'manufacturing_date': main_table_data.get('manufacturing_date', None) if main_table_data else None,
            'expiry_date': main_table_data.get('expiry_date', None) if main_table_data else None,
            'reason_for_recall': None,
            'source_url': url
        }
        
        # Extract title
        title = product_name
        try:
            title_element = driver.find_element(By.TAG_NAME, "h1")
            title = title_element.text.strip()
            base_recall_data['product_name'] = title
        except:
            pass
        
        # Strategy 1: Look for the structured summary table (like in the screenshots)
        try:
            # Find the summary section
            body_text = driver.find_element(By.TAG_NAME, "body").text
            lines = body_text.split('\n')
            
            # Find the Summary section and extract structured data
            summary_started = False
            labels = []
            values = []
            
            for i, line in enumerate(lines):
                line = line.strip()
                
                if line == 'Summary':
                    summary_started = True
                    continue
                
                if summary_started and line:
                    # Look for field labels (they end with ':')
                    if line.endswith(':'):
                        labels.append(line[:-1])  # Remove the colon
                    # Look for values (lines that don't end with ':' and aren't field names)
                    elif (line and 
                          not line.endswith(':') and 
                          line not in ['Frequently Asked Questions', 'Subscribe', 'Submit A Complaint', 'Work with us', 'Get in touch', 'Privacy Policy', 'FAQs', 'Contact Us'] and
                          not line.startswith('fda@') and
                          not line.startswith('©') and
                          'Food And Drugs Authority' not in line):
                        values.append(line)
                    
                    # Stop when we reach the end of the summary content
                    if line in ['Frequently Asked Questions', 'Subscribe']:
                        break
            
            # Match labels with values
            print(f"[DEBUG] Found {len(labels)} labels and {len(values)} values")
            print(f"[DEBUG] Labels: {labels}")
            print(f"[DEBUG] Values: {values[:5]}...")  # Show first 5 values
            
            # Check if we found meaningful structured data
            extracted_detailed_data = len(labels) > 0 and len(values) > 0
            
            # Map labels to values based on expected structure
            field_mapping = {
                'Date Recall was issued': 'date_recall_issued',
                'Product Name': 'product_name',
                'Product Type': 'product_type',
                'Manufacturer': 'manufacturer',
                'Recalling Firm': 'recalling_firm',
                'Batch(es)': 'batch_numbers',
                'Batches': 'batch_numbers',
                'Manufacturing Date': 'manufacturing_date',
                'Expiry Date': 'expiry_date',
                'Reason for Recall': 'reason_for_recall'
            }
            
            # Only override main table data if we found detailed data
            if extracted_detailed_data:
                for i, label in enumerate(labels):
                    if i < len(values) and label in field_mapping:
                        field_name = field_mapping[label]
                        value = values[i]
                        
                        if field_name == 'batch_numbers':
                            # Parse batch numbers into list
                            base_recall_data['batch_numbers'] = [b.strip() for b in value.replace(',', ' ').split() if b.strip()]
                        else:
                            base_recall_data[field_name] = value
                
                # Special handling for product_name override
                if base_recall_data['product_name'] and base_recall_data['product_name'].strip():
                    title = base_recall_data['product_name']
            else:
                print(f"[INFO] No detailed data found on page, using main table data for {product_name}")
                # Keep the main table data that was already initialized
                if main_table_data:
                    print(f"[DEBUG] Using main table data:")
                    print(f"[DEBUG]   Product: {base_recall_data['product_name']}")
                    print(f"[DEBUG]   Type: {base_recall_data['product_type']}")
                    print(f"[DEBUG]   Manufacturer: {base_recall_data['manufacturer']}")
                    print(f"[DEBUG]   Recalling Firm: {base_recall_data['recalling_firm']}")
                    print(f"[DEBUG]   Batch Numbers: {base_recall_data['batch_numbers']}")
                    print(f"[DEBUG]   Manufacturing Date: {base_recall_data['manufacturing_date']}")
                    print(f"[DEBUG]   Expiry Date: {base_recall_data['expiry_date']}")
                    base_recall_data['reason_for_recall'] = 'Information not available from detail page - using main table data'
        
        except Exception as e:
            print(f"[WARN] Error during structured extraction: {e}")
        
        # Strategy 2: Check for multi-product recall tables
        multi_product_data = []
        try:
            # Look for product details table (like the Morning Mills example)
            tables = driver.find_elements(By.TAG_NAME, "table")
            for table in tables:
                table_text = table.text
                if ('Product Description' in table_text or 'Batch Numbers' in table_text or 
                    'Manufacturing Dates' in table_text or 'Expiry Dates' in table_text):
                    
                    print(f"[INFO] Found multi-product table for {product_name}")
                    
                    # Handle pagination - select "All" entries if available
                    try:
                        # Find the select element for pagination
                        select_element = driver.find_element(By.CSS_SELECTOR, "select[name*='length'], select.length_menu")
                        from selenium.webdriver.support.ui import Select
                        select = Select(select_element)
                        
                        # Try to select "All" or the highest number available
                        options = [option.get_attribute('value') for option in select.options]
                        print(f"[INFO] Pagination options available: {options}")
                        
                        if 'All' in options or '-1' in options:
                            try:
                                select.select_by_value('-1')  # DataTables uses -1 for "All"
                            except:
                                select.select_by_visible_text('All')
                            print("[INFO] Selected 'All' entries")
                            time.sleep(2)  # Wait for table to update
                        elif options:
                            # Select the highest number available
                            highest = max([int(opt) for opt in options if opt.isdigit()])
                            select.select_by_value(str(highest))
                            print(f"[INFO] Selected {highest} entries")
                            time.sleep(2)
                            
                    except Exception as e:
                        print(f"[INFO] No pagination controls found or error selecting: {e}")
                    
                    # Re-get the table after pagination change
                    table = driver.find_element(By.TAG_NAME, "table")
                    
                    # Extract table rows
                    rows = table.find_elements(By.TAG_NAME, "tr")
                    print(f"[INFO] Table now has {len(rows)} rows (including header)")
                    headers = []
                    
                    for i, row in enumerate(rows):
                        cells = row.find_elements(By.TAG_NAME, "td")
                        if not cells:  # Header row might use th tags
                            cells = row.find_elements(By.TAG_NAME, "th")
                        
                        if i == 0:  # Header row
                            headers = [cell.text.strip() for cell in cells]
                            print(f"[DEBUG] Table headers: {headers}")
                        else:  # Data rows
                            if cells and len(cells) >= 2:
                                cell_data = [cell.text.strip() for cell in cells]
                                
                                # Create individual product record
                                product_data = base_recall_data.copy()
                                product_data['batch_numbers'] = []
                                
                                # Map table columns to product data
                                for j, header in enumerate(headers):
                                    if j < len(cell_data):
                                        value = cell_data[j]
                                        
                                        if 'Product Description' in header or 'Product Name' in header:
                                            product_data['product_name'] = value
                                        elif 'Batch' in header:
                                            if value and value != '-':
                                                product_data['batch_numbers'] = [value]
                                        elif 'Manufacturing' in header:
                                            product_data['manufacturing_date'] = value
                                        elif 'Expiry' in header:
                                            product_data['expiry_date'] = value
                                
                                if product_data['product_name'] and product_data['product_name'] != base_recall_data['product_name']:
                                    multi_product_data.append(product_data)
                                    print(f"[DEBUG] Added individual product: {product_data['product_name']}")
        
        except Exception as e:
            print(f"[WARN] Error extracting multi-product table: {e}")
        
        # Return either multi-product data or single product data
        if multi_product_data:
            print(f"[INFO] Found {len(multi_product_data)} individual products in multi-product recall")
            return multi_product_data, title
        else:
            return [base_recall_data], title
        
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

def setup_driver():
    """Setup Chrome WebDriver with proper options"""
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

def main():
    print("[INFO] Starting FDA scraper...")
    r = requests.get(FDA_URL)
    print("[INFO] Setting up Selenium WebDriver...")
    from selenium.webdriver.common.by import By
    driver = setup_driver()
    print("[INFO] Installing/finding ChromeDriver...")
    print("[INFO] Loading FDA page...")
    driver.get(FDA_URL)
    import time
    print("[INFO] Waiting for page to load...")
    time.sleep(5)
    print("[INFO] Finding table...")
    table = driver.find_element(By.ID, 'table_1')
    
    # Handle pagination on main recalls page - select "All" entries
    print("[INFO] Checking for pagination on main recalls page...")
    try:
        # Find the select element for pagination
        select_element = driver.find_element(By.CSS_SELECTOR, "select[name='table_1_length'], select.length_menu")
        from selenium.webdriver.support.ui import Select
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
    
    tbody = table.find_element(By.TAG_NAME, 'tbody')
    rows = tbody.find_elements(By.TAG_NAME, 'tr')
    print(f"[INFO] Found {len(rows)} recall entries to process...")
    
    # Extract all data first to avoid stale element references
    recalls_data = []
    for row in rows:
        cols = row.find_elements(By.TAG_NAME, 'td')
        if len(cols) < 4:
            continue
        
        # Extract all available columns
        date_recall_issued = cols[0].text.strip()
        product_name = cols[1].text.strip()
        product_type = cols[2].text.strip()
        manufacturer = cols[3].text.strip()
        
        # Extract additional columns if they exist (for full main table data)
        recalling_firm = cols[4].text.strip() if len(cols) > 4 else manufacturer
        batch_numbers = cols[5].text.strip() if len(cols) > 5 else ''
        manufacturing_date = cols[6].text.strip() if len(cols) > 6 else ''
        expiry_date = cols[7].text.strip() if len(cols) > 7 else ''
        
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
            'recalling_firm': recalling_firm,
            'batch_numbers': batch_numbers.split(',') if batch_numbers else [],
            'manufacturing_date': manufacturing_date,
            'expiry_date': expiry_date,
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
                recall_data_list, title = extract_recall_data(recall['href'], recall['product_name'], recall['date_recall_issued'], driver, recall)
                
                if recall_data_list:
                    pdf_files_created = []
                    
                    # Process each product (could be single or multiple products)
                    for idx, recall_data in enumerate(recall_data_list):
                        # Save to database
                        record_id = save_to_database(recall_data)
                        
                        # For multi-product recalls, create individual PDFs
                        if len(recall_data_list) > 1:
                            print(f"[INFO] Processing product {idx + 1}/{len(recall_data_list)}: {recall_data['product_name']}")
                        
                        # Generate clean PDF from structured data
                        html_content, pdf_filepath = save_summary_as_pdf(recall_data, recall_data['product_name'])
                        
                        if html_content and pdf_filepath:
                            # Generate the actual PDF file
                            final_pdf = generate_pdf_from_html(html_content, pdf_filepath, driver)
                            if final_pdf:
                                pdf_files_created.append(final_pdf)
                                if len(recall_data_list) > 1:
                                    print(f"[SUCCESS] Created individual PDF for {recall_data['product_name']}")
                                else:
                                    print(f"[SUCCESS] Created clean summary PDF for {recall_data['product_name']}")
                            else:
                                print(f"[WARN] Failed to generate PDF for {recall_data['product_name']}")
                        else:
                            print(f"[WARN] No clean data available for PDF generation: {recall_data['product_name']}")
                    
                    # Summary for multi-product recalls
                    if len(recall_data_list) > 1:
                        print(f"[SUCCESS] Multi-product recall processed: {len(recall_data_list)} individual products, {len(pdf_files_created)} PDFs created")
                    
                else:
                    print(f"[WARN] Failed to extract data for {recall['product_name']} ({recall['date_recall_issued']})")
                    print(f"[INFO] Falling back to main table data for {recall['product_name']}")
                    
                    # Create comprehensive recall data from main table information
                    fallback_data = {
                        'date_recall_issued': recall['date_recall_issued'],
                        'product_name': recall['product_name'], 
                        'product_type': recall['product_type'],
                        'manufacturer': recall['manufacturer'],
                        'recalling_firm': recall['recalling_firm'],
                        'batch_numbers': recall['batch_numbers'],
                        'manufacturing_date': recall['manufacturing_date'],
                        'expiry_date': recall['expiry_date'],
                        'reason_for_recall': 'Information not available from detail page'
                    }
                    
                    print(f"[DEBUG] Fallback data extracted from main table:")
                    print(f"[DEBUG]   Product: {fallback_data['product_name']}")
                    print(f"[DEBUG]   Type: {fallback_data['product_type']}")
                    print(f"[DEBUG]   Manufacturer: {fallback_data['manufacturer']}")
                    print(f"[DEBUG]   Recalling Firm: {fallback_data['recalling_firm']}")
                    print(f"[DEBUG]   Batch Numbers: {fallback_data['batch_numbers']}")
                    print(f"[DEBUG]   Manufacturing Date: {fallback_data['manufacturing_date']}")
                    print(f"[DEBUG]   Expiry Date: {fallback_data['expiry_date']}")
                    
                    # Save fallback data to database
                    record_id = save_to_database(fallback_data)
                    if record_id:
                        print(f"[SUCCESS] Saved comprehensive fallback data to database with ID: {record_id}")
                    
                    # Generate PDF with comprehensive main table data
                    html_content, pdf_filepath = save_summary_as_pdf(fallback_data, recall['product_name'])
                    if html_content and pdf_filepath:
                        final_pdf = generate_pdf_from_html(html_content, pdf_filepath, driver)
                        if final_pdf:
                            print(f"[SUCCESS] Created comprehensive fallback PDF for {recall['product_name']}")
                        else:
                            print(f"[WARN] Failed to generate fallback PDF for {recall['product_name']}")
                    else:
                        print(f"[WARN] Could not generate fallback PDF for {recall['product_name']}")
                    
            except Exception as e:
                print(f"[EXCEPTION] Error processing {recall['product_name']} ({recall['date_recall_issued']}): {e}")
                print(f"[INFO] Attempting fallback for exception case: {recall['product_name']}")
                
                try:
                    # Create comprehensive recall data from main table information
                    fallback_data = {
                        'date_recall_issued': recall['date_recall_issued'],
                        'product_name': recall['product_name'], 
                        'product_type': recall['product_type'],
                        'manufacturer': recall['manufacturer'],
                        'recalling_firm': recall['recalling_firm'],
                        'batch_numbers': recall['batch_numbers'],
                        'manufacturing_date': recall['manufacturing_date'],
                        'expiry_date': recall['expiry_date'],
                        'reason_for_recall': 'Information not available due to processing error'
                    }
                    
                    print(f"[DEBUG] Exception fallback data from main table:")
                    print(f"[DEBUG]   Product: {fallback_data['product_name']}")
                    print(f"[DEBUG]   Type: {fallback_data['product_type']}")
                    print(f"[DEBUG]   Manufacturer: {fallback_data['manufacturer']}")
                    print(f"[DEBUG]   Recalling Firm: {fallback_data['recalling_firm']}")
                    
                    # Save fallback data to database
                    record_id = save_to_database(fallback_data)
                    if record_id:
                        print(f"[SUCCESS] Saved comprehensive exception fallback data to database with ID: {record_id}")
                    
                    # Generate PDF with comprehensive main table data
                    html_content, pdf_filepath = save_summary_as_pdf(fallback_data, recall['product_name'])
                    if html_content and pdf_filepath:
                        final_pdf = generate_pdf_from_html(html_content, pdf_filepath, driver)
                        if final_pdf:
                            print(f"[SUCCESS] Created comprehensive exception fallback PDF for {recall['product_name']}")
                    
                except Exception as fallback_error:
                    print(f"[ERROR] Comprehensive fallback also failed for {recall['product_name']}: {fallback_error}")
                    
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
