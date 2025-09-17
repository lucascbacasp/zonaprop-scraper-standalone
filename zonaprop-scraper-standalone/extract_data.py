#!/usr/bin/env python3

import os
import string
import json
import pandas as pd
from datetime import datetime
from bs4 import BeautifulSoup
import re
from tqdm import tqdm
import cloudscraper

def extract_property_data(soup):
    # buscamos el tag de script por su id
    script = soup.find('script', id='preloadedData')

    if not script:
        return "No se encontraron los datos de las propiedades."

    # extraemos la cadena json del tag de script
    json_str = re.search(r'window\.__PRELOADED_STATE__ = (\{.*?\});', script.string, re.DOTALL | re.MULTILINE).group(1)

    # cargamos la cadena json en un diccionario de python
    data = json.loads(json_str)

    # definimos la base url
    base_url = 'https://www.zonaprop.com.ar'

    extracted_data = []
    for prop in data['listStore']['listPostings']:
        # extraemos los datos de precio y expensas
        amount_in_usd = prop['priceOperationTypes'][0]['prices'][0].get('amount', None)
        expenses_in_ars = prop['expenses']['amount'] if prop['expenses'] else None

        # normalizar y extraer características principales
        main_features = {feature_details['label'].lower().replace(' ', '_').translate(str.maketrans('', '', string.punctuation)): feature_details.get('value', 'No disponible')
                         for feature_id, feature_details in prop.get('mainFeatures', {}).items()}

        # normalizar y extraer características generales
        general_features = {feature_details['label'].lower().replace(' ', '_').translate(str.maketrans('', '', string.punctuation)): feature_details.get('value', 'No disponible')
                            for feature_id, feature_details in prop['generalFeatures'].get('Características generales', {}).items()}

        # extraer geolocalización
        geolocation = prop['postingLocation']['postingGeolocation']['geolocation'] if prop['postingLocation']['postingGeolocation'] else {}
        latitude = geolocation.get('latitude', 'No se encontró la latitud')
        longitude = geolocation.get('longitude', 'No se encontró la longitud')

        # extraer datos de ubicación
        posting_location = prop.get('postingLocation', {})
        
        # dirección
        direccion = posting_location.get('address', {}).get('name', '') if posting_location.get('address') else ''
        
        # barrio/zona
        location_info = posting_location.get('location', {}) if posting_location.get('location') else {}
        barrio = location_info.get('name', '') if location_info else ''
        
        # ciudad
        parent_location = location_info.get('parent', {}) if location_info else {}
        ciudad = parent_location.get('name', '') if parent_location else ''
        
        # provincia
        parent_parent_location = parent_location.get('parent', {}) if parent_location else {}
        provincia = parent_parent_location.get('name', '') if parent_parent_location else ''

        # extraer tipología (tipo de propiedad)
        real_estate_type = prop.get('realEstateType', {})
        tipologia = real_estate_type.get('name', '') if real_estate_type else ''

        # extraemos las fotos
        visible_pictures = prop.get('visiblePictures')
        photos_urls = []
        if visible_pictures and isinstance(visible_pictures, dict):
            pictures = visible_pictures.get('pictures', [])
            if isinstance(pictures, list):
                photos_urls = [photo.get('url1200x1200') for photo in pictures if 'url1200x1200' in photo]

        # google maps
        google_maps = f"https://maps.google.com/?q={latitude},{longitude}"

        # whatsapp check
        whatsapp = prop.get('whatsApp', '')

        # published date
        modified_date = datetime.strptime(prop['modified_date'], "%Y-%m-%dT%H:%M:%S%z")

        # extraer datos del anunciante/publisher
        publisher_data = prop.get('publisher', {})
        publisher_name = publisher_data.get('name', '')
        publisher_id = publisher_data.get('publisherId', '')
        publisher_url = publisher_data.get('url', '')
        publisher_logo = publisher_data.get('urlLogo', '')
        publisher_type_id = publisher_data.get('publisherTypeId', '')
        publisher_premier = publisher_data.get('premier', False)
        publisher_slug = publisher_data.get('slug', '')

        # compilar toda la información
        extracted_data.append({
            "listing_url": base_url + prop.get('url', ''),
            "asking_price_in_usd": amount_in_usd,
            "expensas_in_ars": expenses_in_ars,
            "latitude": latitude,
            "longitude": longitude,
            "direccion": direccion,
            "barrio": barrio,
            "ciudad": ciudad,
            "provincia": provincia,
            "tipologia": tipologia,
            "google_maps": google_maps,
            "photos": photos_urls,
            "whatsapp": re.sub(r'\s+', '', whatsapp) if whatsapp else '',
            "published_on": modified_date.strftime("%d-%m-%Y"),
            "anunciante_nombre": publisher_name,
            "anunciante_id": publisher_id,
            "anunciante_url": publisher_url,
            "anunciante_logo": publisher_logo,
            "anunciante_tipo": publisher_type_id,
            "anunciante_premier": publisher_premier,
            "anunciante_slug": publisher_slug,
            **main_features,
            **general_features,
        })

    return extracted_data

