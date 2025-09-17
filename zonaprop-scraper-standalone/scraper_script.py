#!/usr/bin/env python3
import cloudscraper
import re
from bs4 import BeautifulSoup
import os
from tqdm import tqdm
import time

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
    print(f"Fetching: {search_url}")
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

    print(f"Total pages to download: {total_pages}")

    # generar la lista de URLs
    urls = [f"{search_url}-pagina-{i}.html" for i in range(1, total_pages + 1)]

    # crear el directorio si no existe
    os.makedirs(folder_path, exist_ok=True)

    # descargar cada página y guardar su contenido, si no existe previamente
    for index, url in enumerate(tqdm(urls, desc="Descargando páginas .."), start=1):
        filename = f'{folder_path}/listings-{index:03}.html'
        if not os.path.exists(filename):
            try:
                res = scraper.get(url)
                if res.status_code == 200:
                    soup = BeautifulSoup(res.text, 'html.parser')
                    with open(filename, 'w', encoding='utf-8') as file:
                        file.write(str(soup))
                else:
                    print(f'Error al obtener la página {index}: {res.status_code}')
            except Exception as e:
                print(f'Error downloading page {index}: {e}')
        else:
            print(f'Archivo {filename} ya existe, se omite su descarga.')

SEARCH_URLS = [
    "https://www.zonaprop.com.ar/departamentos-venta-cordoba.html",
    "https://www.zonaprop.com.ar/inmuebles-venta-cordoba.html", 
    "https://www.zonaprop.com.ar/ph-venta-cordoba.html",
    "https://www.zonaprop.com.ar/terrenos-venta-cordoba.html",
    "https://www.zonaprop.com.ar/oficinas-comerciales-locales-comerciales-venta-cordoba.html"
]

if __name__ == "__main__":
    print('Starting download process...')
    
    # Download pages for all URLs
    for i, url in enumerate(SEARCH_URLS):
        url_name = url.split("/")[-1].replace(".html", "")
        folder_name = f'raw_data/zonaprop/{url_name}'
        print(f'Downloading pages for {url_name}...')
        download_zonaprop_pages(url, folder_name, overwrite=True)
        print(f'Completed downloading {url_name}\n')

    print('Download process completed!')