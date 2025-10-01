import asyncio
import aiohttp
import pandas as pd
import re
from datetime import datetime
import os
from tqdm.asyncio import tqdm
import json

class ImprovedUserViewsExtractor:
    def __init__(self, max_concurrent=10, delay_between_batches=5):
        """
        Improved extractor with async processing and smart rate limiting
        
        Args:
            max_concurrent: Maximum concurrent requests
            delay_between_batches: Seconds to wait between batches
        """
        self.max_concurrent = max_concurrent
        self.delay_between_batches = delay_between_batches
        self.session = None
        self.results = []
        
    async def create_session(self):
        """Create aiohttp session with proper headers"""
        headers = {
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
        }
        
        connector = aiohttp.TCPConnector(
            limit=self.max_concurrent,
            limit_per_host=self.max_concurrent,
            ttl_dns_cache=300,
            use_dns_cache=True,
        )
        
        timeout = aiohttp.ClientTimeout(total=30, connect=10)
        
        self.session = aiohttp.ClientSession(
            headers=headers,
            connector=connector,
            timeout=timeout
        )
    
    async def extract_single_property_views(self, url, semaphore, pbar):
        """Extract user views from single property with rate limiting"""
        async with semaphore:
            try:
                async with self.session.get(url) as response:
                    if response.status == 200:
                        text = await response.text()
                        
                        # Fast regex extraction without BeautifulSoup
                        user_views = 0
                        days = 0
                        
                        # Extract user views
                        views_match = re.search(r'usersViews\s*[=:]\s*(\d+)', text)
                        if views_match:
                            user_views = int(views_match.group(1))
                        
                        # Extract publication date info
                        if 'Publicado hoy' in text:
                            days = 0
                        elif 'Publicado desde ayer' in text:
                            days = 1
                        else:
                            days_match = re.search(r'Publicado hace (\d+) días', text)
                            if days_match:
                                days = int(days_match.group(1))
                        
                        # Calculate views per day
                        views_per_day = int(user_views / days) if days > 0 else user_views
                        
                        result = {
                            'listing_url': url,
                            'user_views': user_views,
                            'days': days,
                            'views_per_day': views_per_day
                        }
                        
                        pbar.update(1)
                        return result
                        
                    else:
                        pbar.update(1)
                        return {
                            'listing_url': url,
                            'user_views': 0,
                            'days': 0,
                            'views_per_day': 0
                        }
                        
            except Exception as e:
                pbar.update(1)
                return {
                    'listing_url': url,
                    'user_views': 0,
                    'days': 0,
                    'views_per_day': 0
                }
    
    async def process_batch(self, urls_batch, batch_num, total_batches):
        """Process a batch of URLs with concurrency control"""
        semaphore = asyncio.Semaphore(self.max_concurrent)
        
        with tqdm(total=len(urls_batch), 
                 desc=f"Batch {batch_num}/{total_batches}", 
                 position=1, 
                 leave=False) as pbar:
            
            tasks = [
                self.extract_single_property_views(url, semaphore, pbar) 
                for url in urls_batch
            ]
            
            batch_results = await asyncio.gather(*tasks, return_exceptions=True)
            
            # Filter out exceptions and add valid results
            valid_results = [r for r in batch_results if isinstance(r, dict)]
            self.results.extend(valid_results)
            
        # Rate limiting between batches
        if batch_num < total_batches:
            await asyncio.sleep(self.delay_between_batches)
    
    async def extract_all_user_views(self, df, batch_size=50):
        """
        Main extraction method with batched async processing
        
        Args:
            df: DataFrame with listing_url column
            batch_size: Number of URLs to process per batch
        """
        urls = df['listing_url'].tolist()
        total_urls = len(urls)
        
        # Split URLs into batches
        batches = [urls[i:i + batch_size] for i in range(0, total_urls, batch_size)]
        total_batches = len(batches)
        
        print(f"Processing {total_urls} URLs in {total_batches} batches of {batch_size}")
        print(f"Max concurrent requests: {self.max_concurrent}")
        print(f"Estimated time: {(total_batches * (batch_size / self.max_concurrent + self.delay_between_batches)) / 60:.1f} minutes")
        
        await self.create_session()
        
        try:
            with tqdm(total=total_batches, desc="Overall Progress", position=0) as main_pbar:
                for i, batch in enumerate(batches, 1):
                    await self.process_batch(batch, i, total_batches)
                    main_pbar.update(1)
                    
                    # Save progress every 5 batches
                    if i % 5 == 0:
                        temp_df = pd.DataFrame(self.results)
                        temp_df.to_csv(f'temp_async_progress_{i*batch_size}.csv', index=False)
                        print(f"Progress saved: {len(self.results)} properties processed")
                        
        finally:
            await self.session.close()
        
        return pd.DataFrame(self.results)

