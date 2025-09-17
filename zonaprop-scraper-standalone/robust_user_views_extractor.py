#!/usr/bin/env python3
import pandas as pd
import cloudscraper
import re
from bs4 import BeautifulSoup
from tqdm import tqdm
import time
import random
from datetime import datetime
import os
import requests

def create_robust_scraper():
    """Create a cloudscraper with better error handling and delays"""
    scraper = cloudscraper.create_scraper(
        delay=45,  # Increased delay
        browser={
            'browser': 'chrome',
            'platform': 'windows',
            'desktop': True
        }
    )
    return scraper

def extract_user_views_batch(df, batch_size=50, start_index=0, max_retries=3, base_delay=60):
    """Extract user views in smaller batches with robust error handling"""
    scraper = create_robust_scraper()
    resultados = []
    
    total_properties = len(df)
    end_index = min(start_index + batch_size, total_properties)
    
    print(f"Processing batch: properties {start_index} to {end_index-1} out of {total_properties}")
    
    for idx, (index, row) in enumerate(tqdm(df.iloc[start_index:end_index].iterrows(), 
                                           desc=f"Batch {start_index}-{end_index}", 
                                           total=end_index-start_index)):
        url = row['listing_url']
        success = False
        retry_count = 0
        
        while not success and retry_count < max_retries:
            try:
                # Add random delay between requests
                delay = base_delay + random.uniform(10, 30)
                if retry_count > 0:
                    delay *= (retry_count + 1)  # Exponential backoff
                    print(f"Retry {retry_count + 1} for property {index}, waiting {delay:.1f}s")
                
                time.sleep(delay)
                
                res = scraper.get(url, timeout=30)
                
                if res.status_code == 200:
                    soup = BeautifulSoup(res.text, 'html.parser')
                    script = soup.find('script', string=re.compile(r'usersViews\s*=\s*\d+|antiquity\s*=\s*\''))

                    if script:
                        # Extract user views
                        match_users_views = re.search(r'usersViews\s*=\s*(\d+)', script.string)
                        users_views = int(match_users_views.group(1)) if match_users_views else 0

                        # Extract antiquity
                        match_antiquity = re.search(r"antiquity\s*=\s*'Publicado hace (\d+) días'", script.string)
                        if match_antiquity:
                            antiquity = int(match_antiquity.group(1))
                        elif 'Publicado hoy' in script.string:
                            antiquity = 0
                        elif 'Publicado desde ayer' in script.string:
                            antiquity = 1
                        else:
                            antiquity = 0
                    else:
                        users_views = 0
                        antiquity = 0

                    # Calculate views per day
                    if isinstance(users_views, int) and isinstance(antiquity, int) and antiquity != 0:
                        views_per_day = users_views / antiquity
                    else:
                        views_per_day = 0

                    resultados.append({
                        'listing_url': url,
                        'user_views': users_views,
                        'days': antiquity,
                        'views_per_day': int(views_per_day)
                    })
                    
                    success = True
                    
                elif res.status_code == 410:
                    print(f"Property {index}: 410 Gone - Property may have been removed")
                    # Add record with 0 views for removed properties
                    resultados.append({
                        'listing_url': url,
                        'user_views': 0,
                        'days': 0,
                        'views_per_day': 0
                    })
                    success = True
                    
                elif res.status_code == 429:
                    print(f"Rate limited (429). Waiting longer...")
                    retry_count += 1
                    time.sleep(120 + random.uniform(30, 60))  # Wait 2-3 minutes
                    
                else:
                    print(f"Property {index}: HTTP {res.status_code}")
                    retry_count += 1
                    
            except (requests.exceptions.ConnectionError, 
                    requests.exceptions.Timeout,
                    requests.exceptions.RequestException) as e:
                print(f"Connection error for property {index}: {e}")
                retry_count += 1
                time.sleep(delay * 2)  # Double the delay on connection errors
                
            except Exception as e:
                print(f"Unexpected error for property {index}: {e}")
                retry_count += 1
        
        if not success:
            print(f"Failed to get data for property {index} after {max_retries} retries")
            # Add record with 0 views for failed properties
            resultados.append({
                'listing_url': url,
                'user_views': 0,
                'days': 0,
                'views_per_day': 0
            })

    return pd.DataFrame(resultados)

def process_user_views_in_batches(csv_file_path, batch_size=25, start_from_batch=0):
    """Process user views extraction in manageable batches"""
    
    # Load the main dataset
    print(f"Loading dataset from: {csv_file_path}")
    df = pd.read_csv(csv_file_path)
    print(f"Loaded {len(df)} properties")
    
    # Create output directory
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_dir = f"processed/user_views_extraction_{timestamp}"
    os.makedirs(output_dir, exist_ok=True)
    
    total_batches = (len(df) + batch_size - 1) // batch_size
    all_results = []
    
    print(f"Will process {total_batches} batches of {batch_size} properties each")
    print(f"Starting from batch {start_from_batch}")
    
    for batch_num in range(start_from_batch, total_batches):
        start_index = batch_num * batch_size
        
        print(f"\n=== BATCH {batch_num + 1}/{total_batches} ===")
        
        try:
            batch_results = extract_user_views_batch(
                df, 
                batch_size=batch_size, 
                start_index=start_index,
                max_retries=3,
                base_delay=90  # Increased base delay
            )
            
            # Save batch results immediately
            batch_filename = f"{output_dir}/batch_{batch_num:03d}_views.csv"
            batch_results.to_csv(batch_filename, index=False)
            print(f"Saved batch {batch_num + 1} to: {batch_filename}")
            
            all_results.append(batch_results)
            
            # Save progress checkpoint
            if all_results:
                combined_so_far = pd.concat(all_results, ignore_index=True)
                checkpoint_file = f"{output_dir}/checkpoint_up_to_batch_{batch_num:03d}.csv"
                combined_so_far.to_csv(checkpoint_file, index=False)
                print(f"Checkpoint saved: {checkpoint_file} ({len(combined_so_far)} properties)")
            
            # Longer delay between batches
            if batch_num < total_batches - 1:
                wait_time = 300 + random.uniform(60, 120)  # 5-7 minutes
                print(f"Waiting {wait_time/60:.1f} minutes before next batch...")
                time.sleep(wait_time)
                
        except Exception as e:
            print(f"Error in batch {batch_num + 1}: {e}")
            print("Continuing with next batch...")
            continue
    
    # Combine all results
    if all_results:
        final_results = pd.concat(all_results, ignore_index=True)
        final_file = f"{output_dir}/all_user_views_complete.csv"
        final_results.to_csv(final_file, index=False)
        
        print(f"\n🎉 USER VIEWS EXTRACTION COMPLETE!")
        print(f"✅ Total properties processed: {len(final_results)}")
        print(f"✅ Properties with views > 0: {(final_results['user_views'] > 0).sum()}")
        print(f"✅ Final file: {final_file}")
        
        return final_results
    
    else:
        print("❌ No results collected")
        return pd.DataFrame()

if __name__ == "__main__":
    # Path to the main dataset
    csv_path = "processed/zonaprop_cordoba_20250916_133147/zonaprop_listings.csv"
    
    print("🔄 Starting robust user views extraction...")
    print("This will process properties in small batches with error handling")
    print("You can resume from any batch if the process is interrupted")
    
    # Start processing (you can change start_from_batch to resume)
    results = process_user_views_in_batches(
        csv_file_path=csv_path,
        batch_size=20,  # Smaller batches
        start_from_batch=0  # Change this to resume from a specific batch
    )