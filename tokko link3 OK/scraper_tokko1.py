import requests
from bs4 import BeautifulSoup
import pandas as pd
import time
from urllib.parse import urlparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import urllib3

# Deshabilitar advertencias de urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Crear una sesión de requests sin adaptador personalizado
session = requests.Session()
session.verify = False  # Deshabilitar verificación SSL globalmente en la sesión

# --- Cargar las URLs base desde el archivo Excel ---
print("=== Información del archivo Excel ===")
sites_df = pd.read_excel("link3.xlsx", sheet_name="Hoja2")
print("Columnas disponibles:", sites_df.columns.tolist())

# Filtrar URLs válidas de la columna url
sites = [{'name': urlparse(link).netloc, 'listing_url': link} for link in sites_df['url'] if pd.notna(link)]
print(f"Se cargaron {len(sites)} sitios desde el Excel.")
print("Primeras URLs:", [site['listing_url'] for site in sites[:5]])

# --- Configuración de cabeceras ---
headers = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/96.0.4664.55 Safari/537.36"
    )
}

def extract_product_type_from_url(url):
    url_lower = url.lower()
    if "casa" in url_lower:
        return "Casa"
    elif "departamento" in url_lower:
        return "Departamento"
    elif "terreno" in url_lower:
        return "Terreno"
    else:
        return "Otro"

def get_property_details(url):
    try:
        response = session.get(url, headers=headers, timeout=10)
    except requests.exceptions.RequestException as e:
        print(f"Error al acceder a {url}: {e}")
        return None
    if response.status_code != 200:
        print(f"Error al acceder a {url}: {response.status_code}")
        return None
    soup = BeautifulSoup(response.text, "html.parser")
    details = {}
    # Extraer Título
    title_elem = soup.select_one("#header_ficha > div:nth-of-type(2) > div:nth-of-type(1) > div:nth-of-type(1)")
    details["title"] = title_elem.get_text(strip=True) if title_elem else "Sin título"
    
    # Extraer Valor de venta
    price_elem = soup.select_one("#header_ficha > div:nth-of-type(2) > div:nth-of-type(1) > div:nth-of-type(2) > div > div:nth-of-type(2) > div > span")
    details["price"] = price_elem.get_text(strip=True) if price_elem else "Sin valor de venta"
    
    # Extraer Ubicación
    location_elem = soup.select_one("#ficha_detalle_cuerpo > div:nth-of-type(2)")
    details["location"] = location_elem.get_text(strip=True) if location_elem else "Sin ubicación"
    
    # Extraer Descripción
    description_elem = soup.select_one("body > div:nth-of-type(1) > div:nth-of-type(3) > div > div:nth-of-type(2) > div:nth-of-type(1) > div:nth-of-type(3) > div")
    details["description"] = description_elem.get_text(strip=True) if description_elem else "Sin descripción"
    
    # Extraer Prop-desc
    prop_desc_elem = soup.select_one("#prop-desc > div:nth-of-type(1)")
    details["prop_desc"] = prop_desc_elem.get_text(strip=True) if prop_desc_elem else "Sin prop_desc"
    
    # Extraer Características adicionales
    characteristics = {}
    for li in soup.find_all("li"):
        if li.find("i", class_="detalleColorC"):
            text = li.get_text(separator=" ", strip=True)
            if ":" in text:
                parts = text.split(":", 1)
                key = parts[0].strip()
                value = parts[1].strip()
                characteristics[key] = value
    details["caracteristicas"] = characteristics
    
    return details

def extract_property_urls(html, selector, base_url):
    soup = BeautifulSoup(html, "html.parser")
    items = soup.select(selector)
    urls = []
    for item in items:
        a_tag = item.find("a")
        if a_tag and a_tag.has_attr("href"):
            relative_url = a_tag["href"]
            if relative_url.startswith("http"):
                full_url = relative_url
            else:
                full_url = base_url + relative_url
            urls.append(full_url)
    return urls

