#!/usr/bin/env python3

import pandas as pd
import cloudscraper
import re
from bs4 import BeautifulSoup
from tqdm import tqdm
from datetime import datetime
import os

def extraer_vistas_de_usuarios(df):
    # creamos una instancia de cloudscraper con un delay
    scraper = cloudscraper.create_scraper(delay=30)

    # lista para guardar los resultados
    resultados = []

    # vamos recorriendo cada url en el dataframe
    for url in tqdm(df['listing_url'], desc="Extracting user views"):
        res = scraper.get(url)
        if res.status_code == 200:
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
        else:
            print(f'Error al cargar la página: {res.status_code}')
            # Add empty result for failed requests
            resultados.append({
                'listing_url': url, 
                'user_views': 0, 
                'days': 0,
                'views_per_day': 0
            })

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
    
    # Extract user views
    print(f"🔄 Extracting user views for {len(df_listings)} properties...")
    print("This will take 30-60 minutes depending on the number of properties.")
    
    user_views = extraer_vistas_de_usuarios(df_listings)
    print(f"✅ Successfully extracted user views for {len(user_views)} properties")
    
    # Merge and calculate derived metrics
    print("🔄 Merging datasets and calculating derived metrics...")
    final_data = fusionar_y_recalcular(df_listings, user_views)
    
    # Save complete dataset
    output_file = "processed/zonaprop_cordoba_20250831_224051/zonaprop_complete_with_user_views.csv"
    final_data.to_csv(output_file, index=False)
    
    print(f"\n🎉 PROCESS COMPLETE!")
    print(f"✅ Total properties: {len(final_data)}")
    print(f"✅ Properties with user views: {final_data['user_views'].notna().sum()}")
    print(f"✅ Complete dataset saved: {output_file}")
    print(f"✅ Average views per property: {final_data['user_views'].mean():.1f}")
    print(f"✅ Average views per day: {final_data['views_per_day'].mean():.1f}")