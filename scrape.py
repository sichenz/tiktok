import csv
import time
import random
import re
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager
from selenium.common.exceptions import NoSuchElementException, TimeoutException, StaleElementReferenceException
from selenium_stealth import stealth

# --- Script Parameters ---
KEYWORD = 'labubu'
REGION = 'US'
MAX_PRODUCTS = 35
OUTPUT_FILENAME = f'{KEYWORD}_products.csv'

# Keywords that indicate relevance (more flexible than before)
RELEVANCE_KEYWORDS = ['labubu', 'pop mart', 'popmart', 'monsters', 'vinyl', 'blind box', 'plush']

# Keywords that indicate irrelevance
IRRELEVANT_KEYWORDS = [
    't-shirt', 'tshirt', 'shirt', 'clothing', 'apparel', 'hat', 'cap',
    'outdoor', 'fishing', 'tactical', 'belt', 'dragonfly', 'garden',
    'emergency', 'shooting', 'sand bag', 'solar fan', 'rod clip'
]

# CSV fieldnames for all the data we want to collect
CSV_FIELDNAMES = [
    'title_of_post', 'product_image', 'currency', 'price',
    'sold_count', 'discount', 'rating', 'review_count',
    'seller_name', 'seller_id', 'seller_tiktok_id', 'url'
]

def setup_driver():
    """Sets up a stealth-configured Selenium Chrome WebDriver with enhanced anti-detection."""
    chrome_options = Options()
    
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--disable-dev-shm-usage")
    chrome_options.add_argument("--disable-blink-features=AutomationControlled")
    chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
    chrome_options.add_experimental_option('useAutomationExtension', False)
    chrome_options.add_argument("--disable-extensions")
    chrome_options.add_argument("--disable-plugins-discovery")
    chrome_options.add_argument("--start-maximized")
    
    user_agents = [
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/109.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/108.0.0.0 Safari/537.36",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/112.0.0.0 Safari/537.36"
    ]
    chrome_options.add_argument(f'user-agent={random.choice(user_agents)}')

    driver = webdriver.Chrome(service=ChromeService(ChromeDriverManager().install()), options=chrome_options)
    
    stealth(driver,
            languages=["en-US", "en"],
            vendor="Google Inc.",
            platform="Win32",
            webgl_vendor="Intel Inc.",
            renderer="Intel Iris OpenGL Engine",
            fix_hairline=True,
            )
            
    return driver

def is_relevant_product(title, url, text_content):
    """Smart relevance check - more lenient than before but still filters obvious irrelevant items."""
    combined_text = f"{title} {url} {text_content}".lower()
    
    # Strong indicators of irrelevance (definitely exclude)
    strong_irrelevant = ['t-shirt', 'tshirt', 'clothing', 'apparel', 'outdoor gear', 
                        'fishing', 'tactical', 'emergency', 'solar fan', 'garden decor']
    
    if any(term in combined_text for term in strong_irrelevant):
        return False
    
    # If we're past product 30 and don't see labubu-related terms, be more strict
    has_labubu_terms = any(term in combined_text for term in ['labubu', 'pop mart', 'monsters', 'vinyl'])
    
    return has_labubu_terms

def safe_get_element_data(element, method, *args, retries=3):
    """Safely get data from element with retry logic for stale elements."""
    for attempt in range(retries):
        try:
            if method == 'text':
                return element.text
            elif method == 'attribute':
                return element.get_attribute(args[0])
            elif method == 'find_element':
                return element.find_element(args[0], args[1])
            elif method == 'find_elements':
                return element.find_elements(args[0], args[1])
        except StaleElementReferenceException:
            if attempt < retries - 1:
                time.sleep(0.5)
                continue
            else:
                return None
        except Exception:
            return None
    return None

