#!/usr/bin/env python3

import pandas as pd
import cloudscraper
import re
import json
import string
from bs4 import BeautifulSoup
from tqdm import tqdm
from datetime import datetime
import os
import time
import random

def extract_enhanced_property_data(soup, listing_url):
    """
    Extract comprehensive property data from individual property page
    """
    result = {
        'listing_url': listing_url,
        'user_views': 0,
        'days': 0,
        'views_per_day': 0
    }
    
    try:
        # Extract user views and antiquity (existing functionality)
        scripts = soup.find_all('script')
        for script in scripts:
            if script.string and ('usersViews' in script.string or 'antiquity' in script.string):
                # Extract user views - handle both number and false values
                match_users_views = re.search(r'usersViews\s*=\s*(\d+)', script.string)
                if match_users_views:
                    users_views = int(match_users_views.group(1))
                elif 'usersViews =  false' in script.string:
                    users_views = 0
                else:
                    users_views = 0
                result['user_views'] = users_views
                
                # Extract antiquity
                match_antiquity = re.search(r"antiquity\s*=\s*'Publicado hace (\d+) días'", script.string)
                if match_antiquity:
                    antiquity = int(match_antiquity.group(1))
                elif 'Publicado hoy' in script.string:
                    antiquity = 0
                elif 'Publicado desde ayer' in script.string:
                    antiquity = 1
                elif 'Publicado desde hace 1' in script.string:
                    antiquity = 1
                else:
                    antiquity = 0
                
                result['days'] = antiquity
                
                # Calculate views per day
                if users_views > 0 and antiquity > 0:
                    result['views_per_day'] = int(users_views / antiquity)
                else:
                    result['views_per_day'] = users_views
                break
        
        # Try to extract additional data from window.__PRELOADED_STATE__
        preloaded_script = soup.find('script', id='preloadedData')
        if not preloaded_script:
            # Look for any script containing window.__PRELOADED_STATE__
            scripts = soup.find_all('script')
            for s in scripts:
                if s.string and 'window.__PRELOADED_STATE__' in s.string:
                    preloaded_script = s
                    break
        
        if preloaded_script and preloaded_script.string:
            try:
                # Extract JSON data
                json_match = re.search(r'window\.__PRELOADED_STATE__ = ({.*?});', preloaded_script.string, re.DOTALL | re.MULTILINE)
                if json_match:
                    data = json.loads(json_match.group(1))
                    
                    # Extract property details from the JSON structure
                    if 'postingView' in data and 'posting' in data['postingView']:
                        posting = data['postingView']['posting']
                        
                        # Price information
                        if 'priceOperationTypes' in posting and posting['priceOperationTypes']:
                            price_info = posting['priceOperationTypes'][0]
                            if 'prices' in price_info and price_info['prices']:
                                result['detailed_price_usd'] = price_info['prices'][0].get('amount')
                                result['price_currency'] = price_info['prices'][0].get('currency', '')
                        
                        # Expenses
                        if 'expenses' in posting and posting['expenses']:
                            result['detailed_expenses'] = posting['expenses'].get('amount')
                            result['expenses_currency'] = posting['expenses'].get('currency', '')
                        
                        # Main features (more detailed than basic extraction)
                        if 'mainFeatures' in posting:
                            for feature_id, feature_details in posting['mainFeatures'].items():
                                if isinstance(feature_details, dict) and 'label' in feature_details:
                                    label = feature_details['label'].lower().replace(' ', '_').translate(str.maketrans('', '', string.punctuation))
                                    value = feature_details.get('value', feature_details.get('formattedValue', ''))
                                    result[f'detailed_{label}'] = value
                        
                        # Additional features not in basic extraction
                        if 'additionalFeatures' in posting:
                            for category, features in posting['additionalFeatures'].items():
                                if isinstance(features, dict):
                                    for feature_id, feature_details in features.items():
                                        if isinstance(feature_details, dict) and 'label' in feature_details:
                                            label = feature_details['label'].lower().replace(' ', '_').translate(str.maketrans('', '', string.punctuation))
                                            value = feature_details.get('value', feature_details.get('formattedValue', ''))
                                            result[f'additional_{label}'] = value
                        
                        # Property condition and characteristics
                        if 'propertyCondition' in posting:
                            result['property_condition'] = posting['propertyCondition'].get('name', '')
                        
                        # Building information
                        if 'building' in posting and posting['building']:
                            building = posting['building']
                            result['building_name'] = building.get('name', '')
                            result['building_floors'] = building.get('floors')
                            result['building_units'] = building.get('units')
                            result['building_year'] = building.get('year')
                        
                        # Contact information
                        if 'contactInfo' in posting:
                            contact = posting['contactInfo']
                            result['contact_phone'] = contact.get('phone', '')
                            result['contact_email'] = contact.get('email', '')
                        
                        # Images count and details
                        if 'visiblePictures' in posting and posting['visiblePictures']:
                            pictures = posting['visiblePictures'].get('pictures', [])
                            result['total_images'] = len(pictures)
                            
                        # Video availability
                        if 'videos' in posting:
                            result['has_video'] = len(posting.get('videos', [])) > 0
                            result['video_count'] = len(posting.get('videos', []))
                        
                        # Virtual tour
                        if 'virtualTour' in posting:
                            result['has_virtual_tour'] = bool(posting['virtualTour'])
                            
                        # Floor plan
                        if 'floorPlan' in posting:
                            result['has_floor_plan'] = bool(posting['floorPlan'])
            
            except (json.JSONDecodeError, KeyError, AttributeError) as e:
                # If JSON parsing fails, continue with basic extraction
                pass
        
        # Extract additional elements from HTML structure
        try:
            # Property title - try multiple selectors
            title_elem = soup.find('h1', class_=re.compile(r'title|heading|Title'))
            if not title_elem:
                title_elem = soup.find('h1')
            if not title_elem:
                title_elem = soup.find('title')
            if title_elem:
                result['property_title'] = title_elem.get_text(strip=True)
            
            # Property description - try multiple approaches
            desc_selectors = [
                {'tag': 'div', 'class': re.compile(r'description|Description|detail|Detail')},
                {'tag': 'section', 'class': re.compile(r'description|Description')},
                {'tag': 'div', 'id': re.compile(r'description|Description')},
                {'tag': 'p', 'class': re.compile(r'description|Description')}
            ]
            
            for selector in desc_selectors:
                desc_elem = soup.find(selector['tag'], selector.get('class') or selector.get('id'))
                if desc_elem:
                    desc_text = desc_elem.get_text(strip=True)
                    if len(desc_text) > 50:  # Only use if substantial content
                        result['property_description'] = desc_text[:500]
                        break
            
            # Extract price information from HTML if not found in JSON
            price_selectors = [
                {'class': re.compile(r'price|Price|precio|Precio')},
                {'class': re.compile(r'amount|Amount|valor|Valor')}
            ]
            
            for selector in price_selectors:
                price_elem = soup.find('span', selector) or soup.find('div', selector)
                if price_elem:
                    price_text = price_elem.get_text(strip=True)
                    # Extract numeric price
                    price_match = re.search(r'[\$USD]*\s*([\d,\.]+)', price_text)
                    if price_match:
                        try:
                            price_value = float(price_match.group(1).replace(',', ''))
                            result['html_extracted_price'] = price_value
                            break
                        except:
                            pass
            
            # Extract features and amenities from lists
            feature_lists = soup.find_all('ul') + soup.find_all('ol')
            all_features = []
            
            for ul in feature_lists:
                items = ul.find_all('li')
                if len(items) > 2:  # Only consider lists with multiple items
                    features = [item.get_text(strip=True) for item in items if len(item.get_text(strip=True)) > 3]
                    all_features.extend(features[:5])  # Limit per list
            
            if all_features:
                result['html_features'] = '|'.join(all_features[:15])  # Limit total features
            
            # Extract contact information
            contact_patterns = [
                r'(\d{2,4}[-\s]?\d{3,4}[-\s]?\d{3,4})',  # Phone numbers
                r'([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})'  # Email addresses
            ]
            
            page_text = soup.get_text()
            for pattern in contact_patterns:
                matches = re.findall(pattern, page_text)
                if matches:
                    if 'phone' not in pattern:  # Email pattern
                        result['html_contact_email'] = matches[0]
                    else:  # Phone pattern
                        result['html_contact_phone'] = matches[0]
            
            # Extract square meters / surface area
            surface_patterns = [
                r'(\d+(?:,\d+)?)\s*m²',
                r'(\d+(?:,\d+)?)\s*metros',
                r'superficie[:\s]+(\d+(?:,\d+)?)',
            ]
            
            for pattern in surface_patterns:
                match = re.search(pattern, page_text, re.IGNORECASE)
                if match:
                    try:
                        surface = float(match.group(1).replace(',', '.'))
                        result['html_surface_m2'] = surface
                        break
                    except:
                        pass
            
            # Extract number of rooms/bedrooms/bathrooms
            room_patterns = [
                (r'(\d+)\s*(?:dormitorio|habitacion|bedroom)', 'bedrooms'),
                (r'(\d+)\s*(?:baño|bathroom)', 'bathrooms'),
                (r'(\d+)\s*(?:ambiente|room)', 'rooms'),
                (r'(\d+)\s*(?:cochera|garage)', 'parking_spaces')
            ]
            
            for pattern, field_name in room_patterns:
                match = re.search(pattern, page_text, re.IGNORECASE)
                if match:
                    try:
                        result[f'html_{field_name}'] = int(match.group(1))
                    except:
                        pass
            
        except Exception as e:
            # Continue if HTML parsing fails
            pass
            
    except Exception as e:
        print(f"Error extracting enhanced data from {listing_url}: {str(e)}")
    
    return result

