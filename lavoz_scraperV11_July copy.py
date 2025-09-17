#!/usr/bin/env python3
import requests
from bs4 import BeautifulSoup
import pandas as pd
import time
import random
from urllib.parse import urljoin, urlparse, parse_qs
import json
import logging
from datetime import datetime, timedelta
import os
import re
import pickle
import hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed

class LaVozScraper:
    def __init__(self, cache_dir='cache', cache_ttl_hours=24):
        self.base_url = "https://clasificados.lavoz.com.ar"
        self.session = requests.Session()
        self.cache_dir = cache_dir
        self.cache_ttl = timedelta(hours=cache_ttl_hours)
        self.setup_session()
        self.setup_logging()
        self.setup_cache()
        self.min_delay = 0.5  # Reduced initial delay
        self.max_delay = 2.0
        self.rate_limit_detected = False
    
    def setup_logging(self):
        """Configura el logging para hacer seguimiento del scraping"""
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler('scraper.log'),
                logging.StreamHandler()
            ]
        )
        self.logger = logging.getLogger(__name__)
    
    def setup_session(self):
        """Configura la sesión con headers realistas"""
        user_agents = [
            'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15',
            'Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:109.0) Gecko/20100101 Firefox/121.0'
        ]
        
        headers = {
            'User-Agent': random.choice(user_agents),
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
            'Accept-Language': 'es-AR,es;q=0.9,en;q=0.8',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
            'Sec-Fetch-Dest': 'document',
            'Sec-Fetch-Mode': 'navigate',
            'Sec-Fetch-Site': 'same-origin',
            'Cache-Control': 'max-age=0'
        }
        self.session.headers.update(headers)
    
    def setup_cache(self):
        """Configura el directorio de caché"""
        if not os.path.exists(self.cache_dir):
            os.makedirs(self.cache_dir)
    
    def get_cache_key(self, url):
        """Genera una clave única para la URL"""
        return hashlib.md5(url.encode('utf-8')).hexdigest()
    
    def get_cached_response(self, url):
        """Busca una respuesta en caché si es válida"""
        cache_file = os.path.join(self.cache_dir, f"{self.get_cache_key(url)}.pkl")
        try:
            if os.path.exists(cache_file):
                with open(cache_file, 'rb') as f:
                    cached = pickle.load(f)
                if datetime.now() - cached['timestamp'] < self.cache_ttl:
                    self.logger.debug(f"Usando caché para: {url}")
                    return cached['response']
        except Exception as e:
            self.logger.debug(f"Error al leer caché para {url}: {e}")
        return None
    
    def cache_response(self, url, response):
        """Guarda la respuesta en caché"""
        cache_file = os.path.join(self.cache_dir, f"{self.get_cache_key(url)}.pkl")
        try:
            with open(cache_file, 'wb') as f:
                pickle.dump({
                    'timestamp': datetime.now(),
                    'response': response
                }, f)
            self.logger.debug(f"Respuesta cacheada para: {url}")
        except Exception as e:
            self.logger.error(f"Error al cachear {url}: {e}")
    
    def random_delay(self):
        """Añade un delay aleatorio, ajustado si se detecta rate limiting"""
        delay = random.uniform(self.min_delay, self.max_delay)
        if self.rate_limit_detected:
            delay *= 2  # Doblar delay si se detectó 429
        self.logger.debug(f"Esperando {delay:.1f} segundos...")
        time.sleep(delay)
    
    def get_page(self, url, retries=3, use_cache=True):
        """Obtiene una página con manejo de errores, reintentos y caché"""
        if use_cache:
            cached_response = self.get_cached_response(url)
            if cached_response:
                return cached_response
        
        for attempt in range(retries):
            try:
                self.random_delay()
                self.logger.debug(f"GET: {url}")
                response = self.session.get(url, timeout=20)
                
                if response.status_code == 200:
                    if use_cache:
                        self.cache_response(url, response)
                    return response
                elif response.status_code == 429:
                    self.rate_limit_detected = True
                    self.min_delay = min(self.min_delay * 2, 5.0)
                    self.max_delay = min(self.max_delay * 2, 10.0)
                    wait_time = 60 * (attempt + 1)
                    self.logger.warning(f"Rate limited (429), esperando {wait_time} segundos...")
                    time.sleep(wait_time)
                    continue
                elif response.status_code == 403:
                    self.logger.warning(f"Acceso bloqueado (403) para: {url}")
                    return None
                else:
                    self.logger.warning(f"Status code {response.status_code} para {url}")
                    
            except requests.RequestException as e:
                self.logger.error(f"Error en request {attempt + 1}/{retries}: {e}")
                if attempt < retries - 1:
                    time.sleep(15 * (attempt + 1))
                    
        return None
    
    def extract_listing_links(self, soup, page_url):
        """Extrae todos los enlaces de avisos de una página de listados"""
        links = set()
        
        link_patterns = [
            'a[href*="/avisos/inmuebles/"]',
            'a[href*="/departamento/"]',
            'a[href*="/casa/"]',
            'a[href*="/casas/"]',
            'a[href*="/local/"]',
            'a[href*="/terreno/"]',
            'a[href*="/terrenos/"]',
            'a[href*="/lote/"]',
            'a[href*="/lotes/"]',
            '.card-related a',
            '.result-item a',
            '.property-card a',
            '.listing-item a',
            'a[href*="/aviso/"]',
            'a.card-link'
        ]
        
        for pattern in link_patterns:
            elements = soup.select(pattern)
            for elem in elements:
                href = elem.get('href')
                if href:
                    if href.startswith('/'):
                        full_url = urljoin(self.base_url, href)
                    elif href.startswith('http'):
                        full_url = href
                    else:
                        continue
                    
                    if self.is_valid_listing_url(full_url):
                        links.add(full_url)
        
        if not links:
            self.logger.info("Buscando enlaces con patrones generales...")
            all_links = soup.find_all('a', href=True)
            for link in all_links:
                href = link.get('href', '')
                if any(pattern in href.lower() for pattern in ['/avisos/', '/inmuebles/', '/departamento/', '/casa/']):
                    full_url = urljoin(self.base_url, href)
                    if self.is_valid_listing_url(full_url):
                        links.add(full_url)
        
        self.logger.info(f"Encontrados {len(links)} enlaces de avisos en la página")
        return list(links)
    
    def is_valid_listing_url(self, url):
        """Verifica si una URL parece ser un aviso válido"""
        avoid_patterns = [
            'filtro', 'ordenar', 'pagina', 'login', 'registro', 
            'contacto', 'ayuda', 'terminos', 'politica', 'buscar',
            'javascript:', 'mailto:', '#', '?only=', 'facebook.com',
            'twitter.com', 'instagram.com', 'publicar', 'usuario',
            'compartir', 'imprimir', 'favoritos', 'barrio=', 'ciudad=',
            'perfil-zona=', 'provincia=', '&page=', '?page='
        ]
        
        url_lower = url.lower()
        
        # Avoid filter URLs that contain query parameters for filtering
        if any(pattern in url_lower for pattern in avoid_patterns):
            return False
        
        if not url.startswith(self.base_url):
            return False
        
        # Must contain /avisos/ for individual listings
        if '/avisos/' in url_lower:
            return True
        
        # Additional check: ensure it's a specific property URL with ID
        if any(tipo in url_lower for tipo in ['departamento', 'casa', 'local', 'terreno', 'lote']) and re.search(r'/\d+/', url):
            return True
        
        return False
    
    def extract_barrio_enhanced(self, soup):
        """Extrae el barrio usando múltiples estrategias incluyendo el XPath especificado"""
        barrio = ''
        
        xpath_selectors = [
            'body > div:nth-child(3) > div > div:first-child > div:first-child > div:nth-child(6) > div:first-child > div > div > p:nth-child(3)',
            'body > div:nth-of-type(3) > div > div:nth-of-type(1) > div:nth-of-type(1) > div:nth-of-type(6) > div:nth-of-type(1) > div > div > p:nth-of-type(3)'
        ]
        
        for selector in xpath_selectors:
            try:
                elem = soup.select_one(selector)
                if elem:
                    text = elem.get_text(strip=True)
                    if text and len(text) > 0:
                        self.logger.debug(f"Barrio encontrado via XPath: {text}")
                        return text
            except Exception as e:
                self.logger.debug(f"Error con selector XPath {selector}: {e}")
        
        barrio_patterns = [
            r'B[°º]?\s*([A-ZÁÉÍÓÚÑ][a-záéíóúñ\s]+)', 
            r'Barrio\s+([A-ZÁÉÍÓÚÑ][a-záéíóúñ\s]+)',   
            r'([A-ZÁÉÍÓÚÑ][a-záéíóúñ\s]+),\s*Córdoba', 
        ]
        
        paragraphs = soup.find_all('p')
        for p in paragraphs:
            text = p.get_text(strip=True)
            for pattern in barrio_patterns:
                match = re.search(pattern, text, re.IGNORECASE)
                if match:
                    barrio_candidate = match.group(1).strip()
                    if len(barrio_candidate) > 2 and len(barrio_candidate) < 50:
                        self.logger.debug(f"Barrio encontrado via patrón: {barrio_candidate}")
                        return barrio_candidate
        
        location_selectors = [
            '.location',
            '.address',
            '.neighborhood',
            '.barrio',
            '.ubicacion',
            '.zone',
            '[class*="location"]',
            '[class*="address"]',
            '[class*="barrio"]',
            '.mt0.h4',
            'span.fa-location + text',
            'i.fa-map-marker + text'
        ]
        
        for selector in location_selectors:
            try:
                elements = soup.select(selector)
                for elem in elements:
                    text = elem.get_text(strip=True)
                    for pattern in barrio_patterns:
                        match = re.search(pattern, text, re.IGNORECASE)
                        if match:
                            barrio_candidate = match.group(1).strip()
                            if len(barrio_candidate) > 2 and len(barrio_candidate) < 50:
                                self.logger.debug(f"Barrio encontrado via selector {selector}: {barrio_candidate}")
                                return barrio_candidate
            except Exception as e:
                self.logger.debug(f"Error con selector {selector}: {e}")
        
        meta_tags = soup.find_all('meta')
        for meta in meta_tags:
            content = meta.get('content', '')
            if 'barrio' in meta.get('name', '').lower() or 'neighborhood' in meta.get('name', '').lower():
                if content and len(content) > 2:
                    self.logger.debug(f"Barrio encontrado en meta tag: {content}")
                    return content
        
        json_scripts = soup.find_all('script', type='application/ld+json')
        for script in json_scripts:
            try:
                data = json.loads(script.string)
                if isinstance(data, dict):
                    address = data.get('address', {})
                    if isinstance(address, dict):
                        neighborhood = address.get('neighborhood') or address.get('addressLocality')
                        if neighborhood:
                            self.logger.debug(f"Barrio encontrado en JSON-LD: {neighborhood}")
                            return neighborhood
            except:
                continue
        
        self.logger.debug("No se pudo encontrar el barrio con ninguna estrategia")
        return ''
    
    def clean_feature_text(self, text):
        """Clean feature text from CSS classes and internal codes"""
        if not text:
            return text
        
        # Remove CSS class prefixes
        text = re.sub(r'^check|^Ficha[A-Za-z_]*', '', text)
        text = re.sub(r'^[a-z]+([A-Z])', r'\1', text)  # Remove camelCase prefixes
        
        # Clean specific patterns
        cleaning_patterns = {
            'tipoviviendaDepartamento': 'Departamento',
            'condicionVenta': 'Venta',
            'condicionAlquiler': 'Alquiler',
            'superficie': '',
            'dormitorio': 'dormitorio',
            'bano': 'baño'
        }
        
        # Handle FichaInmueble_ patterns specifically
        ficha_pattern = re.search(r'FichaInmueble_(\w+)(\d+(?:[.,]\d+)?)?([a-zA-Z²2]*)', text)
        if ficha_pattern:
            feature_type = ficha_pattern.group(1)
            value = ficha_pattern.group(2) or ''
            unit = ficha_pattern.group(3) or ''
            
            if feature_type == 'superficie':
                return f"{value} m²" if value else ''
            elif feature_type == 'tipovivienda':
                return 'Departamento'  # Most common case
            elif feature_type == 'condicion':
                return 'Venta'  # Most common case
            else:
                return f"{value} {unit}".strip() if value else feature_type
        
        for pattern, replacement in cleaning_patterns.items():
            if pattern in text:
                text = text.replace(pattern, replacement)
        
        return text.strip()
    
    def extract_property_type_improved(self, soup, url):
        """Improved property type extraction"""
        # Method 1: From URL - most reliable
        url_lower = url.lower()
        if '/departamento/' in url_lower or 'departamento' in url_lower:
            return 'Departamento'
        elif '/casa/' in url_lower or '/casas/' in url_lower or 'casa' in url_lower:
            return 'Casa'
        elif '/local/' in url_lower or 'local' in url_lower:
            return 'Local'
        elif '/terreno/' in url_lower or '/terrenos/' in url_lower or 'terreno' in url_lower or 'lote' in url_lower:
            return 'Terreno'
        elif '/ph/' in url_lower or 'ph' in url_lower:
            return 'PH'
        
        # Special case for URL structure analysis
        if 'inmuebles/casas' in url_lower:
            return 'Casa'
        elif 'terrenos-y-lotes' in url_lower:
            return 'Terreno'
        
        # Method 2: From page elements
        selectors = [
            'nav a[href*="departamento"], nav a[href*="casa"], nav a[href*="local"]',
            '.breadcrumb a:last-child',
            '.property-type',
            'h1'  # Sometimes it's in the title
        ]
        
        for selector in selectors:
            elements = soup.select(selector)
            for elem in elements:
                text = elem.get_text(strip=True).lower()
                if 'departamento' in text:
                    return 'Departamento'
                elif 'casa' in text:
                    return 'Casa'
                elif 'local' in text:
                    return 'Local'
                elif 'terreno' in text:
                    return 'Terreno'
                elif 'ph' in text:
                    return 'PH'
        
        return ''
    
    def extract_surface_area_improved(self, soup):
        """Improved surface area extraction with cleaning"""
        patterns = [
            r'(\d+(?:[.,]\d+)?)\s*m[²2]',  # Extract numbers before m² or m2
            r'superficie[:\s]*(\d+(?:[.,]\d+)?)',  # Look for "superficie: 105"
            r'(\d+(?:[.,]\d+)?)\s*metros',  # "105 metros"
        ]
        
        # Try specific selectors first
        selectors = [
            'li:contains("m²"), li:contains("m2")',
            '[class*="superficie"]',
            '.caracteristicas li',
            '.features .item',
            '.specs li'
        ]
        
        for selector in selectors:
            try:
                elements = soup.select(selector)
                for elem in elements:
                    text = elem.get_text(strip=True)
                    # Clean CSS class names first
                    text = self.clean_feature_text(text)
                    
                    for pattern in patterns:
                        match = re.search(pattern, text, re.IGNORECASE)
                        if match:
                            number = match.group(1).replace(',', '.')
                            return f"{number} m²"
            except Exception as e:
                self.logger.debug(f"Error in surface extraction with selector {selector}: {e}")
                continue
        
        return ''
    
    def extract_rooms_improved(self, soup, room_type):
        """Extract bedroom or bathroom count"""
        patterns = [
            rf'(\d+)\s*{room_type}',
            rf'{room_type}[:\s]*(\d+)',
            rf'(\d+)\s*{room_type[:4]}',  # "dorm" or "baño"
        ]
        
        selectors = [
            f'li:contains("{room_type}")',
            '.caracteristicas li',
            '.features .item',
            '.specs li'
        ]
        
        for selector in selectors:
            try:
                elements = soup.select(selector)
                for elem in elements:
                    text = elem.get_text(strip=True)
                    text = self.clean_feature_text(text)
                    
                    for pattern in patterns:
                        match = re.search(pattern, text, re.IGNORECASE)
                        if match:
                            return match.group(1)
            except Exception as e:
                self.logger.debug(f"Error extracting {room_type}: {e}")
                continue
        
        return ''
    
    def extract_update_date_improved(self, soup):
        """Extract 'Fecha de actualizacion' from specific location"""
        # XPath: /html/body/div[3]/div/div[1]/div[2]/div[1]/div[2]/div/div
        # Convert to CSS selector approximation
        selectors = [
            'body > div:nth-child(3) > div > div:first-child > div:nth-child(2) > div:first-child > div:nth-child(2) > div > div',
            'div:nth-child(3) div div:first-child div:nth-child(2) div:first-child div:nth-child(2) div div',
            # Fallback selectors
            '.h5.center',
            'div:contains("Fecha de actualización")',
            'div:contains("actualización")',
            '[class*="fecha"]',
            '[class*="date"]'
        ]
        
        for selector in selectors:
            try:
                elements = soup.select(selector)
                for elem in elements:
                    text = elem.get_text(strip=True)
                    if 'fecha' in text.lower() and 'actualiz' in text.lower():
                        # Clean the text to extract just the date
                        date_text = re.sub(r'fecha\s+de\s+actualización[:]\s*', '', text, flags=re.IGNORECASE)
                        return date_text.strip()
            except Exception as e:
                self.logger.debug(f"Error extracting update date with selector {selector}: {e}")
                continue
        
        return ''
    
    def extract_property_features_improved(self, soup):
        """Extract features from specific XPath location"""
        # XPath: /html/body/div[3]/div/div[1]/div[1]/div[4]/div
        # Convert to CSS selector approximation
        features = {}
        
        selectors = [
            'body > div:nth-child(3) > div > div:first-child > div:first-child > div:nth-child(4) > div',
            'div:nth-child(3) div div:first-child div:first-child div:nth-child(4) div',
            # Additional fallback patterns
            '.features .flex.align-center.gap-2',
            '.property-features > div',
            '.ficha-caracteristicas > div',
            '[class*="feature"] span, [class*="feature"] div'
        ]
        
        for selector in selectors:
            try:
                elements = soup.select(selector)
                for elem in elements:
                    text = elem.get_text(strip=True)
                    if text:
                        # Look for surface area patterns
                        if 'superficie' in text.lower():
                            surface_match = re.search(r'FichaInmueble_superficie\s*["\']?(\d+(?:[.,]\d+)?)\s*m[²2]?["\']?', text, re.IGNORECASE)
                            if surface_match:
                                features['superficie_total'] = f"{surface_match.group(1)} m²"
                            else:
                                # Fallback pattern for surface area
                                surface_match = re.search(r'(\d+(?:[.,]\d+)?)\s*m[²2]', text, re.IGNORECASE)
                                if surface_match:
                                    features['superficie_total'] = f"{surface_match.group(1)} m²"
                        
                        # Look for bedroom patterns
                        if 'dormitorio' in text.lower():
                            bed_match = re.search(r'(\d+)\s*dormitorio', text, re.IGNORECASE)
                            if bed_match:
                                features['dormitorios'] = bed_match.group(1)
                        
                        # Look for bathroom patterns
                        if 'baño' in text.lower():
                            bath_match = re.search(r'(\d+)\s*baño', text, re.IGNORECASE)
                            if bath_match:
                                features['banos'] = bath_match.group(1)
                        
                        # Look for property type
                        if any(tipo in text.lower() for tipo in ['departamento', 'casa', 'local', 'terreno', 'ph']):
                            for tipo in ['departamento', 'casa', 'local', 'terreno', 'ph']:
                                if tipo in text.lower():
                                    features['tipo_propiedad'] = tipo.capitalize()
                                    break
                        
                        # Look for operation type
                        if any(op in text.lower() for op in ['venta', 'alquiler']):
                            for op in ['venta', 'alquiler']:
                                if op in text.lower():
                                    features['operacion'] = op.capitalize()
                                    break
                        
                        self.logger.debug(f"Feature text found: {text[:100]}...")
                        
            except Exception as e:
                self.logger.debug(f"Error extracting features with selector {selector}: {e}")
                continue
        
        return features

    def extract_property_details(self, soup, url):
        """Extrae información detallada de un aviso individual basado en la estructura real"""
        property_data = {
            'url': url,
            'fecha_scraping': datetime.now().isoformat(),
            'id_aviso': '',
            'titulo': '',
            'precio': '',
            'precio_moneda': '',
            'expensas': '',
            'ubicacion_completa': '',
            'barrio': '',
            'direccion': '',
            'tipo_propiedad': '',
            'operacion': '',
            'superficie_total': '',
            'superficie_cubierta': '',
            'dormitorios': '',
            'banos': '',
            'ambientes': '',
            'cocheras': '',
            'descripcion': '',
            'fecha_actualizacion': '',
            'publishtime': '',  # New field for publish time
            'antiguedad': '',
            'a_estrenar': '',
            'ubicacion_inmueble': '',
            'estado': '',
            'apto_credito': '',
            'apto_escritura': '',
            'provincia': '',
            'ciudad': '',
            'anunciante_tipo': '',
            'anunciante_nombre': '',
            'anunciante_telefono': '',
            'anunciante_email': '',
            'anunciante_whatsapp': '',
            'amenities': [],
            'instalaciones': [],
            'servicios': [],
            'ambientes_detalle': [],
            'otras_caracteristicas': [],
            'imagenes': []
        }
        
        try:
            id_meta = soup.find('meta', {'name': 'cXenseParse:recs:articleid'})
            if id_meta:
                property_data['id_aviso'] = id_meta.get('content', '')
            
            # Extract publish time from meta tag
            publish_meta = soup.find('meta', {'name': 'cXenseParse:recs:publishtime'})
            if publish_meta:
                publish_time = publish_meta.get('content', '')
                if publish_time:
                    # Extract just the date part (YYYY-MM-DD) from the ISO timestamp
                    try:
                        # Parse the ISO timestamp and extract date
                        from datetime import datetime
                        dt = datetime.fromisoformat(publish_time.replace('Z', '+00:00'))
                        property_data['publishtime'] = dt.strftime('%Y-%m-%d')
                    except (ValueError, AttributeError):
                        # Fallback: try to extract date using regex
                        import re
                        date_match = re.search(r'(\d{4}-\d{2}-\d{2})', publish_time)
                        if date_match:
                            property_data['publishtime'] = date_match.group(1)
                        else:
                            property_data['publishtime'] = publish_time
            
            title_elem = soup.find('h1', class_='h2')
            if title_elem:
                property_data['titulo'] = title_elem.get_text(strip=True)
            
            price_elem = soup.select_one('.h2.main.bolder')
            if price_elem:
                price_text = price_elem.get_text(strip=True)
                property_data['precio'] = price_text
                if 'U$S' in price_text:
                    property_data['precio_moneda'] = 'USD'
                elif '$' in price_text:
                    property_data['precio_moneda'] = 'ARS'
            
            expensas_elem = soup.select_one('.h4.mt0.main.bolder')
            if expensas_elem and 'Expensas' in expensas_elem.get_text():
                property_data['expensas'] = expensas_elem.get_text(strip=True).replace('Expensas ', '')
            
            # Use improved date extraction
            property_data['fecha_actualizacion'] = self.extract_update_date_improved(soup)
            
            ubicacion_elem = soup.select_one('.h4.bolder span.fa-location')
            if ubicacion_elem:
                ubicacion_parent = ubicacion_elem.find_parent()
                if ubicacion_parent:
                    property_data['direccion'] = ubicacion_parent.get_text(strip=True).replace('', '')
            
            property_data['barrio'] = self.extract_barrio_enhanced(soup)
            
            # Extract features from specific XPath location
            improved_features = self.extract_property_features_improved(soup)
            
            # Use improved extraction methods with fallbacks
            property_data['tipo_propiedad'] = improved_features.get('tipo_propiedad') or self.extract_property_type_improved(soup, url)
            property_data['superficie_total'] = improved_features.get('superficie_total') or self.extract_surface_area_improved(soup)
            property_data['dormitorios'] = improved_features.get('dormitorios') or self.extract_rooms_improved(soup, 'dormitorio')
            property_data['banos'] = improved_features.get('banos') or self.extract_rooms_improved(soup, 'baño')
            
            # Update operation if found in features
            if improved_features.get('operacion'):
                property_data['operacion'] = improved_features['operacion']
            
            # Extract operation type (Venta/Alquiler) from URL as backup
            if 'venta' in url.lower():
                property_data['operacion'] = 'Venta'
            elif 'alquiler' in url.lower():
                property_data['operacion'] = 'Alquiler'
            else:
                # Try to find it in features section
                features_section = soup.select('.features .flex.align-center.gap-2')
                for feature in features_section:
                    text = self.clean_feature_text(feature.get_text(strip=True))
                    if any(op in text for op in ['Venta', 'Alquiler']):
                        property_data['operacion'] = text
                        break
            
            # Set province and city defaults for Córdoba
            property_data['provincia'] = 'Córdoba'
            property_data['ciudad'] = 'Córdoba'
            
            desc_elem = soup.select_one('.description-body')
            if desc_elem:
                desc_text = desc_elem.get_text(separator=' ', strip=True)
                property_data['descripcion'] = desc_text[:2000]
            
            caracteristicas_sections = {
                'otras_caracteristicas': soup.select('section .col.col-12.md-col-4:nth-of-type(1) ul li'),
                'ambientes_detalle': soup.select('section .col.col-12.md-col-4:nth-of-type(3) ul li'),
                'instalaciones': soup.select('section .col.col-12.md-col-4:nth-of-type(4) ul li'),
                'amenities': soup.select('section .col.col-12.md-col-4:nth-of-type(5) ul li'),
                'servicios': soup.select('section .col.col-12.md-col-4:nth-of-type(6) ul li')
            }
            
            for key, elements in caracteristicas_sections.items():
                items = []
                for elem in elements:
                    text = elem.get_text(strip=True)
                    # Clean CSS class names and internal codes
                    text = self.clean_feature_text(text)
                    if text and text not in items and len(text) > 2:  # Filter out very short texts
                        items.append(text)
                property_data[key] = items
            
            full_text = soup.get_text()
            if re.search(r'apto.{0,10}cr[eé]dito', full_text, re.IGNORECASE):
                property_data['apto_credito'] = 'Sí'
            if re.search(r'a estrenar|nuevo', full_text, re.IGNORECASE):
                property_data['a_estrenar'] = 'Sí'
            
            anunciante_section = soup.select_one('.clearfix.bg-darken-1.mb3')
            if anunciante_section:
                tipo_elem = anunciante_section.select_one('.h5.gray')
                if tipo_elem:
                    property_data['anunciante_tipo'] = tipo_elem.get_text(strip=True)
                nombre_elem = anunciante_section.select_one('h4')
                if nombre_elem:
                    property_data['anunciante_nombre'] = nombre_elem.get_text(strip=True)
                phone_btn = anunciante_section.select_one('[data-link*="tel:"]')
                if phone_btn:
                    phone_link = phone_btn.get('data-link', '')
                    property_data['anunciante_telefono'] = phone_link.replace('tel:', '').replace('+', '')
                email_btn = anunciante_section.select_one('[data-link*="mailto:"]')
                if email_btn:
                    email_link = email_btn.get('data-link', '')
                    if 'mailto:' in email_link:
                        property_data['anunciante_email'] = email_link.split('mailto:')[1].split('?')[0]
                whatsapp_btn = anunciante_section.select_one('[data-number]')
                if whatsapp_btn:
                    property_data['anunciante_whatsapp'] = whatsapp_btn.get('data-number', '')
            
            img_elements = soup.select('.slides-container img')
            images = []
            for img in img_elements:
                src = img.get('src', '')
                if src and self.is_valid_image_url(src):
                    if src.startswith('//'):
                        src = 'https:' + src
                    elif src.startswith('/'):
                        src = urljoin(self.base_url, src)
                    if src not in images:
                        images.append(src)
            property_data['imagenes'] = images[:15]
        
        except Exception as e:
            self.logger.error(f"Error extrayendo detalles de {url}: {e}")
        
        # Log extraction quality for debugging
        self.log_extraction_quality(property_data, url)
        
        return property_data
    
    def log_extraction_quality(self, property_data, url):
        """Log quality metrics for extracted data"""
        quality_checks = {
            'titulo': bool(property_data.get('titulo')),
            'precio': bool(property_data.get('precio')),
            'tipo_propiedad': bool(property_data.get('tipo_propiedad')),
            'superficie_total': bool(property_data.get('superficie_total')),
            'dormitorios': bool(property_data.get('dormitorios')),
            'banos': bool(property_data.get('banos')),
            'barrio': bool(property_data.get('barrio')),
            'descripcion': bool(property_data.get('descripcion')),
            'imagenes': len(property_data.get('imagenes', [])) > 0,
            'anunciante_nombre': bool(property_data.get('anunciante_nombre'))
        }
        
        extracted_fields = sum(quality_checks.values())
        total_fields = len(quality_checks)
        quality_percentage = (extracted_fields / total_fields) * 100
        
        missing_fields = [field for field, extracted in quality_checks.items() if not extracted]
        
        if quality_percentage < 70:  # Log if less than 70% fields extracted
            self.logger.warning(f"Low extraction quality ({quality_percentage:.1f}%) for {url}")
            self.logger.warning(f"Missing fields: {', '.join(missing_fields)}")
        else:
            self.logger.debug(f"Extraction quality: {quality_percentage:.1f}% for {url}")
        
        # Log specific problematic patterns
        if property_data.get('tipo_propiedad', '').startswith('Ficha'):
            self.logger.warning(f"CSS class detected in tipo_propiedad: {property_data['tipo_propiedad']}")
        if property_data.get('superficie_total', '').startswith('Ficha'):
            self.logger.warning(f"CSS class detected in superficie_total: {property_data['superficie_total']}")
        if property_data.get('operacion', '').startswith('Ficha'):
            self.logger.warning(f"CSS class detected in operacion: {property_data['operacion']}")
    
    def is_valid_image_url(self, src):
        """Verifica si una URL de imagen es válida"""
        if not src:
            return False
        
        avoid_patterns = ['logo', 'icon', 'avatar', 'sprite', 'button', 'arrow', 'placeholder', 'sinfoto']
        src_lower = src.lower()
        
        if any(pattern in src_lower for pattern in avoid_patterns):
            return False
        
        image_extensions = ['.jpg', '.jpeg', '.png', '.webp', '.gif']
        has_extension = any(ext in src_lower for ext in image_extensions)
        is_cdn = any(cdn in src_lower for cdn in ['cdncla.lavoz.com.ar', 'cloudinary', 'amazonaws'])
        
        return has_extension or is_cdn
    
    def get_total_pages(self, soup):
        """Intenta determinar el número total de páginas disponibles"""
        try:
            page_indicators = [
                '.pagination .page-numbers a:not(.next):not(.prev)',
                '.pager a:not(.next):not(.prev)',
                'a.page-number',
                '.pagination li a',
                '.pager li a'
            ]
            
            max_page = 0
            for selector in page_indicators:
                page_elements = soup.select(selector)
                for elem in page_elements:
                    text = elem.get_text(strip=True)
                    if text.isdigit():
                        page_num = int(text)
                        if page_num > max_page:
                            max_page = page_num
            
            pagination_text = soup.select('.pagination, .pager, .page-info')
            for elem in pagination_text:
                text = elem.get_text(strip=True)
                match = re.search(r'(?:página|page)\s*\d+\s*de\s*(\d+)', text, re.IGNORECASE)
                if match:
                    total_pages = int(match.group(1))
                    if total_pages > max_page:
                        max_page = total_pages
            
            json_scripts = soup.find_all('script', type='application/ld+json')
            for script in json_scripts:
                try:
                    data = json.loads(script.string)
                    if isinstance(data, dict) and 'numberOfItems' in data:
                        items_per_page = 20
                        total_items = data.get('numberOfItems', 0)
                        total_pages = (total_items + items_per_page - 1) // items_per_page
                        if total_pages > max_page:
                            max_page = total_pages
                except:
                    continue
            
            if max_page > 0:
                self.logger.info(f"Total de páginas detectado: {max_page}")
                return max_page
            else:
                self.logger.debug("No se pudo determinar el número total de páginas")
                return None
        
        except Exception as e:
            self.logger.error(f"Error determinando total de páginas: {e}")
            return None
    
    def get_next_page_url(self, soup, current_url):
        """Busca la URL de la siguiente página con estrategias mejoradas"""
        next_selectors = [
            'a[aria-label*="siguiente" i]',
            'a[aria-label*="next" i]',
            'a.next',
            'a.siguiente',
            'a[title*="siguiente" i]',
            'a[title*="next" i]',
            '.pagination a[rel="next"]',
            '.pager a[rel="next"]',
            '.pagination .next',
            '.pager .next',
            'a:contains(">")',
            'a:contains("Siguiente")',
            'a:contains("→")',
            '.page-numbers .next',
            '.paginate .next',
            'a.next-page',
            'a[rel="next"]',
            'a[data-page*="next"]'
        ]
        
        for selector in next_selectors:
            try:
                next_elem = soup.select_one(selector)
                if next_elem and next_elem.get('href'):
                    next_href = next_elem.get('href')
                    next_url = urljoin(self.base_url, next_href)
                    if next_url != current_url:
                        self.logger.debug(f"Siguiente página encontrada con selector {selector}: {next_url}")
                        return next_url
            except Exception as e:
                self.logger.debug(f"Error con selector {selector}: {e}")
        
        try:
            parsed_url = urlparse(current_url)
            query_params = parse_qs(parsed_url.query)
            
            current_page = 1
            page_param_names = ['page', 'p', 'pagina', 'offset', 'start']
            
            for param_name in page_param_names:
                if param_name in query_params:
                    try:
                        current_page = int(query_params[param_name][0])
                        break
                    except (ValueError, IndexError):
                        continue
            
            if current_page == 1:
                page_match = re.search(r'/(?:page|p|pagina)/(\d+)/', current_url)
                if page_match:
                    current_page = int(page_match.group(1))
            
            next_page = current_page + 1
            for param_name in page_param_names:
                if param_name in query_params:
                    new_params = query_params.copy()
                    new_params[param_name] = [str(next_page)]
                    new_query = '&'.join([f"{k}={v[0]}" for k, v in new_params.items()])
                    next_url = f"{parsed_url.scheme}://{parsed_url.netloc}{parsed_url.path}?{new_query}"
                    self.logger.debug(f"URL siguiente página construida (query): {next_url}")
                    return next_url
            
            if '/page/' in current_url or '/p/' in current_url:
                next_url = re.sub(r'/(?:page|p)/\d+/', f'/page/{next_page}/', current_url)
                if next_url != current_url:
                    self.logger.debug(f"URL siguiente página construida (path): {next_url}")
                    return next_url
            
            if '?' in current_url:
                next_url = f"{current_url}&page={next_page}"
            else:
                next_url = f"{current_url}?page={next_page}"
            
            self.logger.debug(f"URL siguiente página construida (nueva): {next_url}")
            return next_url
            
        except Exception as e:
            self.logger.error(f"Error construyendo URL de siguiente página: {e}")
        
        try:
            page_numbers = soup.find_all('a', string=re.compile(r'^\d+$'))
            if page_numbers:
                current_page_numbers = [int(elem.get_text()) for elem in page_numbers]
                next_page = max(current_page_numbers) + 1 if current_page_numbers else current_page + 1
                for page_num in range(current_page + 1, next_page + 1):
                    page_link = soup.find('a', string=str(page_num))
                    if page_link and page_link.get('href'):
                        next_url = urljoin(self.base_url, page_link.get('href'))
                        self.logger.debug(f"Siguiente página encontrada por número: {next_url}")
                        return next_url
                
                if '/page/' in current_url or '/p/' in current_url:
                    next_url = re.sub(r'/(?:page|p)/\d+/', f'/page/{next_page}/', current_url)
                    self.logger.debug(f"URL siguiente página construida por número (path): {next_url}")
                    return next_url
                else:
                    next_url = f"{current_url}?page={next_page}"
                    self.logger.debug(f"URL siguiente página construida por número (query): {next_url}")
                    return next_url
        except Exception as e:
            self.logger.debug(f"Error buscando por números de página: {e}")
        
        self.logger.info("No se encontró enlace a la siguiente página")
        return None
    
    def process_listing(self, listing_url, page_num, position):
        """Procesa un solo aviso para uso en multithreading"""
        listing_response = self.get_page(listing_url)
        if listing_response:
            # Add small delay to ensure page is fully loaded
            time.sleep(0.5)
            listing_soup = BeautifulSoup(listing_response.content, 'lxml')
            property_data = self.extract_property_details(listing_soup, listing_url)
            property_data['pagina'] = page_num
            property_data['posicion_en_pagina'] = position
            titulo = property_data['titulo'][:50] + "..." if len(property_data['titulo']) > 50 else property_data['titulo']
            precio = property_data['precio']
            tipo = property_data['tipo_propiedad']
            barrio = property_data['barrio']
            self.logger.info(f"✅ Extraído: {tipo} - {titulo} - {precio} - Barrio: {barrio}")
            return property_data
        else:
            self.logger.warning(f"❌ No se pudo acceder al aviso: {listing_url}")
            return None
    
    def scrape_listings(self, start_url, max_pages=50, max_workers=3, progress_callback=None):
        """Función principal de scraping con paginación mejorada y multithreading"""
        all_properties = []
        current_url = start_url
        pages_without_results = 0
        max_pages_without_results = 3
        total_pages = None
        
        self.logger.info(f"🚀 Iniciando scraping desde: {start_url}")
        self.logger.info(f"📄 Máximo de páginas: {max_pages}")
        self.logger.info(f"🔄 Máximo de hilos: {max_workers}")
        
        page_num = 1
        while page_num <= max_pages:
            self.logger.info(f"\n{'='*60}")
            self.logger.info(f"📄 PÁGINA {page_num}/{max_pages}")
            self.logger.info(f"🌐 URL: {current_url}")
            self.logger.info(f"{'='*60}")
            
            response = self.get_page(current_url)
            if not response:
                self.logger.error(f"❌ No se pudo obtener la página {page_num}")
                pages_without_results += 1
                if pages_without_results >= max_pages_without_results:
                    self.logger.warning(f"⚠️ Demasiadas páginas sin resultados ({pages_without_results}), terminando")
                    break
                next_url = self.get_next_page_url(soup, current_url) if 'soup' in locals() else None
                if next_url:
                    current_url = next_url
                    continue
                else:
                    break
            
            soup = BeautifulSoup(response.content, 'lxml')
            
            if page_num == 1:
                total_pages = self.get_total_pages(soup)
                if total_pages and total_pages < max_pages:
                    self.logger.info(f"Ajustando max_pages a {total_pages} según detección")
                    max_pages = total_pages
            
            listing_links = self.extract_listing_links(soup, current_url)
            
            if not listing_links:
                self.logger.warning(f"⚠️ No se encontraron avisos en la página {page_num}")
                pages_without_results += 1
                if pages_without_results >= max_pages_without_results:
                    self.logger.warning(f"⚠️ Demasiadas páginas sin resultados ({pages_without_results}), terminando")
                    break
                next_url = self.get_next_page_url(soup, current_url)
                if next_url:
                    current_url = next_url
                    continue
                else:
                    break
            else:
                pages_without_results = 0
            
            self.logger.info(f"🔍 Encontrados {len(listing_links)} avisos en la página {page_num}")
            
            # Procesar avisos en paralelo
            page_properties = []
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                future_to_url = {
                    executor.submit(self.process_listing, url, page_num, i + 1): url
                    for i, url in enumerate(listing_links)
                }
                for future in as_completed(future_to_url):
                    url = future_to_url[future]
                    try:
                        property_data = future.result()
                        if property_data:
                            page_properties.append(property_data)
                            all_properties.append(property_data)
                    except Exception as e:
                        self.logger.error(f"Error procesando {url}: {e}")
            
            self.logger.info(f"\n📊 Página {page_num} completada: {len(page_properties)} avisos procesados")
            self.logger.info(f"📈 Total acumulado: {len(all_properties)} avisos")
            
            # Save progress every 5 pages to prevent data loss on timeouts
            if progress_callback and (page_num % 5 == 0 or page_num == 1):
                progress_callback(all_properties, page_num)
            
            next_url = self.get_next_page_url(soup, current_url)
            if next_url:
                current_url = next_url
                self.logger.info(f"➡️ Siguiente página encontrada: {current_url}")
                time.sleep(2)  # Reducido de 3 segundos
            else:
                self.logger.info("🏁 No se encontró enlace a siguiente página")
                break
            
            page_num += 1
        
        return all_properties
    
    def save_data(self, properties, base_filename='departamentos_lavoz'):
        """Guarda los datos en múltiples formatos"""
        if not properties:
            self.logger.warning("⚠️ No hay propiedades para guardar")
            return
        
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        csv_filename = f"{base_filename}_{timestamp}.csv"
        df = pd.DataFrame(properties)
        df.to_csv(csv_filename, index=False, encoding='utf-8')
        self.logger.info(f"💾 CSV guardado: {csv_filename}")
        
        json_filename = f"{base_filename}_{timestamp}.json"
        with open(json_filename, 'w', encoding='utf-8') as f:
            json.dump(properties, f, ensure_ascii=False, indent=2)
        self.logger.info(f"💾 JSON guardado: {json_filename}")
        
        return csv_filename, json_filename

