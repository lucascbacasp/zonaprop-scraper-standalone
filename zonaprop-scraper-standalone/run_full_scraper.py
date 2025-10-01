#!/usr/bin/env python3

import cloudscraper
import re
from bs4 import BeautifulSoup
import os
from tqdm import tqdm
import pandas as pd
from datetime import datetime
import string
import json

# URLs to scrape
SEARCH_URLS = [
    "https://www.zonaprop.com.ar/departamentos-venta-cordoba-publicado-hace-menos-de-1-mes.html",
    "https://www.zonaprop.com.ar/casas-venta-cordoba-publicado-hace-menos-de-1-mes.html",
    "https://www.zonaprop.com.ar/ph-venta-cordoba-publicado-hace-menos-de-1-mes.html",
    "https://www.zonaprop.com.ar/oficinas-comerciales-locales-comerciales-venta-cordoba-publicado-hace-menos-de-1-mes.html"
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

    # encontrar el total de páginas
    total_pages = None
    for script in soup.find_all('script'):
        if 'totalPages' in script.text:
            match = re.search(r'"totalPages":(\d+)', script.text)
            if match:
                total_pages = int(match.group(1))
                break

    if not total_pages:
        print('No se encontró el total de páginas.')
        return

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

        # FUNCIÓN PARA UNIFICAR COLUMNAS DUPLICADAS
        def unificar_columna(features_dict, singular, plural):
            """Unifica columnas singular/plural, manteniendo solo la versión plural"""
            value = None
            
            # Buscar en las características, priorizando main_features
            if singular in features_dict:
                value = features_dict[singular]
                del features_dict[singular]  # Eliminar versión singular
            elif plural in features_dict:
                value = features_dict[plural]
            
            # Asignar valor a la versión plural si se encontró
            if value is not None:
                features_dict[plural] = value
            
            return value

        # UNIFICAR TODAS LAS COLUMNAS DUPLICADAS
        
        # 1. Dormitorios (dormitorio -> dormitorios)
        unificar_columna(main_features, 'dormitorio', 'dormitorios')
        unificar_columna(general_features, 'dormitorio', 'dormitorios')
        
        # 2. Baños (baño -> baños)
        unificar_columna(main_features, 'baño', 'baños')
        unificar_columna(general_features, 'baño', 'baños')
        
        # 3. Ambientes (ambiente -> ambientes)
        unificar_columna(main_features, 'ambiente', 'ambientes')
        unificar_columna(general_features, 'ambiente', 'ambientes')
        
        # 4. Cocheras (cochera -> cocheras)
        unificar_columna(main_features, 'cochera', 'cocheras')
        unificar_columna(general_features, 'cochera', 'cocheras')
        
        # 5. Toilettes (toilette -> toilettes)
        unificar_columna(main_features, 'toilette', 'toilettes')
        unificar_columna(general_features, 'toilette', 'toilettes')

        # Asegurar que main_features tenga precedencia sobre general_features
        # Si hay duplicados entre main_features y general_features, mantener main_features
        for key in ['dormitorios', 'baños', 'ambientes', 'cocheras', 'toilettes']:
            if key in main_features and key in general_features:
                # Si main_features tiene el valor, eliminar de general_features
                if main_features[key] != 'No disponible':
                    general_features.pop(key, None)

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

def main():
    print("=" * 60)
    print("ZONAPROP SCRAPER - FULL WORKFLOW")
    print("=" * 60)
    
    # Step 1: Download HTML pages for all URLs
    print("Step 1: Downloading HTML pages for all URLs...")
    for i, url in enumerate(SEARCH_URLS):
        url_name = url.split("/")[-1].replace(".html", "")
        folder_name = f"raw_data/zonaprop/{url_name}"
        print(f"Downloading pages for {url_name}...")
        download_zonaprop_pages(url, folder_name, overwrite=True)
        print(f"Completed downloading {url_name}\n")

    # Step 2: Process HTML files to extract property data
    print("Step 2: Processing HTML files to extract property data...")
    all_listings = []

    for url in SEARCH_URLS:
        url_name = url.split("/")[-1].replace(".html", "")
        target_folder = f'raw_data/zonaprop/{url_name}'
        
        print(f"Processing the search category: {url_name}")
        print(f"Target folder: {target_folder}")
        
        if os.path.isdir(target_folder):
            print(f"Processing folder: {target_folder}")
            folder_listings = create_dataframe_from_html(target_folder)
            print(f"Found {len(folder_listings)} properties in {target_folder}")
            all_listings.append(folder_listings)
        else:
            print(f"⚠️  Folder not found: {target_folder}")

    # Combine all dataframes
    if all_listings:
        zonaprop_listings = pd.concat(all_listings, ignore_index=True)
        print(f"\nCombined total: {len(zonaprop_listings)} properties from all categories")
    else:
        print("No data processed.")
        return

    # Step 3: Create output directory
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    folder_path = f'processed/zonaprop_cordoba_1mes_{timestamp}'
    os.makedirs(folder_path, exist_ok=True)
    print(f"Created output directory: {folder_path}")

    # Save basic listings
    zonaprop_listings.to_csv(f'{folder_path}/zonaprop_listings.csv', index=False)
    print(f"Saved basic listings: {folder_path}/zonaprop_listings.csv")

    # Step 4: Extract user views
    print("Step 4: Extracting user views (this may take a while)...")
    listings_user_views = extraer_vistas_de_usuarios(zonaprop_listings)
    print(f"Extracted user views for {len(listings_user_views)} properties")
    print(f"Success rate: {len(listings_user_views)/len(zonaprop_listings)*100:.1f}%")

    # Step 5: Merge and calculate final metrics
    print("Step 5: Merging datasets and calculating final metrics...")
    zonaprop_with_userviews = fusionar_y_recalcular(zonaprop_listings, listings_user_views)

    # Save final dataset
    zonaprop_with_userviews.to_csv(f'{folder_path}/zonaprop_with_userviews.csv', index=False)

    print("=" * 60)
    print("WORKFLOW COMPLETE!")
    print(f"✅ Total properties: {len(zonaprop_with_userviews)}")
    print(f"✅ Properties with user views: {zonaprop_with_userviews['user_views'].notna().sum()}")
    print(f"✅ Output directory: {folder_path}")
    print(f"✅ Files created:")
    print(f"   - zonaprop_listings.csv")
    print(f"   - zonaprop_with_userviews.csv")
    print(f"✅ Average views per property: {zonaprop_with_userviews['user_views'].mean():.1f}")
    print(f"✅ Average views per day: {zonaprop_with_userviews['views_per_day'].mean():.1f}")
    print("=" * 60)

    # Display sample
    print("Sample of final dataset:")
    display_cols = ['asking_price_in_usd', 'tipologia', 'barrio', 'user_views', 'views_per_day', 'usd_per_m2']
    available_cols = [col for col in display_cols if col in zonaprop_with_userviews.columns]
    if available_cols:
        print(zonaprop_with_userviews[available_cols].head())
    else:
        print(zonaprop_with_userviews.head())

if __name__ == "__main__":
    main()