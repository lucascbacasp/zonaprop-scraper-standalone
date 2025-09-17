#!/usr/bin/env python3

import pandas as pd
import os
from datetime import datetime

# Define paths
input_folder = 'processed/zonaprop_cordoba_complete_20250827_084153'
basic_file = f'{input_folder}/zonaprop_specific_urls.csv'
output_folder = 'processed'

# Create today's output filename
today = datetime.now().strftime("%Y%m%d_%H%M%S")
output_filename = f'zonaprop_cordoba_complete_new_URL_{today}.csv'
output_path = f'{output_folder}/{output_filename}'

print("Creating final consolidated dataset...")
print(f"Reading from: {basic_file}")

try:
    # Read the basic property data
    if os.path.exists(basic_file):
        df = pd.read_csv(basic_file)
        print(f"✅ Loaded {len(df)} properties from basic dataset")
        
        # Save with new name and timestamp
        df.to_csv(output_path, index=False)
        
        # Get file size
        file_size = os.path.getsize(output_path) / (1024*1024)  # MB
        
        print(f"✅ Created final dataset: {output_path}")
        print(f"✅ File size: {file_size:.1f} MB")
        print(f"✅ Total properties: {len(df)}")
        
        # Display sample columns
        print(f"✅ Columns available: {len(df.columns)}")
        print("Sample columns:", list(df.columns)[:10])
        
        # Show summary statistics
        if 'asking_price_in_usd' in df.columns:
            print(f"✅ Price range: ${df['asking_price_in_usd'].min():,.0f} - ${df['asking_price_in_usd'].max():,.0f}")
        
        if 'tipologia' in df.columns:
            print("✅ Property types:")
            print(df['tipologia'].value_counts().head())
            
    else:
        print(f"❌ File not found: {basic_file}")
        
except Exception as e:
    print(f"❌ Error: {e}")