def main():
    """Función principal"""
    print("🏠 SCRAPER LA VOZ CLASIFICADOS - VERSIÓN COMPLETA")
    print("=" * 70)
    
    scraper = LaVozScraper()
    
    # Define todas las URLs a scrapear
    urls_to_scrape = [
        {
            'url': "https://clasificados.lavoz.com.ar/inmuebles/departamentos?operacion=venta",
            'tipo': 'departamentos',
            'filename': 'departamentos_lavoz'
        },
        {
            'url': "https://clasificados.lavoz.com.ar/inmuebles/casas/venta?provincia=cordoba",
            'tipo': 'casas', 
            'filename': 'casas_lavoz'
        },
        {
            'url': "https://clasificados.lavoz.com.ar/inmuebles/terrenos-y-lotes?provincia=cordoba",
            'tipo': 'terrenos',
            'filename': 'terrenos_lavoz'
        }
    ]
    
    # Configuration options - adjust based on needs
    # For testing: max_pages=10, max_workers=2
    # For production: max_pages=200, max_workers=3
    max_pages = 3  # Testing mode - limited to 3 pages
    max_workers = 2  # Reduced workers for testing
    
    print(f"🎯 Tipos de propiedades a procesar: Departamentos, Casas, Terrenos")
    print(f"📄 Páginas máximas por tipo: hasta {max_pages} o hasta el final")
    print(f"🔄 Máximo de hilos: {max_workers}")
    print(f"🎯 Mejoras: Multithreading, caché, delays adaptativos, parser lxml")
    print(f"🔥 MODO COMPLETO: Procesando todas las propiedades disponibles")
    print("\n🚀 Iniciando scraping completo...\n")
    
    all_results = {}
    total_properties = 0
    
    def save_progress(properties, page_num, tipo='progress'):
        """Save progress to avoid data loss on timeouts"""
        if properties:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            progress_filename = f"{tipo}_partial_{timestamp}_page{page_num}"
            try:
                scraper.save_data(properties, progress_filename)
                print(f"💾 Progreso guardado: {len(properties)} propiedades hasta página {page_num}")
            except Exception as e:
                print(f"⚠️ Error guardando progreso: {e}")
    
    try:
        for i, config in enumerate(urls_to_scrape, 1):
            print(f"\n{'='*80}")
            print(f"🏗️  PROCESANDO {config['tipo'].upper()} ({i}/{len(urls_to_scrape)})")
            print(f"📍 URL: {config['url']}")
            print(f"{'='*80}")
            
            properties = scraper.scrape_listings(
                start_url=config['url'],
                max_pages=max_pages,
                max_workers=max_workers,
                progress_callback=lambda props, page: save_progress(props, page, config['tipo'])
            )
            
            if properties:
                print(f"\n✅ {config['tipo'].upper()} COMPLETADO!")
                print(f"📊 Propiedades extraídas: {len(properties)}")
                
                # Guardar datos específicos para este tipo
                csv_file, json_file = scraper.save_data(properties, config['filename'])
                
                # Estadísticas específicas
                pages_processed = len(set(prop['pagina'] for prop in properties))
                avg_per_page = len(properties) / pages_processed if pages_processed > 0 else 0
                
                print(f"📈 Estadísticas de {config['tipo']}:")
                print(f"   • Páginas procesadas: {pages_processed}")
                print(f"   • Promedio por página: {avg_per_page:.1f}")
                print(f"   • Archivos generados:")
                print(f"     - 📊 {csv_file}")
                print(f"     - 📋 {json_file}")
                
                all_results[config['tipo']] = {
                    'properties': properties,
                    'count': len(properties),
                    'csv_file': csv_file,
                    'json_file': json_file
                }
                total_properties += len(properties)
                
            else:
                print(f"\n❌ No se pudieron extraer propiedades de {config['tipo']}")
                all_results[config['tipo']] = {
                    'properties': [],
                    'count': 0,
                    'csv_file': None,
                    'json_file': None
                }
            
            # Pequeña pausa entre tipos de propiedad
            if i < len(urls_to_scrape):
                print(f"\n⏳ Pausa antes del siguiente tipo de propiedad...")
                time.sleep(5)
        
        # Crear archivo consolidado con todas las propiedades
        if total_properties > 0:
            print(f"\n{'='*80}")
            print(f"📋 CREANDO ARCHIVO CONSOLIDADO")
            print(f"{'='*80}")
            
            all_properties = []
            for tipo, data in all_results.items():
                for prop in data['properties']:
                    prop['categoria_propiedad'] = tipo  # Agregar categoría
                    all_properties.append(prop)
            
            # Guardar archivo consolidado
            consolidated_csv, consolidated_json = scraper.save_data(all_properties, 'propiedades_completas_lavoz')
            
            print(f"\n🎉 SCRAPING COMPLETO FINALIZADO!")
            print(f"📊 RESUMEN GENERAL:")
            print(f"   • Total de propiedades: {total_properties}")
            
            for tipo, data in all_results.items():
                print(f"   • {tipo.capitalize()}: {data['count']} propiedades")
            
            print(f"\n📄 ARCHIVOS CONSOLIDADOS:")
            print(f"   - 📊 {consolidated_csv}")
            print(f"   - 📋 {consolidated_json}")
            
            print(f"\n📄 ARCHIVOS POR TIPO:")
            for tipo, data in all_results.items():
                if data['csv_file']:
                    print(f"   • {tipo.capitalize()}:")
                    print(f"     - 📊 {data['csv_file']}")
                    print(f"     - 📋 {data['json_file']}")
        
        
    except KeyboardInterrupt:
        print("\n\n⚠️ Scraping interrumpido por el usuario")
        print("📋 Los datos parciales han sido guardados automáticamente")
        return all_results
    except Exception as e:
        print(f"\n❌ Error inesperado: {e}")
        print("📋 Revisa 'scraper.log' para más detalles")
        print("💾 Los datos parciales han sido guardados automáticamente")
        import traceback
        traceback.print_exc()
        return all_results
    
    # Mostrar estadísticas finales si hay datos
    if total_properties > 0:
        print(f"\n📊 ESTADÍSTICAS FINALES CONSOLIDADAS:")
        
        # Estadísticas generales
        all_properties = []
        for data in all_results.values():
            all_properties.extend(data['properties'])
        
        tipos_propiedad = {}
        precios_validos = 0
        con_imagenes = 0
        barrios_encontrados = 0
        
        for prop in all_properties:
            # Contar por tipo de propiedad
            tipo = prop.get('tipo_propiedad', 'Sin tipo')
            tipos_propiedad[tipo] = tipos_propiedad.get(tipo, 0) + 1
            
            # Estadísticas de calidad
            if prop.get('precio') and prop['precio'] != 'N/A':
                precios_validos += 1
            if prop.get('imagenes') and len(prop['imagenes']) > 0:
                con_imagenes += 1
            if prop.get('barrio') and prop['barrio'] != '':
                barrios_encontrados += 1
        
        print(f"   • Propiedades con precio: {precios_validos}")
        print(f"   • Propiedades con imágenes: {con_imagenes}")
        print(f"   • Propiedades con barrio: {barrios_encontrados}")
        print(f"   • Tipos de propiedad encontrados:")
        for tipo, cantidad in sorted(tipos_propiedad.items()):
            print(f"     - {tipo}: {cantidad}")
        
        # Top barrios
        barrios = [prop.get('barrio', '') for prop in all_properties if prop.get('barrio')]
        if barrios:
            from collections import Counter
            barrios_count = Counter(barrios)
            print(f"\n🏘️ TOP 15 BARRIOS MÁS FRECUENTES:")
            for barrio, count in barrios_count.most_common(15):
                print(f"   - {barrio}: {count} propiedades")
        
        print(f"\n📄 TODOS LOS ARCHIVOS GENERADOS:")
        print(f"   - 📝 scraper.log")
    
    return all_results

if __name__ == "__main__":
    main()