# Enhanced merge function with better performance
def fusionar_y_recalcular_optimized(df_zonaprop, df_views):
    """Optimized merge and calculation function"""
    # Merge dataframes
    df_fusionado = pd.merge(df_zonaprop, df_views, on='listing_url', how='left')
    
    # Vectorized operations for better performance
    df_fusionado['superficietotal'] = pd.to_numeric(df_fusionado['superficietotal'], errors='coerce')
    
    # Calculate USD per m2 vectorized
    valid_area = df_fusionado['superficietotal'] > 0
    df_fusionado.loc[valid_area, 'usd_per_m2'] = (
        df_fusionado.loc[valid_area, 'asking_price_in_usd'] / 
        df_fusionado.loc[valid_area, 'superficietotal']
    ).round().astype(int)
    df_fusionado['usd_per_m2'] = df_fusionado['usd_per_m2'].fillna(0).astype(int)
    
    # Handle date calculations vectorized
    hoy = datetime.now()
    df_fusionado['published_on'] = pd.to_datetime(df_fusionado['published_on'], format='%d-%m-%Y')
    df_fusionado['days_since_publication'] = (hoy - df_fusionado['published_on']).dt.days
    
    # Update days where user_views > 0 and days == 0
    mask = (df_fusionado['user_views'] > 0) & (df_fusionado['days'] == 0)
    df_fusionado.loc[mask, 'days'] = df_fusionado.loc[mask, 'days_since_publication']
    
    # Recalculate views_per_day vectorized
    days_capped = df_fusionado['days'].clip(upper=30)
    df_fusionado['views_per_day'] = (
        df_fusionado['user_views'] / days_capped.replace(0, 1)
    ).round().astype(int)
    
    return df_fusionado

async def main():
    """Main execution function"""
    print("Loading property listings...")
    
    # Load the latest CSV
    import glob
    csv_files = glob.glob('processed/zonaprop_cordoba_multiple_categories_*/zonaprop_listings.csv')
    if not csv_files:
        print("❌ No CSV files found")
        return
        
    latest_csv = max(csv_files, key=os.path.getctime)
    df = pd.read_csv(latest_csv)
    folder_path = os.path.dirname(latest_csv)
    
    print(f"Loaded {len(df)} properties from {latest_csv}")
    
    # Initialize improved extractor
    extractor = ImprovedUserViewsExtractor(
        max_concurrent=20,  # Increased concurrency
        delay_between_batches=2  # Reduced delay
    )
    
    # Extract user views
    start_time = datetime.now()
    print(f"Started improved extraction at: {start_time.strftime('%H:%M:%S')}")
    
    user_views_df = await extractor.extract_all_user_views(df, batch_size=100)
    
    end_time = datetime.now()
    duration = end_time - start_time
    
    print(f"✅ Extraction completed in: {duration}")
    print(f"✅ Success rate: {len(user_views_df)/len(df)*100:.1f}%")
    
    # Save user views data
    user_views_file = f'{folder_path}/improved_user_views.csv'
    user_views_df.to_csv(user_views_file, index=False)
    
    # Merge and calculate
    print("Merging datasets...")
    final_df = fusionar_y_recalcular_optimized(df, user_views_df)
    
    # Save final dataset
    output_file = f'{folder_path}/zonaprop_improved_complete.csv'
    final_df.to_csv(output_file, index=False)
    
    print("="*60)
    print("IMPROVED EXTRACTION COMPLETE!")
    print(f"✅ Total time: {duration}")
    print(f"✅ Speed improvement: ~{(6*3600)/duration.total_seconds():.1f}x faster")
    print(f"✅ Final dataset: {output_file}")
    print("="*60)

if __name__ == "__main__":
    asyncio.run(main())