import os
import csv
import time
from urllib.parse import urlparse, parse_qs
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.common.action_chains import ActionChains
from webdriver_manager.chrome import ChromeDriverManager
from multiprocessing import Process, Lock

# Keyword list (divided across processes)
keywords = [

     'Real estate'
]


OUTPUT_FILE = "advertisers_streamed.csv"
HEADERS = ['Keyword', 'Advertiser', 'Website', 'Profile Link']

LOCK = Lock()

def extract_clean_url(fb_redirect_url):
    parsed = urlparse(fb_redirect_url)
    query = parse_qs(parsed.query)
    return query.get('u', [None])[0]

def get_external_links(driver):
    anchors = driver.find_elements(
        By.XPATH, '//a[contains(@href, "l.facebook.com/l.php?u=") and @rel="nofollow noreferrer"]'
    )
    return set(a.get_attribute('href') for a in anchors)

def write_row_to_csv(row, lock: Lock):
    with lock:
        file_exists = os.path.isfile(OUTPUT_FILE)
        with open(OUTPUT_FILE, 'a', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(HEADERS)
            writer.writerow(row)

def scrape_keywords(sub_keywords, lock):
    options = Options()
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-dev-shm-usage')
    options.add_argument('--disable-blink-features=AutomationControlled')
    options.add_argument('--start-maximized')
    options.add_argument('--headless')  # Optional

    driver = webdriver.Chrome(service=ChromeService(ChromeDriverManager().install()), options=options)

    for keyword in sub_keywords:
        print(f"\n🔍 [{keyword}] Scraping started...")
        url = f"https://www.facebook.com/ads/library/?active_status=active&ad_type=housing_ads&country=US&content_languages[0]=en&q={keyword}&start_date[min]=2019-07-30&start_date[max]"
        driver.get(url)
        time.sleep(8)

        seen = set()
        processed = set()
        last_count = 0
        stall_count = 0

        while stall_count < 5:
            spans = driver.find_elements(By.XPATH, '//span[contains(text(), "Sponsored")]')
            new_ads = [s for s in spans if s.id not in processed]

            if not new_ads:
                stall_count += 1
                driver.execute_script("window.scrollBy(0, 2000)")
                time.sleep(2)
                continue

            for span in new_ads:
                try:
                    ad_block = span.find_element(By.XPATH, './../../../../../../../..')
                    profile_link_elem = ad_block.find_element(By.XPATH, './/a[contains(@href, "facebook.com/") and @target="_blank"]')
                    advertiser_name = profile_link_elem.text.strip()
                    if not advertiser_name or advertiser_name in seen:
                        processed.add(span.id)
                        continue

                    before_links = get_external_links(driver)
                    ActionChains(driver).move_to_element(profile_link_elem).pause(2).perform()
                    time.sleep(1.5)
                    after_links = get_external_links(driver)
                    new_links = after_links - before_links

                    external_url = "N/A"
                    profile_url = profile_link_elem.get_attribute("href")

                    if new_links:
                        raw_url = list(new_links)[0]
                        external_url = extract_clean_url(raw_url) or "N/A"

                    seen.add(advertiser_name)
                    write_row_to_csv([keyword, advertiser_name, external_url, profile_url], lock)
                    print(f"✅ [{keyword}] {advertiser_name}: {external_url} | {profile_url}")


                    processed.add(span.id)
                except Exception:
                    continue

            driver.execute_script("window.scrollBy(0, 2000)")
            time.sleep(2)

    driver.quit()

def run_parallel_scrapers():
    if os.path.exists(OUTPUT_FILE):
        os.remove(OUTPUT_FILE)

    num_processes = 4
    chunks = [keywords[i::num_processes] for i in range(num_processes)]
    processes = []

    for chunk in chunks:
        p = Process(target=scrape_keywords, args=(chunk, LOCK))
        p.start()
        processes.append(p)

    for p in processes:
        p.join()

    print(f"\n📦 All scraping done. Results saved to '{OUTPUT_FILE}'.")

if __name__ == '__main__':
    run_parallel_scrapers()