def get_ajax_page(listing_url, page):
    query_params = {
        'q': '', 'currency': 'ANY', 'min-price': '', 'max-price': '',
        'min-roofed': '', 'max-roofed': '', 'min-surface': '', 'max-surface': '',
        'min-total_surface': '', 'max-total_surface': '', 'min-front_measure': '',
        'max-front_measure': '', 'min-depth_measure': '', 'max-depth_measure': '',
        'age': '', 'min-age': '', 'max-age': '', 'suites': '', 'rooms': '', 'tags': '',
        'operation': '', 'locations': '', 'location_type': '', 'ptypes': '',
        'o': '2,2', 'watermark': '', 'p': page
    }
    try:
        r = session.get(listing_url, headers=headers, params=query_params, timeout=10)
        return r.text
    except requests.exceptions.RequestException as e:
        print(f"Error al solicitar página {page} de {listing_url}: {e}")
        return ""

all_records = []

for site in sites:
    print(f"\n=== Procesando sitio: {site['name']} ===")
    listing_url = site["listing_url"]
    parsed_url = urlparse(listing_url)
    base_url = f"{parsed_url.scheme}://{parsed_url.netloc}"
    
    print(f"Solicitando listado: {listing_url}")
    try:
        response = session.get(listing_url, headers=headers, timeout=10)
    except requests.exceptions.RequestException as e:
        print(f"Error al acceder al listado de {site['name']}: {e}")
        continue
    
    if response.status_code != 200:
        print(f"Error al acceder al listado de {site['name']}: {response.status_code}")
        continue
    
    html = response.text
    property_urls = extract_property_urls(html, "ul.resultados-list li", base_url)
    print(f"Se encontraron {len(property_urls)} propiedades en la página 1 de {site['name']}.")
    
    page = 2
    while True:
        print(f"Solicitando página {page} del listado de {site['name']}...")
        ajax_html = get_ajax_page(listing_url, page)
        if "--NoMoreProperties--" in ajax_html or not ajax_html:
            print("No hay más propiedades a cargar en este sitio.")
            break
        new_urls = extract_property_urls(ajax_html, "li", base_url)
        if not new_urls:
            print(f"No se encontraron nuevas URLs en la página {page} de {site['name']}.")
            break
        print(f"Se encontraron {len(new_urls)} propiedades en la página {page} de {site['name']}.")
        property_urls.extend(new_urls)
        page += 1
        time.sleep(1)
    
    print(f"Total de propiedades extraídas de {site['name']}: {len(property_urls)}")
    
    with ThreadPoolExecutor(max_workers=5) as executor:
        future_to_url = {executor.submit(get_property_details, url): url for url in property_urls}
        for future in as_completed(future_to_url):
            url = future_to_url[future]
            try:
                details = future.result()
            except Exception as exc:
                print(f"{url} generó excepción: {exc}")
                continue
            if details:
                caracts = details.get("caracteristicas", {})
                dormitorios = caracts.get("Dormitorios", "")
                banos = caracts.get("Baños", "")
                tipo_producto = extract_product_type_from_url(url)
                if tipo_producto == "Terreno":
                    superficie_total = caracts.get("Superficie Total", "").strip()
                    if not superficie_total:
                        superficie_total = caracts.get("Terreno", "")
                else:
                    superficie_total = caracts.get("Superficie Total", "")
                superficie_cubierta = caracts.get("Cubierta", "")
                
                record = {
                    "Ubicacion": details.get("location", "Sin ubicación"),
                    "Vendedor": site["name"],
                    "Tipo de producto": tipo_producto,
                    "Precio": details.get("price", "Sin precio"),
                    "Dormitorios cantidad": dormitorios,
                    "Baños cantidad": banos,
                    "Superficie total": superficie_total,
                    "Superficie cubierta": superficie_cubierta,
                    "url": url,
                    "Titulo": details.get("title", "Sin título"),
                    "Descripcion": details.get("description", "Sin descripción")
                }
                all_records.append(record)
            print(f"Procesada: {url}")

columns_order = [
    "Ubicacion", "Vendedor", "Tipo de producto", "Precio", "Dormitorios cantidad",
    "Baños cantidad", "Superficie total", "Superficie cubierta", "url", "Titulo", "Descripcion"
]
df = pd.DataFrame(all_records, columns=columns_order)
output_filename = "propiedades_completo.xlsx"
df.to_excel(output_filename, index=False)
print(f"\nSe ha guardado el archivo Excel: {output_filename}")