def extract_comprehensive_product_data(driver, element_info, product_number):
    """
    Back to basics: use the original extraction logic but with better relevance filtering.
    """
    try:
        url = element_info.get('url', '')
        element_text = element_info.get('text_content', '')
        
        # Initialize product data
        product_data = {
            'title_of_post': '',
            'product_image': '',
            'currency': '',
            'price': '',
            'sold_count': '',
            'discount': '',
            'rating': '',
            'review_count': '',
            'seller_name': '',
            'seller_id': '',
            'seller_tiktok_id': '',
            'url': url
        }
        
        # Try to re-find the element to get fresh data
        fresh_element = None
        if element_info.get('xpath'):
            try:
                fresh_element = driver.find_element(By.XPATH, element_info['xpath'])
            except:
                pass
        
        # Title extraction - back to original logic but improved
        title_candidates = []
        
        # From URL
        if '/pdp/' in url:
            url_parts = url.split('/')
            for part in url_parts:
                if len(part) > 10 and any(char.isalpha() for char in part):
                    clean_title = part.replace('-', ' ').replace('%20', ' ').replace('%E7%9B%B2%E7%9B%92', 'Blind Box').title()
                    if len(clean_title) > 15:
                        title_candidates.append(clean_title)
        
        # From element text - more aggressive parsing
        if element_text:
            lines = element_text.split('\n')
            for line in lines:
                line = line.strip()
                if (len(line) > 10 and 
                    not line.startswith('$') and 
                    not re.match(r'^\d+', line) and
                    not line.lower() in ['sold', 'reviews', 'rating']):
                    title_candidates.append(line)
        
        # From fresh element if available
        if fresh_element:
            try:
                # Try various title extraction methods
                title_methods = [
                    lambda: fresh_element.get_attribute('title'),
                    lambda: fresh_element.get_attribute('aria-label'),
                    lambda: fresh_element.find_element(By.CSS_SELECTOR, 'img').get_attribute('alt'),
                ]
                
                for method in title_methods:
                    try:
                        result = method()
                        if result and len(result.strip()) > 5:
                            title_candidates.append(result.strip())
                    except:
                        continue
            except:
                pass
        
        # Select best title - prefer labubu-related ones
        if title_candidates:
            labubu_titles = [t for t in title_candidates if any(kw.lower() in t.lower() for kw in RELEVANCE_KEYWORDS)]
            if labubu_titles:
                product_data['title_of_post'] = labubu_titles[0][:150]
            else:
                product_data['title_of_post'] = title_candidates[0][:150]
        else:
            product_data['title_of_post'] = f"Labubu Product {product_number}"
        
        # Extract image URL - simplified approach
        if fresh_element:
            try:
                img_selectors = ['img', 'picture img']
                for selector in img_selectors:
                    try:
                        img_element = fresh_element.find_element(By.CSS_SELECTOR, selector)
                        img_src = img_element.get_attribute('src') or img_element.get_attribute('data-src')
                        if img_src and 'http' in img_src:
                            product_data['product_image'] = img_src
                            break
                    except:
                        continue
            except:
                pass
        
        # Price extraction - back to original working patterns but enhanced
        all_text = element_text
        if fresh_element:
            try:
                all_text = all_text + " " + fresh_element.text
            except:
                pass
        
        price_patterns = [
            r'\$(\d+(?:,\d{3})*(?:\.\d{2})?)',  # $12.99, $1,299.00
            r'(\d+(?:,\d{3})*(?:\.\d{2})?)\s*USD',  # 12.99 USD  
            r'US\$(\d+(?:,\d{3})*(?:\.\d{2})?)',  # US$12.99
        ]
        
        for pattern in price_patterns:
            match = re.search(pattern, all_text)
            if match:
                product_data['currency'] = 'USD'
                product_data['price'] = match.group(1)
                break
        
        # Sold count extraction
        sold_patterns = [
            r'(\d+(?:,\d{3})*)\s*sold',
            r'(\d+(?:\.\d+)?k?)\s*sold',
            r'sold:?\s*(\d+(?:,\d{3})*)',
        ]
        
        for pattern in sold_patterns:
            match = re.search(pattern, all_text, re.IGNORECASE)
            if match:
                sold_value = match.group(1)
                if 'k' in sold_value.lower():
                    try:
                        num = float(sold_value.lower().replace('k', ''))
                        sold_value = str(int(num * 1000))
                    except:
                        pass
                product_data['sold_count'] = sold_value
                break
        
        # Rating extraction
        rating_patterns = [
            r'(\d+\.?\d*)\s*(?:stars?|⭐|★)',
            r'rating:?\s*(\d+\.?\d*)',
            r'(\d+\.?\d*)\s*/\s*5',
        ]
        
        for pattern in rating_patterns:
            match = re.search(pattern, all_text, re.IGNORECASE)
            if match:
                try:
                    rating_val = float(match.group(1))
                    if 0 <= rating_val <= 5:
                        product_data['rating'] = str(rating_val)
                        break
                except:
                    continue
        
        # Review count extraction
        review_patterns = [
            r'(\d+(?:,\d{3})*)\s*reviews?',
            r'(\d+(?:\.\d+)?k?)\s*reviews?',
            r'reviews?:?\s*(\d+(?:,\d{3})*)',
        ]
        
        for pattern in review_patterns:
            match = re.search(pattern, all_text, re.IGNORECASE)
            if match:
                review_value = match.group(1)
                if 'k' in review_value.lower():
                    try:
                        num = float(review_value.lower().replace('k', ''))
                        review_value = str(int(num * 1000))
                    except:
                        pass
                product_data['review_count'] = review_value
                break
        
        # Discount extraction
        discount_patterns = [
            r'(\d+)%\s*off',
            r'save\s*(\d+)%',
            r'(\d+)%\s*discount',
            r'-(\d+)%'
        ]
        
        for pattern in discount_patterns:
            match = re.search(pattern, all_text, re.IGNORECASE)
            if match:
                product_data['discount'] = match.group(1) + '%'
                break
        
        # Seller extraction - back to original approach
        # From URL
        if '/@' in url:
            try:
                tiktok_id = url.split('/@')[1].split('/')[0].split('?')[0]
                product_data['seller_tiktok_id'] = tiktok_id
                product_data['seller_name'] = tiktok_id
            except:
                pass
        
        # From element text - look at the end of lines for seller info
        if not product_data['seller_name'] and element_text:
            lines = element_text.split('\n')
            for line in lines:
                line = line.strip()
                # Seller name often appears as the last meaningful line
                if (len(line) > 2 and len(line) < 50 and 
                    not '$' in line and 
                    not any(word in line.lower() for word in ['sold', 'review', 'rating', 'discount']) and
                    not line.replace('.', '').replace(',', '').isdigit()):
                    # This might be a seller name
                    product_data['seller_name'] = line
        
        # Try to get missing data from product page for products with actual URLs
        if (not product_data.get('price') or not product_data.get('seller_name')) and '/pdp/' in url:
            try:
                current_url = driver.current_url
                
                # Only visit product page if we have a real product URL (not generic searches)
                if not any(generic in url.lower() for generic in ['search', 'category', 'filter']):
                    if product_number <= 15:  # Visit product pages for first 15 products
                        print(f"  📍 Visiting product page for additional data...")
                    
                    driver.get(url)
                    time.sleep(4)  # Wait for dynamic content to load
                    
                    # Wait for page elements to load
                    try:
                        WebDriverWait(driver, 10).until(
                            lambda d: d.find_element(By.TAG_NAME, "body")
                        )
                    except:
                        pass
                    
                    page_source = driver.page_source
                    
                    # More comprehensive price extraction from product page
                    if not product_data.get('price'):
                        enhanced_price_patterns = [
                            r'"price":\s*"(\d+(?:\.\d{2})?)"',  # JSON price
                            r'price["\']:\s*["\']?(\d+(?:\.\d{2})?)["\']?',  # Various price formats
                            r'\$(\d+(?:,\d{3})*(?:\.\d{2})?)',  # $12.99
                            r'USD\s*(\d+(?:\.\d{2})?)',  # USD 12.99
                            r'Price:\s*\$?(\d+(?:\.\d{2})?)',  # Price: 12.99
                            r'data-price["\']?\s*[:=]\s*["\']?(\d+(?:\.\d{2})?)',  # data-price
                        ]
                        
                        for pattern in enhanced_price_patterns:
                            match = re.search(pattern, page_source, re.IGNORECASE)
                            if match:
                                price_val = match.group(1).replace(',', '')
                                try:
                                    float(price_val)  # Validate it's a number
                                    product_data['currency'] = 'USD'
                                    product_data['price'] = price_val
                                    break
                                except:
                                    continue
                    
                    # Enhanced seller extraction from product page
                    if not product_data.get('seller_name'):
                        seller_page_patterns = [
                            r'"seller":\s*"([^"]{3,50})"',  # JSON seller
                            r'"shop_name":\s*"([^"]{3,50})"',  # JSON shop name
                            r'Sold by:?\s*([^<>\n\r]{3,50})',
                            r'Shop:?\s*([^<>\n\r]{3,50})',
                            r'Store:?\s*([^<>\n\r]{3,50})',
                            r'Brand:?\s*([^<>\n\r]{3,50})',
                            r'data-seller["\']?\s*[:=]\s*["\']([^"\']{3,50})["\']',
                        ]
                        
                        for pattern in seller_page_patterns:
                            match = re.search(pattern, page_source, re.IGNORECASE)
                            if match:
                                seller_name = match.group(1).strip()
                                seller_name = re.sub(r'<[^>]*>', '', seller_name)  # Remove HTML
                                seller_name = re.sub(r'[^\w\s\-\.]', '', seller_name)  # Clean special chars
                                if 2 <= len(seller_name) <= 50:
                                    product_data['seller_name'] = seller_name
                                    break
                    
                    # Try to get additional data while we're on the product page
                    if not product_data.get('sold_count'):
                        sold_page_patterns = [
                            r'"sold_count":\s*"?(\d+)"?',
                            r'(\d+(?:,\d{3})*)\s*sold',
                            r'sold[:\s]*(\d+(?:,\d{3})*)',
                        ]
                        for pattern in sold_page_patterns:
                            match = re.search(pattern, page_source, re.IGNORECASE)
                            if match:
                                product_data['sold_count'] = match.group(1).replace(',', '')
                                break
                    
                    if not product_data.get('rating'):
                        rating_page_patterns = [
                            r'"rating":\s*"?(\d+\.?\d*)"?',
                            r'rating[:\s]*(\d+\.?\d*)',
                            r'(\d+\.?\d*)\s*(?:stars?|⭐)',
                        ]
                        for pattern in rating_page_patterns:
                            match = re.search(pattern, page_source, re.IGNORECASE)
                            if match:
                                try:
                                    rating_val = float(match.group(1))
                                    if 0 <= rating_val <= 5:
                                        product_data['rating'] = str(rating_val)
                                        break
                                except:
                                    continue
                    
                    # Navigate back
                    driver.get(current_url)
                    time.sleep(2)
                
            except Exception as e:
                if product_number <= 15:
                    print(f"    ⚠️ Could not get additional data from product page: {e}")
        
        return product_data
        
    except Exception as e:
        print(f"Error in extract_comprehensive_product_data: {e}")
        return None

