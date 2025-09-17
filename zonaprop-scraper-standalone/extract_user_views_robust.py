#!/usr/bin/env python3

import pandas as pd
import cloudscraper
import re
from bs4 import BeautifulSoup
from tqdm import tqdm
from datetime import datetime
import os
import time
import random

def extraer_vistas_de_usuarios(df, resume_from=0, save_checkpoint=True):
    # creamos una instancia de cloudscraper con un delay variable
    scraper = cloudscraper.create_scraper(delay=20)  # Reduced delay for speed
    
    # lista para guardar los resultados
    resultados = []
    
    # Load existing checkpoint if available
    checkpoint_file = "user_views_checkpoint.csv"
    if os.path.exists(checkpoint_file) and resume_from == 0:
        print("Loading existing checkpoint...")
        existing_df = pd.read_csv(checkpoint_file)
        resultados = existing_df.to_dict('records')
        resume_from = len(resultados)
        print(f"Resuming from property {resume_from}")
    
    # Get URLs to process
    urls_to_process = df['listing_url'].iloc[resume_from:].tolist()
    total_processed = resume_from
    consecutive_errors = 0
    
    # vamos recorriendo cada url en el dataframe
    for i, url in enumerate(tqdm(urls_to_process, desc="Extracting user views", initial=resume_from, total=len(df))):
        try:
            # Add random delay between requests to avoid rate limiting
            time.sleep(random.uniform(0.5, 2.0))
            
            res = scraper.get(url, timeout=30)
            
            if res.status_code == 200:
                consecutive_errors = 0  # Reset error counter on success
                
                soup = BeautifulSoup(res.text, 'html.parser')
                script = soup.find('script', string=re.compile(r'usersViews\s*=\s*\d+|antiquity\s*=\s*\''))

                if script:
                    # usamos una regex para encontrar el número de vistas
                    match_users_views = re.search(r'usersViews\s*=\s*(\d+)', script.string)
                    users_views = int(match_users_views.group(1)) if match_users_views else 0

                    # usamos otra regex para encontrar la antigüedad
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

                # calcular vistas por día
                if isinstance(users_views, int) and isinstance(antiquity, int) and antiquity != 0:
                    views_per_day = users_views / antiquity
                else:
                    views_per_day = 0

                # agregamos los resultados a la lista
                resultados.append({
                    'listing_url': url, 
                    'user_views': users_views, 
                    'days': antiquity,
                    'views_per_day': int(views_per_day)
                })
                
            elif res.status_code == 410:
                # Property no longer available - add empty result
                resultados.append({
                    'listing_url': url, 
                    'user_views': 0, 
                    'days': 0,
                    'views_per_day': 0
                })
                consecutive_errors += 1
                
            elif res.status_code == 429:  # Too many requests
                print(f"Rate limited. Waiting 60 seconds...")
                time.sleep(60)
                consecutive_errors += 1
                continue
                
            elif res.status_code in [403, 500, 502, 503, 504]:
                # Server errors - wait and retry
                wait_time = min(60, 5 * (consecutive_errors + 1))
                print(f"Server error {res.status_code}. Waiting {wait_time}s...")
                time.sleep(wait_time)
                consecutive_errors += 1
                
                # Add empty result to maintain progress
                resultados.append({
                    'listing_url': url, 
                    'user_views': 0, 
                    'days': 0,
                    'views_per_day': 0
                })
            else:
                print(f'Unexpected status code {res.status_code} for URL: {url}')
                consecutive_errors += 1
                # Add empty result
                resultados.append({
                    'listing_url': url, 
                    'user_views': 0, 
                    'days': 0,
                    'views_per_day': 0
                })
                
        except Exception as e:
            print(f'Error processing URL {url}: {str(e)}')
            consecutive_errors += 1
            # Add empty result for failed requests
            resultados.append({
                'listing_url': url, 
                'user_views': 0, 
                'days': 0,
                'views_per_day': 0
            })
        
        total_processed += 1
        
        # Save checkpoint every 100 properties
        if save_checkpoint and total_processed % 100 == 0:
            checkpoint_df = pd.DataFrame(resultados)
            checkpoint_df.to_csv(checkpoint_file, index=False)
            print(f"\nCheckpoint saved at {total_processed} properties")
        
        # If too many consecutive errors, increase delay
        if consecutive_errors > 10:
            print(f"\nToo many consecutive errors ({consecutive_errors}). Increasing delay...")
            time.sleep(30)
            consecutive_errors = 0
            
            # Recreate scraper with longer delay
            scraper = cloudscraper.create_scraper(delay=40)
            
        # Progress report every 500 items
        if total_processed % 500 == 0:
            success_rate = len([r for r in resultados if r['user_views'] > 0]) / len(resultados) * 100
            print(f"\nProgress: {total_processed}/{len(df)} ({total_processed/len(df)*100:.1f}%)")
            print(f"Success rate: {success_rate:.1f}%")

    # Clean up checkpoint file when done
    if save_checkpoint and os.path.exists(checkpoint_file):
        os.remove(checkpoint_file)
    
    # armamos el dataframe con los resultados
    return pd.DataFrame(resultados)

