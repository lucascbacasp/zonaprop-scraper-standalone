#!/usr/bin/env python3
import pandas as pd
import os
from datetime import datetime
import glob

def fusionar_y_recalcular(df_zonaprop, df_views):
    """Merge datasets and recalculate metrics"""
    # Merge dataframes on 'listing_url'
    df_fusionado = pd.merge(df_zonaprop, df_views, on='listing_url', how='left')

    # Fill NaN values with 0 for properties without views data
    df_fusionado['user_views'] = df_fusionado['user_views'].fillna(0)
    df_fusionado['days'] = df_fusionado['days'].fillna(0)
    df_fusionado['views_per_day'] = df_fusionado['views_per_day'].fillna(0)

    # Today's date for calculations
    hoy = datetime.now()

    # Process each row
    for index, row in df_fusionado.iterrows():
        try:
            superficietotal = float(row['superficietotal'])
        except (ValueError, KeyError, TypeError):
            superficietotal = None
            
        # Calculate USD per m2
        if superficietotal and superficietotal > 0 and pd.notna(row['asking_price_in_usd']):
            df_fusionado.at[index, 'usd_per_m2'] = int(row['asking_price_in_usd'] / superficietotal)
        else:
            df_fusionado.at[index, 'usd_per_m2'] = 0
            
        # Recalculate days and views_per_day if needed
        if row['user_views'] > 0 and row['days'] == 0:
            try:
                fecha_publicacion = datetime.strptime(row['published_on'], '%d-%m-%Y')
                diferencia_dias = (hoy - fecha_publicacion).days
                df_fusionado.at[index, 'days'] = diferencia_dias
            except:
                diferencia_dias = row['days']
        else:
            diferencia_dias = row['days']

        # Update views_per_day (use minimum of 30 days and actual days)
        if diferencia_dias > 0:
            df_fusionado.at[index, 'views_per_day'] = int(row['user_views'] / min(diferencia_dias, 30))
        else:
            df_fusionado.at[index, 'views_per_day'] = int(row['user_views'])

    return df_fusionado

def merge_with_available_views(main_csv_path, views_directory=None):
    """Merge main dataset with any available user views data"""
    
    print(f"Loading main dataset: {main_csv_path}")
    df_main = pd.read_csv(main_csv_path)
    print(f"Main dataset: {len(df_main)} properties")
    
    # Look for user views data
    views_data = pd.DataFrame()
    
    if views_directory and os.path.exists(views_directory):
        print(f"Looking for views data in: {views_directory}")
        
        # Try to find the complete file first
        complete_file = os.path.join(views_directory, "all_user_views_complete.csv")
        if os.path.exists(complete_file):
            print(f"Found complete views file: {complete_file}")
            views_data = pd.read_csv(complete_file)
        else:
            # Look for batch files and combine them
            batch_files = glob.glob(os.path.join(views_directory, "batch_*_views.csv"))
            if batch_files:
                print(f"Found {len(batch_files)} batch files")
                batch_dataframes = []
                for batch_file in sorted(batch_files):
                    batch_df = pd.read_csv(batch_file)
                    batch_dataframes.append(batch_df)
                    print(f"  - {os.path.basename(batch_file)}: {len(batch_df)} properties")
                
                if batch_dataframes:
                    views_data = pd.concat(batch_dataframes, ignore_index=True)
                    print(f"Combined batch data: {len(views_data)} properties")
    
    # Create final dataset
    if not views_data.empty:
        print(f"Merging {len(df_main)} properties with {len(views_data)} view records...")
        final_data = fusionar_y_recalcular(df_main, views_data)
        
        # Statistics
        properties_with_views = (final_data['user_views'] > 0).sum()
        avg_views = final_data[final_data['user_views'] > 0]['user_views'].mean()
        avg_views_per_day = final_data[final_data['views_per_day'] > 0]['views_per_day'].mean()
        
        print(f"\n📊 MERGE STATISTICS:")
        print(f"✅ Total properties in final dataset: {len(final_data)}")
        print(f"✅ Properties with view data: {properties_with_views}")
        print(f"✅ Coverage: {properties_with_views/len(final_data)*100:.1f}%")
        if properties_with_views > 0:
            print(f"✅ Average views (properties with views): {avg_views:.1f}")
            print(f"✅ Average views per day: {avg_views_per_day:.1f}")
    else:
        print("No views data found, using main dataset only")
        final_data = df_main.copy()
        # Add empty columns for views
        final_data['user_views'] = 0
        final_data['days'] = 0
        final_data['views_per_day'] = 0
        
        # Still calculate USD per m2
        for index, row in final_data.iterrows():
            try:
                superficietotal = float(row['superficietotal'])
            except (ValueError, KeyError, TypeError):
                superficietotal = None
                
            if superficietotal and superficietotal > 0 and pd.notna(row['asking_price_in_usd']):
                final_data.at[index, 'usd_per_m2'] = int(row['asking_price_in_usd'] / superficietotal)
            else:
                final_data.at[index, 'usd_per_m2'] = 0
    
    # Save final dataset
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_file = f"processed/zonaprop_cordoba_final_with_views_{timestamp}.csv"
    final_data.to_csv(output_file, index=False)
    
    print(f"\n🎉 FINAL DATASET CREATED!")
    print(f"✅ File: {output_file}")
    print(f"✅ Total properties: {len(final_data)}")
    print(f"✅ Columns: {len(final_data.columns)}")
    
    # Show sample of key columns
    sample_cols = ['asking_price_in_usd', 'tipologia', 'barrio', 'user_views', 'views_per_day', 'usd_per_m2']
    available_cols = [col for col in sample_cols if col in final_data.columns]
    
    if available_cols:
        print(f"\nSample data (first 5 rows):")
        print(final_data[available_cols].head())
    
    return final_data, output_file

if __name__ == "__main__":
    # Main dataset path
    main_csv = "processed/zonaprop_cordoba_20250916_133147/zonaprop_listings.csv"
    
    # Look for views data directories
    views_dirs = glob.glob("processed/user_views_extraction_*")
    
    if views_dirs:
        latest_views_dir = max(views_dirs, key=os.path.getctime)
        print(f"Found views extraction directory: {latest_views_dir}")
    else:
        latest_views_dir = None
        print("No views extraction directory found - will create dataset without views")
    
    # Create final merged dataset
    final_df, output_path = merge_with_available_views(main_csv, latest_views_dir)
    
    print(f"\n✅ Process complete! Final file: {output_path}")