def collect_element_info(driver):
    """Enhanced element collection with better filtering for actual product elements."""
    element_infos = []
    
    # Use the original selectors that were working
    selectors_to_try = [
        'a[href*="/shop/pdp/"]',  # Primary selector for TikTok Shop products
        'a[href*="/product/"]',
        'a[href*="/item/"]',
        'a[href*="item_id"]',
    ]
    
    # Secondary selectors if primary ones don't work
    secondary_selectors = [
        'div[data-e2e*="product"] a',
        'div[data-testid*="product"] a',
        '[data-e2e*="mall-product"] a',
        '[data-e2e*="shop-product"] a',
        'div[class*="product"] a',
        'div[class*="card"] a',
        'div[class*="item"] a'
    ]
    
    all_elements = []
    
    # Try primary selectors first
    for selector in selectors_to_try:
        try:
            elements = driver.find_elements(By.CSS_SELECTOR, selector)
            all_elements.extend(elements)
            if elements:
                print(f"  ✅ Found {len(elements)} elements with primary selector: {selector}")
        except:
            continue
    
    # If we don't have enough elements, try secondary selectors
    if len(all_elements) < 20:
        for selector in secondary_selectors:
            try:
                elements = driver.find_elements(By.CSS_SELECTOR, selector)
                all_elements.extend(elements)
            except:
                continue
    
    # If still not enough, try all links as fallback
    if len(all_elements) < 10:
        all_links = driver.find_elements(By.TAG_NAME, 'a')
        for link in all_links:
            try:
                href = link.get_attribute('href')
                if href and any(indicator in href.lower() for indicator in ['/shop/pdp/', '/product/', '/item/', 'item_id']):
                    all_elements.append(link)
            except:
                continue
    
    print(f"  Found {len(all_elements)} total product elements")
    
    # Remove duplicates and filter out obvious non-products
    seen_hrefs = set()
    unique_elements = []
    for element in all_elements:
        try:
            href = element.get_attribute('href')
            if not href or href in seen_hrefs:
                continue
                
            # Filter out obvious non-product URLs
            if any(exclude in href.lower() for exclude in [
                'search?', 'category', 'filter', 'sort', 'page=', 
                'javascript:', 'mailto:', '#', 'tel:'
            ]):
                continue
                
            seen_hrefs.add(href)
            unique_elements.append(element)
        except:
            continue
    
    print(f"  Unique product elements: {len(unique_elements)}")
    
    # Collect info from elements with better error handling
    for element in unique_elements:
        try:
            href = safe_get_element_data(element, 'attribute', 'href')
            if not href:
                continue
                
            text_content = safe_get_element_data(element, 'text')
            if not text_content:
                text_content = ""
            
            # Skip elements that are clearly just navigation or categories
            if (len(text_content.strip()) < 5 or 
                text_content.lower() in ['home', 'shop', 'cart', 'profile', 'search']):
                continue
            
            # Get xpath for later reference
            xpath = None
            try:
                xpath = driver.execute_script(
                    "function getElementXPath(element) {"
                    "  if (element.id !== '') {"
                    "    return '//*[@id=\"' + element.id + '\"]';"
                    "  }"
                    "  if (element === document.body) {"
                    "    return '/html/body';"
                    "  }"
                    "  var ix = 0;"
                    "  var siblings = element.parentNode.childNodes;"
                    "  for (var i = 0; i < siblings.length; i++) {"
                    "    var sibling = siblings[i];"
                    "    if (sibling === element) {"
                    "      return getElementXPath(element.parentNode) + '/' + element.tagName.toLowerCase() + '[' + (ix + 1) + ']';"
                    "    }"
                    "    if (sibling.nodeType === 1 && sibling.tagName === element.tagName) {"
                    "      ix++;"
                    "    }"
                    "  }"
                    "}"
                    "return getElementXPath(arguments[0]);", element)
            except:
                xpath = None
            
            element_info = {
                'url': href,
                'text_content': text_content,
                'xpath': xpath
            }
            
            element_infos.append(element_info)
            
        except Exception as e:
            continue
    
    print(f"  Valid product elements collected: {len(element_infos)}")
    return element_infos