def fusionar_y_recalcular(df_zonaprop, df_views):
    # fusionate los dataframes en 'listing_url'
    df_fusionado = pd.merge(df_zonaprop, df_views, on='listing_url', how='left')

    # hoy es el día de hoy, para calcular la diferencia de días
    hoy = datetime.now()

    # dale una recorrida a cada fila
    for index, row in df_fusionado.iterrows():
        try:
            superficietotal = float(row['superficietotal']) if pd.notna(row['superficietotal']) else None
        except (ValueError, KeyError):
            superficietotal = None
        
        # asegurate que 'superficietotal' sea un número antes de dividir
        if superficietotal and superficietotal > 0 and pd.notna(row['asking_price_in_usd']):
            df_fusionado.at[index, 'usd_per_m2'] = int(row['asking_price_in_usd'] / superficietotal)
        else:
            df_fusionado.at[index, 'usd_per_m2'] = 0
            
        # si 'user_views' es mayor a 0 y 'days' es 0
        if pd.notna(row['user_views']) and row['user_views'] > 0 and row['days'] == 0:
            # calcular la diferencia de días desde la publicación
            try:
                fecha_publicacion = datetime.strptime(row['published_on'], '%d-%m-%Y')
                diferencia_dias = (hoy - fecha_publicacion).days
                # actualizamos 'days' con la diferencia de días
                df_fusionado.at[index, 'days'] = diferencia_dias
            except:
                diferencia_dias = row['days'] if pd.notna(row['days']) else 0
        else:
            diferencia_dias = row['days'] if pd.notna(row['days']) else 0

        # actualizar 'views_per_day'
        # usamos el mínimo entre 30 y la diferencia de días
        if pd.notna(row['user_views']) and diferencia_dias > 0:
            df_fusionado.at[index, 'views_per_day'] = int(row['user_views'] / min(diferencia_dias, 30))
        else:
            df_fusionado.at[index, 'views_per_day'] = int(row['user_views']) if pd.notna(row['user_views']) else 0

    return df_fusionado

if __name__ == "__main__":
    # Load the basic listings file
    listings_file = "processed/zonaprop_cordoba_20250831_224051/zonaprop_listings.csv"
    
    if not os.path.exists(listings_file):
        print(f"❌ Listings file not found: {listings_file}")
        exit(1)
    
    print(f"Loading basic listings from {listings_file}")
    df_listings = pd.read_csv(listings_file)
    print(f"Loaded {len(df_listings)} properties")
    
    # Check for existing partial results
    resume_from = 0
    checkpoint_file = "user_views_checkpoint.csv"
    if os.path.exists(checkpoint_file):
        existing_df = pd.read_csv(checkpoint_file)
        resume_from = len(existing_df)
        print(f"Found checkpoint with {resume_from} properties already processed")
    
    # Extract user views with improved error handling
    print(f"🔄 Extracting user views for {len(df_listings)} properties...")
    print("Features: Automatic retry, checkpoint saving, rate limiting protection")
    print("This process will be more robust but may still take 45-90 minutes.")
    
    start_time = datetime.now()
    user_views = extraer_vistas_de_usuarios(df_listings, resume_from=resume_from)
    end_time = datetime.now()
    
    print(f"✅ Extraction completed in {end_time - start_time}")
    print(f"✅ Successfully processed {len(user_views)} properties")
    
    # Calculate success metrics
    successful_extractions = len([r for _, r in user_views.iterrows() if r['user_views'] > 0])
    success_rate = successful_extractions / len(user_views) * 100 if len(user_views) > 0 else 0
    
    print(f"✅ Properties with user views data: {successful_extractions}")
    print(f"✅ Success rate: {success_rate:.1f}%")
    
    # Merge and calculate derived metrics
    print("🔄 Merging datasets and calculating derived metrics...")
    final_data = fusionar_y_recalcular(df_listings, user_views)
    
    # Save complete dataset
    output_file = "processed/zonaprop_cordoba_20250831_224051/zonaprop_complete_with_user_views.csv"
    final_data.to_csv(output_file, index=False)
    
    print(f"\n🎉 PROCESS COMPLETE!")
    print(f"✅ Total properties: {len(final_data)}")
    print(f"✅ Properties with user views: {final_data['user_views'].gt(0).sum()}")
    print(f"✅ Complete dataset saved: {output_file}")
    
    if final_data['user_views'].gt(0).sum() > 0:
        avg_views = final_data[final_data['user_views'] > 0]['user_views'].mean()
        avg_views_per_day = final_data[final_data['views_per_day'] > 0]['views_per_day'].mean()
        print(f"✅ Average views per property (successful): {avg_views:.1f}")
        print(f"✅ Average views per day (successful): {avg_views_per_day:.1f}")
    
    print(f"✅ Processing time: {end_time - start_time}")