def extraer_datos_mejorados(df, resume_from=0, save_checkpoint=True):
    """
    Enhanced extraction function that gets comprehensive property data
    """
    scraper = cloudscraper.create_scraper(delay=20)
    resultados = []
    
    # Load existing checkpoint if available
    checkpoint_file = "enhanced_extraction_checkpoint.csv"
    if os.path.exists(checkpoint_file) and resume_from == 0:
        print("Loading existing checkpoint...")
        existing_df = pd.read_csv(checkpoint_file)
        resultados = existing_df.to_dict('records')
        resume_from = len(resultados)
        print(f"Resuming from property {resume_from}")
    
    urls_to_process = df['listing_url'].iloc[resume_from:].tolist()
    total_processed = resume_from
    consecutive_errors = 0
    
    for i, url in enumerate(tqdm(urls_to_process, desc="Extracting enhanced property data", initial=resume_from, total=len(df))):
        try:
            # Random delay to avoid rate limiting
            time.sleep(random.uniform(1.0, 3.0))
            
            res = scraper.get(url, timeout=30)
            
            if res.status_code == 200:
                consecutive_errors = 0
                soup = BeautifulSoup(res.text, 'html.parser')
                property_data = extract_enhanced_property_data(soup, url)
                resultados.append(property_data)
                
            elif res.status_code == 410:
                # Property no longer available
                resultados.append({
                    'listing_url': url,
                    'user_views': 0,
                    'days': 0,
                    'views_per_day': 0,
                    'status': 'property_gone'
                })
                consecutive_errors += 1
                
            elif res.status_code == 429:
                print(f"Rate limited. Waiting 60 seconds...")
                time.sleep(60)
                consecutive_errors += 1
                continue
                
            elif res.status_code in [403, 500, 502, 503, 504]:
                wait_time = min(60, 5 * (consecutive_errors + 1))
                print(f"Server error {res.status_code}. Waiting {wait_time}s...")
                time.sleep(wait_time)
                consecutive_errors += 1
                
                # Add empty result
                resultados.append({
                    'listing_url': url,
                    'user_views': 0,
                    'days': 0,
                    'views_per_day': 0,
                    'status': f'error_{res.status_code}'
                })
            else:
                print(f'Unexpected status code {res.status_code} for URL: {url}')
                consecutive_errors += 1
                resultados.append({
                    'listing_url': url,
                    'user_views': 0,
                    'days': 0,
                    'views_per_day': 0,
                    'status': f'error_{res.status_code}'
                })
                
        except Exception as e:
            print(f'Error processing URL {url}: {str(e)}')
            consecutive_errors += 1
            resultados.append({
                'listing_url': url,
                'user_views': 0,
                'days': 0,
                'views_per_day': 0,
                'status': 'exception'
            })
        
        total_processed += 1
        
        # Save checkpoint every 50 properties (more frequent for enhanced extraction)
        if save_checkpoint and total_processed % 50 == 0:
            checkpoint_df = pd.DataFrame(resultados)
            checkpoint_df.to_csv(checkpoint_file, index=False)
            print(f"\nCheckpoint saved at {total_processed} properties")
        
        # Handle consecutive errors
        if consecutive_errors > 10:
            print(f"\nToo many consecutive errors ({consecutive_errors}). Increasing delay...")
            time.sleep(30)
            consecutive_errors = 0
            scraper = cloudscraper.create_scraper(delay=40)
            
        # Progress report every 100 items
        if total_processed % 100 == 0:
            success_rate = len([r for r in resultados if r.get('user_views', 0) > 0]) / len(resultados) * 100
            enhanced_data_rate = len([r for r in resultados if len(r.keys()) > 5]) / len(resultados) * 100
            print(f"\nProgress: {total_processed}/{len(df)} ({total_processed/len(df)*100:.1f}%)")
            print(f"Success rate (views): {success_rate:.1f}%")
            print(f"Enhanced data rate: {enhanced_data_rate:.1f}%")

    # Clean up checkpoint file when done
    if save_checkpoint and os.path.exists(checkpoint_file):
        os.remove(checkpoint_file)
    
    return pd.DataFrame(resultados)