def scrape_products(driver, keyword, region, max_products):
    """Enhanced scraping with smart relevance filtering applied at extraction time."""
    base_url = f"https://www.tiktok.com/shop/s/{keyword}?source=ecommerce_mall&enter_from=ecommerce_mall&enter_method=search"
    print(f"Navigating to: {base_url}")
    driver.get(base_url)
    
    products_data = []
    processed_urls = set()
    irrelevant_count = 0

    try:
        wait = WebDriverWait(driver, 30)
        
        print("Waiting for page to load...")
        time.sleep(10)
        
        current_url = driver.current_url
        print(f"Current URL: {current_url}")
        print(f"Page title: {driver.title}")
        
        scroll_attempts = 0
        max_scroll_attempts = 15
        consecutive_empty_scrolls = 0
        
        while (len(products_data) < max_products and 
               scroll_attempts < max_scroll_attempts and 
               consecutive_empty_scrolls < 3):
            
            print(f"\n--- Scroll attempt {scroll_attempts + 1} ---")
            
            # Collect element information
            element_infos = collect_element_info(driver)
            
            new_products_this_scroll = 0
            
            for element_info in element_infos:
                if len(products_data) >= max_products:
                    break
                    
                url = element_info.get('url', '')
                if not url or url in processed_urls:
                    continue
                
                processed_urls.add(url)
                
                # Extract product data first, then check relevance
                product_data = extract_comprehensive_product_data(driver, element_info, len(products_data) + 1)
                
                if product_data and product_data.get('title_of_post'):
                    title = product_data['title_of_post']
                    text_content = element_info.get('text_content', '')
                    
                    # Apply smart relevance filtering
                    if (is_relevant_product(title, url, text_content) or 
                        len(products_data) < 30 or  # Allow first 30 regardless
                        any(kw in title.lower() for kw in ['labubu', 'pop mart', 'monsters'])):  # Always allow core keywords
                        
                        products_data.append(product_data)
                        price = product_data.get('price', 'N/A')
                        seller = product_data.get('seller_name', 'N/A')
                        print(f"  ✅ Scraped ({len(products_data)}/{max_products}): {title[:60]}... | ${price} | {seller}")
                        new_products_this_scroll += 1
                    else:
                        irrelevant_count += 1
                        print(f"  🚫 Filtered irrelevant ({irrelevant_count}): {title[:60]}...")
                else:
                    print(f"  ❌ Failed to extract data from: {url[:60]}...")
            
            if new_products_this_scroll == 0:
                consecutive_empty_scrolls += 1
                print(f"No new products found (empty scroll #{consecutive_empty_scrolls})")
            else:
                consecutive_empty_scrolls = 0
                print(f"Found {new_products_this_scroll} new products this scroll")
            
            # Try to load more content
            load_more_success = False
            
            # Try clicking load more buttons
            load_more_selectors = [
                'button:contains("View more")',
                'button:contains("Load more")',
                'button:contains("Show more")',
                'div:contains("View more")',
            ]
            
            for selector in load_more_selectors:
                try:
                    if 'contains' in selector:
                        button_text = selector.split(':contains("')[1].split('")')[0]
                        xpath_selector = f"//button[contains(translate(text(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), '{button_text.lower()}')]"
                        button = driver.find_element(By.XPATH, xpath_selector)
                    else:
                        button = driver.find_element(By.CSS_SELECTOR, selector)
                    
                    if button and button.is_displayed() and button.is_enabled():
                        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", button)
                        time.sleep(1)
                        button.click()
                        print(f"✅ Clicked load more button")
                        load_more_success = True
                        time.sleep(random.uniform(3, 5))
                        break
                except:
                    continue
            
            if not load_more_success:
                # Scroll down as fallback
                print("No load more button found, scrolling...")
                driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
                time.sleep(random.uniform(3, 5))
            
            scroll_attempts += 1

        print(f"\nScraping completed after {scroll_attempts} scroll attempts.")
        print(f"Total products found: {len(products_data)}")
        print(f"Filtered out {irrelevant_count} irrelevant products")

    except Exception as e:
        print(f"An unexpected error occurred during scraping: {e}")
        import traceback
        traceback.print_exc()
        
    return products_data[:max_products]

