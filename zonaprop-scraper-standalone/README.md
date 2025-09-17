# Zonaprop Scraper - Standalone

This is a standalone version of the Zonaprop scraping notebook for collecting real estate data from Zonaprop Argentina.

## Setup

1. Create and activate the conda environment:
```bash
conda env create -f environment.yml
conda activate machinelearnear-zonaprop
```

2. Or install minimal dependencies with pip:
```bash
pip install cloudscraper beautifulsoup4 pandas tqdm
```

## Usage

1. Open the notebook:
```bash
jupyter notebook 02-scrape-zonaprop-listings.ipynb
```

2. Update the `SEARCH_URLS` variable in the notebook with your desired Zonaprop search URLs

3. Run all cells to:
   - Download HTML pages from Zonaprop
   - Extract property data into pandas DataFrames
   - Extract user engagement metrics (views)
   - Save processed data to CSV files

## Output

The notebook will create:
- `raw_data/zonaprop/` - HTML files from scraping
- `processed/` - CSV files with extracted property data

## Files Included

- `02-scrape-zonaprop-listings.ipynb` - Main scraping notebook
- `environment.yml` - Conda environment configuration
- `README.md` - This file

## Directory Structure

```
zonaprop-scraper-standalone/
├── 02-scrape-zonaprop-listings.ipynb
├── environment.yml
├── README.md
├── raw_data/zonaprop/          (created by notebook)
└── processed/                  (created by notebook)
```