def fusionar_datos_mejorados(df_zonaprop, df_enhanced):
    """
    Merge basic listings with enhanced extracted data
    """
    df_fusionado = pd.merge(df_zonaprop, df_enhanced, on='listing_url', how='left')
    
    # Recalculate views per day with published date fallback
    hoy = datetime.now()
    
    for index, row in df_fusionado.iterrows():
        try:
            # Calculate USD per m2 if not already present
            if 'usd_per_m2' not in df_fusionado.columns or pd.isna(row.get('usd_per_m2')):
                try:
                    superficietotal = float(row['superficietotal']) if pd.notna(row.get('superficietotal')) else None
                except (ValueError, KeyError):
                    superficietotal = None
                
                price_field = 'detailed_price_usd' if 'detailed_price_usd' in row and pd.notna(row['detailed_price_usd']) else 'asking_price_in_usd'
                
                if superficietotal and superficietotal > 0 and pd.notna(row.get(price_field)):
                    df_fusionado.at[index, 'usd_per_m2'] = int(row[price_field] / superficietotal)
                else:
                    df_fusionado.at[index, 'usd_per_m2'] = 0
            
            # Enhanced days calculation
            if pd.notna(row.get('user_views')) and row.get('user_views', 0) > 0 and row.get('days', 0) == 0:
                try:
                    fecha_publicacion = datetime.strptime(row['published_on'], '%d-%m-%Y')
                    diferencia_dias = (hoy - fecha_publicacion).days
                    df_fusionado.at[index, 'days'] = diferencia_dias
                except:
                    diferencia_dias = row.get('days', 0) if pd.notna(row.get('days')) else 0
            else:
                diferencia_dias = row.get('days', 0) if pd.notna(row.get('days')) else 0

            # Update views_per_day
            if pd.notna(row.get('user_views')) and diferencia_dias > 0:
                df_fusionado.at[index, 'views_per_day'] = int(row['user_views'] / min(diferencia_dias, 30))
            else:
                df_fusionado.at[index, 'views_per_day'] = int(row.get('user_views', 0)) if pd.notna(row.get('user_views')) else 0
                
        except Exception as e:
            print(f"Error processing row {index}: {str(e)}")
            continue
    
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
    checkpoint_file = "enhanced_extraction_checkpoint.csv"
    if os.path.exists(checkpoint_file):
        existing_df = pd.read_csv(checkpoint_file)
        resume_from = len(existing_df)
        print(f"Found checkpoint with {resume_from} properties already processed")
    
    # Enhanced extraction
    print(f"🔄 Enhanced extraction for {len(df_listings)} properties...")
    print("Features: User views + comprehensive property details from individual pages")
    print("This process will take longer but provide much more detailed data.")
    
    start_time = datetime.now()
    enhanced_data = extraer_datos_mejorados(df_listings, resume_from=resume_from)
    end_time = datetime.now()
    
    print(f"✅ Enhanced extraction completed in {end_time - start_time}")
    print(f"✅ Successfully processed {len(enhanced_data)} properties")
    
    # Calculate success metrics
    successful_views = len([r for _, r in enhanced_data.iterrows() if r.get('user_views', 0) > 0])
    enhanced_properties = len([r for _, r in enhanced_data.iterrows() if len([k for k in r.keys() if not pd.isna(r[k])]) > 5])
    
    print(f"✅ Properties with user views: {successful_views}")
    print(f"✅ Properties with enhanced data: {enhanced_properties}")
    
    # Merge datasets
    print("🔄 Merging datasets...")
    final_data = fusionar_datos_mejorados(df_listings, enhanced_data)
    
    # Save enhanced dataset
    output_file = "processed/zonaprop_cordoba_20250831_224051/zonaprop_enhanced_complete.csv"
    final_data.to_csv(output_file, index=False)
    
    print(f"\n🎉 ENHANCED PROCESS COMPLETE!")
    print(f"✅ Total properties: {len(final_data)}")
    print(f"✅ Enhanced dataset saved: {output_file}")
    print(f"✅ Processing time: {end_time - start_time}")
    
    # Show sample of new columns extracted
    new_columns = [col for col in final_data.columns if col.startswith(('detailed_', 'additional_', 'property_', 'building_', 'contact_', 'has_', 'total_'))]
    if new_columns:
        print(f"✅ New data fields extracted: {len(new_columns)}")
        print(f"   Sample fields: {', '.join(new_columns[:10])}")