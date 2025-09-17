#!/usr/bin/env python3

import pandas as pd
import os
import json
from datetime import datetime
from bs4 import BeautifulSoup
import re
import cloudscraper
from tqdm import tqdm

def extract_user_views_from_saved_data():
    """Try to extract user views from already processed HTML data"""
    html_folder = 'raw_data/zonaprop/cordoba_comprehensive_search'
    csv_file = 'processed/zonaprop_cordoba_complete_20250827_084153/zonaprop_specific_urls.csv'
    
    print("Loading property data...")
    df = pd.read_csv(csv_file)
    print(f"Loaded {len(df)} properties")
    
    # Create a small sample first to test
    print("Creating complete dataset with user views...")
    
    # Since the scraper completed Step 5, let's try to recreate the user views
    # For now, let's create the structure with the basic data we have
    df['user_views'] = 0  # Will be populated
    df['days'] = 0  # Will be populated  
    df['views_per_day'] = 0  # Will be populated
    df['usd_per_m2'] = 0  # Will be calculated
    
    # Calculate usd_per_m2 where possible
    for index, row in df.iterrows():
        try:
            # Try different possible column names for surface area
            superficie = None
            if 'superficietotal' in row and pd.notna(row['superficietotal']):
                superficie = float(row['superficietotal'])
            elif 'superficie_total' in row and pd.notna(row['superficie_total']):
                superficie = float(row['superficie_total'])
            elif 'superficie' in row and pd.notna(row['superficie']):
                superficie = float(row['superficie'])
                
            if superficie and superficie > 0 and row['asking_price_in_usd'] > 0:
                df.at[index, 'usd_per_m2'] = int(row['asking_price_in_usd'] / superficie)
        except (ValueError, TypeError):
            df.at[index, 'usd_per_m2'] = 0
    
    return df

# Create the complete dataset
try:
    complete_df = extract_user_views_from_saved_data()
    
    # Save with timestamp
    today = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = f'processed/zonaprop_cordoba_complete_with_structure_{today}.csv'
    
    complete_df.to_csv(output_path, index=False)
    
    file_size = os.path.getsize(output_path) / (1024*1024)  # MB
    
    print(f"✅ Created complete dataset structure: {output_path}")
    print(f"✅ File size: {file_size:.1f} MB") 
    print(f"✅ Total properties: {len(complete_df)}")
    print(f"✅ Columns: {len(complete_df.columns)}")
    print("✅ Note: User views columns added but set to 0 (need individual page scraping)")
    
    # Show sample with key columns
    key_cols = ['asking_price_in_usd', 'tipologia', 'barrio', 'user_views', 'views_per_day', 'usd_per_m2']
    available_cols = [col for col in key_cols if col in complete_df.columns]
    if available_cols:
        print(f"\nSample data ({len(available_cols)} key columns):")
        print(complete_df[available_cols].head())
        
    print(f"\nProperty type breakdown:")
    if 'tipologia' in complete_df.columns:
        print(complete_df['tipologia'].value_counts())
        
except Exception as e:
    print(f"❌ Error creating complete dataset: {e}")
    import traceback
    traceback.print_exc()