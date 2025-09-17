#!/usr/bin/env python3

import cloudscraper
import re
from bs4 import BeautifulSoup
import os
from tqdm import tqdm
import string
import json
import pandas as pd
from datetime import datetime

# Define the search URLs for sale properties in Córdoba - separated by property type
SEARCH_URLS = [
    "https://www.zonaprop.com.ar/departamentos-venta-cordoba-publicado-hace-menos-de-15-dias.html",
    "https://www.zonaprop.com.ar/casas-venta-cordoba-publicado-hace-menos-de-15-dias.html",
    "https://www.zonaprop.com.ar/ph-venta-cordoba-publicado-hace-menos-de-15-dias.html",
    "https://www.zonaprop.com.ar/terrenos-venta-cordoba-publicado-hace-menos-de-15-dias.html",
    "https://www.zonaprop.com.ar/oficinas-comerciales-locales-comerciales-venta-cordoba-publicado-hace-menos-de-15-dias.html"
]

def download_zonaprop_pages(search_url, folder_path, overwrite=False, max_pages=None):
    # crear una instancia de cloudscraper con un delay para evitar el error 403
    scraper = cloudscraper.create_scraper(delay=30)

    # crear el directorio si no existe
    os.makedirs(folder_path, exist_ok=True)

    # si overwrite es True, eliminar archivos existentes en folder_path
    if overwrite:
        for file in os.listdir(folder_path):
            file_path = os.path.join(folder_path, file)
            if os.path.isfile(file_path):
                os.unlink(file_path)
        print("Archivos existentes eliminados.")

    # primera solicitud para obtener el número total de páginas
    res = scraper.get(search_url)
    if res.status_code != 200:
        print(f'Error: {res.status_code}')
        return

    soup = BeautifulSoup(res.text, 'html.parser')

    # encontrar el total de páginas usando múltiples patrones
    total_pages = None
    total_results = 0
    
    for script in soup.find_all('script'):
        if script.string and ('totalPages' in script.string or 'paging' in script.string):
            # Try to extract JSON and get pagination info
            try:
                json_match = re.search(r'window\.__PRELOADED_STATE__ = (\{.*?\});', script.string, re.DOTALL)
                if json_match:
                    json_str = json_match.group(1)
                    data = json.loads(json_str)
                    
                    # Check listStore paging info
                    if 'listStore' in data and 'paging' in data['listStore']:
                        paging = data['listStore']['paging']
                        total_pages = paging.get('totalPages', 1)
                        total_results = paging.get('total', 0)
                        print(f'Found pagination info: {total_results} results, {total_pages} pages')
                        break
                    elif 'listStore' in data and 'totalPosting' in data['listStore']:
                        total_results = data['listStore']['totalPosting']
                        # Estimate pages (typically 30 results per page)
                        total_pages = max(1, (total_results + 29) // 30)
                        print(f'Estimated pagination: {total_results} results, ~{total_pages} pages')
                        break
            except (json.JSONDecodeError, KeyError) as e:
                print(f'Error parsing JSON: {e}')
                continue
            
            # Fallback to regex patterns
            patterns = [
                r'"totalPages":(\d+)',
                r'totalPages":(\d+)', 
                r'totalPages\s*:\s*(\d+)'
            ]
            
            for pattern in patterns:
                match = re.search(pattern, script.string)
                if match:
                    total_pages = int(match.group(1))
                    break
            
            if total_pages:
                break

    if not total_pages or total_pages < 1:
        print('No se pudo determinar el total de páginas. Usando 1 página por defecto.')
        total_pages = 1
        
    print(f'Total de páginas detectadas: {total_pages}')
    print(f'Total de resultados estimados: {total_results if total_results > 0 else total_pages * 30}')

    # limitar el número de páginas si se especifica max_pages
    if max_pages:
        total_pages = min(total_pages, max_pages)
        print(f'Limitando descarga a {total_pages} páginas para testing.')

    # generar la lista de URLs
    urls = [f"{search_url}-pagina-{i}.html" for i in range(1, total_pages + 1)]

    # crear el directorio si no existe
    os.makedirs(folder_path, exist_ok=True)

    # descargar cada página y guardar su contenido, si no existe previamente
    for index, url in enumerate(tqdm(urls, desc="Descargando páginas .."), start=1):
        filename = f'{folder_path}/listings-{index:03}.html'
        if not os.path.exists(filename):
            res = scraper.get(url)
            if res.status_code == 200:
                soup = BeautifulSoup(res.text, 'html.parser')
                with open(filename, 'w', encoding='utf-8') as file:
                    file.write(str(soup))
            else:
                print(f'Error al obtener la página {index}: {res.status_code}')
        else:
            print(f'Archivo {filename} ya existe, se omite su descarga.')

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
            # Try different possible column names for surface area
            superficietotal = None
            if 'superficietotal' in row:
                superficietotal = float(row['superficietotal'])
            elif 'superficie_total' in row:
                superficietotal = float(row['superficie_total'])
            elif 'superficie' in row:
                superficietotal = float(row['superficie'])
        except (ValueError, TypeError, KeyError):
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

def main():
    print("Zonaprop scraping workflow - Multiple property types for SALE in Córdoba:")
    print("=" * 60)
    print("Target URLs:")
    for url in SEARCH_URLS:
        print(f"  - {url.split('/')[-1].replace('.html', '')}")
    print("=" * 60)
    
    # Step 1: Download pages
    print("Step 1: Downloading HTML pages...")
    for i, url in enumerate(SEARCH_URLS):
        # Create separate folders for each property type
        url_name = url.split("/")[-1].replace(".html", "")
        folder_name = f"raw_data/zonaprop/{url_name}"
        print(f"Downloading pages for {url_name} to {folder_name}...")
        download_zonaprop_pages(url, folder_name, overwrite=True)
        print(f"Completed downloading {url_name}\n")
    
    # Step 2: Process HTML files
    print("Step 2: Processing HTML files from all property type categories...")
    
    # Process all property type folders
    all_properties = []
    total_properties = 0
    
    for url in SEARCH_URLS:
        url_name = url.split("/")[-1].replace(".html", "")
        target_folder = f'raw_data/zonaprop/{url_name}'
        
        if os.path.isdir(target_folder):
            print(f"Processing folder: {target_folder}")
            folder_df = create_dataframe_from_html(target_folder)
            all_properties.append(folder_df)
            total_properties += len(folder_df)
            print(f"Found {len(folder_df)} properties in {target_folder}")
        else:
            print(f"⚠️  Folder not found: {target_folder}")
    
    # Combine all dataframes
    if all_properties:
        zonaprop_all_listings = pd.concat(all_properties, ignore_index=True)
        print(f"\nStep 2 Complete - Total properties from all categories: {len(zonaprop_all_listings)}")
    else:
        print("❌ No data found. Make sure to download the data first using the SEARCH_URLS.")
        return
    
    # Step 3: Save to the target directory
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_folder = f'processed/zonaprop_cordoba_sale_categories_{timestamp}'
    
    # Ensure directory exists
    os.makedirs(output_folder, exist_ok=True)
    
    # Save the combined dataset
    zonaprop_all_listings.to_csv(f'{output_folder}/zonaprop_all_categories.csv', index=False)
    print(f"Step 3 Complete - Saved dataset: {output_folder}/zonaprop_all_categories.csv")
    
    # Step 4: Extract user views for ALL properties (by default)
    print(f"Step 4: Extracting user views for ALL {len(zonaprop_all_listings)} properties...")
    print("This may take 30-60 minutes depending on the number of properties.")
    
    print("Extracting user views from individual property pages...")
    all_user_views = extraer_vistas_de_usuarios(zonaprop_all_listings)
    
    print(f"Successfully extracted user views for {len(all_user_views)} properties")
    print(f"Success rate: {len(all_user_views)/len(zonaprop_all_listings)*100:.1f}%")
    
    # Step 5: Merge and add calculated fields
    print("Step 5: Merging datasets and calculating derived metrics...")
    zonaprop_final_complete = fusionar_y_recalcular(zonaprop_all_listings, all_user_views)
    
    # Save the complete dataset with user views
    zonaprop_final_complete.to_csv(f'{output_folder}/zonaprop_complete_with_user_views.csv', index=False)
    
    print("=" * 60)
    print("WORKFLOW COMPLETE - ALL PROPERTY CATEGORIES WITH USER VIEWS:")
    print(f"✅ Total properties: {len(zonaprop_final_complete)}")
    print(f"✅ Properties with user views: {zonaprop_final_complete['user_views'].notna().sum()}")
    print(f"✅ Output directory: {output_folder}")
    print(f"✅ Files created:")
    print(f"   - zonaprop_all_categories.csv (all properties from all categories)")
    print(f"   - zonaprop_complete_with_user_views.csv (complete with user views)")
    print(f"✅ Average views per property: {zonaprop_final_complete['user_views'].mean():.1f}")
    print(f"✅ Average views per day: {zonaprop_final_complete['views_per_day'].mean():.1f}")
    print("=" * 60)
    
    # Display sample of the final dataset
    print("Final dataset with user views - sample:")
    final_display_cols = ['asking_price_in_usd', 'tipologia', 'barrio', 'user_views', 'views_per_day', 'usd_per_m2']
    available_cols = [col for col in final_display_cols if col in zonaprop_final_complete.columns]
    if available_cols:
        print(zonaprop_final_complete[available_cols].head(10))
    else:
        print(zonaprop_final_complete.head(10))

if __name__ == "__main__":
    main()