def create_dataframe_from_html(folder_path):
    # lista para almacenar los datos de todas las propiedades
    all_properties = []

    # iteramos sobre cada archivo en el directorio
    for filename in tqdm(os.listdir(folder_path)):
        if filename.endswith('.html'):
            file_path = os.path.join(folder_path, filename)

            # leemos el contenido del archivo html
            with open(file_path, 'r', encoding='utf-8') as file:
                soup = BeautifulSoup(file.read(), 'html.parser')

            # extraemos los datos de las propiedades
            properties_data = extract_property_data(soup)

            # verificamos si los datos son una lista y los agregamos a all_properties
            if isinstance(properties_data, list):
                all_properties.extend(properties_data)

    # create el dataframe
    return pd.DataFrame(all_properties)

def extraer_vistas_de_usuarios(df):
    # creamos una instancia de cloudscraper con un delay
    scraper = cloudscraper.create_scraper(delay=30)

    # lista para guardar los resultados
    resultados = []

    # vamos recorriendo cada url en el dataframe
    for url in tqdm(df['listing_url'], desc="Descargando páginas .."):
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
            superficietotal = float(row['superficietotal'])
        except (ValueError, KeyError):
            superficietotal = None
        # asegurate que 'superficietotal' sea un número antes de dividir
        if superficietotal and superficietotal > 0:
            df_fusionado.at[index, 'usd_per_m2'] = int(row['asking_price_in_usd'] / superficietotal)
        else:
            df_fusionado.at[index, 'usd_per_m2'] = 0
        # si 'user_views' es mayor a 0 y 'days' es 0
        if row['user_views'] > 0 and row['days'] == 0:
            # calcular la diferencia de días desde la publicación
            fecha_publicacion = datetime.strptime(row['published_on'], '%d-%m-%Y')
            diferencia_dias = (hoy - fecha_publicacion).days
            # actualizamos 'days' con la diferencia de días
            df_fusionado.at[index, 'days'] = diferencia_dias
        else:
            diferencia_dias = row['days']

        # actualizar 'views_per_day'
        # usamos el mínimo entre 30 y la diferencia de días
        df_fusionado.at[index, 'views_per_day'] = int(row['user_views'] / min(diferencia_dias, 30)) if diferencia_dias > 0 else int(row['user_views'])

    return df_fusionado

if __name__ == "__main__":
    print("Starting data extraction process...")
    
    # Find all downloaded folders
    base_path = "raw_data/zonaprop/"
    if not os.path.exists(base_path):
        print("❌ No raw data found. Please download the data first.")
        exit(1)
    
    folders = [f for f in os.listdir(base_path) if os.path.isdir(os.path.join(base_path, f))]
    
    if not folders:
        print("❌ No property type folders found.")
        exit(1)
    
    print(f"Found {len(folders)} property type folders:")
    for folder in folders:
        print(f"  - {folder}")
    
    # Process all folders
    all_properties = []
    total_properties = 0
    
    for folder in folders:
        folder_path = os.path.join(base_path, folder)
        print(f"\nProcessing folder: {folder}")
        folder_df = create_dataframe_from_html(folder_path)
        all_properties.append(folder_df)
        total_properties += len(folder_df)
        print(f"Found {len(folder_df)} properties in {folder}")
    
    # Combine all dataframes
    if all_properties:
        zonaprop_listings = pd.concat(all_properties, ignore_index=True)
        print(f"\n✅ Total combined properties: {len(zonaprop_listings)}")
        
        # Create output directory
        output_folder = f"processed/zonaprop_cordoba_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        os.makedirs(output_folder, exist_ok=True)
        
        # Save basic listings
        zonaprop_listings.to_csv(f'{output_folder}/zonaprop_listings.csv', index=False)
        print(f"✅ Saved basic listings: {output_folder}/zonaprop_listings.csv")
        
        # Extract user views (this will take a while)
        print(f"\n🔄 Extracting user views for {len(zonaprop_listings)} properties...")
        print("This may take 30-60 minutes depending on the number of properties.")
        
        user_views = extraer_vistas_de_usuarios(zonaprop_listings)
        print(f"✅ Successfully extracted user views for {len(user_views)} properties")
        
        # Merge and calculate derived metrics
        print("🔄 Merging datasets and calculating derived metrics...")
        final_data = fusionar_y_recalcular(zonaprop_listings, user_views)
        
        # Save complete dataset
        final_data.to_csv(f'{output_folder}/zonaprop_complete_with_user_views.csv', index=False)
        
        print(f"\n🎉 PROCESS COMPLETE!")
        print(f"✅ Total properties: {len(final_data)}")
        print(f"✅ Properties with user views: {final_data['user_views'].notna().sum()}")
        print(f"✅ Output directory: {output_folder}")
        print(f"✅ Files created:")
        print(f"   - zonaprop_listings.csv")
        print(f"   - zonaprop_complete_with_user_views.csv")
        
    else:
        print("❌ No data processed.")