def save_to_csv(data, filename):
    """Saves the scraped data to a CSV file with enhanced reporting."""
    if not data:
        print("No products to save.")
        return
        
    with open(filename, 'w', newline='', encoding='utf-8') as file:
        writer = csv.DictWriter(file, fieldnames=CSV_FIELDNAMES)
        writer.writeheader()
        writer.writerows(data)
    print(f"\n✅ Successfully saved {len(data)} products to {filename}")
    
    # Enhanced data collection summary
    print("\n📊 Data collection summary:")
    
    for field in CSV_FIELDNAMES:
        non_empty_count = sum(1 for item in data if item.get(field, '').strip())
        percentage = (non_empty_count / len(data)) * 100 if data else 0
        
        status_icon = "✅" if percentage > 80 else "⚠️" if percentage > 50 else "❌"
        print(f"  {status_icon} {field}: {non_empty_count}/{len(data)} ({percentage:.1f}%)")
    
    # Sample of collected data
    print("\n📋 Sample collected data:")
    for i, product in enumerate(data[:3]):
        print(f"\n  Product {i+1}:")
        for field, value in product.items():
            if value:
                display_value = value[:50] + "..." if len(str(value)) > 50 else value
                print(f"    {field}: {display_value}")

if __name__ == "__main__":
    driver = setup_driver()
    try:
        scraped_data = scrape_products(driver, KEYWORD, REGION, MAX_PRODUCTS)
        save_to_csv(scraped_data, OUTPUT_FILENAME)
        
    finally:
        print("\n🔒 Closing the browser.")
        driver.quit()