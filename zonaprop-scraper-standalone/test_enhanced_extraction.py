#!/usr/bin/env python3

import pandas as pd
from extract_enhanced_property_data import extraer_datos_mejorados, fusionar_datos_mejorados
from datetime import datetime

if __name__ == "__main__":
    # Load test sample
    print("🔄 Testing enhanced extraction on small sample...")
    df_test = pd.read_csv("test_sample.csv")
    print(f"Testing with {len(df_test)} properties")
    
    # Test enhanced extraction
    start_time = datetime.now()
    enhanced_data = extraer_datos_mejorados(df_test, save_checkpoint=False)
    end_time = datetime.now()
    
    print(f"✅ Test extraction completed in {end_time - start_time}")
    print(f"✅ Processed {len(enhanced_data)} properties")
    
    # Show results
    if len(enhanced_data) > 0:
        print("\n📊 Sample results:")
        for idx, row in enhanced_data.iterrows():
            print(f"Property {idx + 1}:")
            print(f"  - URL: {row['listing_url']}")
            print(f"  - User views: {row.get('user_views', 0)}")
            print(f"  - Days: {row.get('days', 0)}")
            
            # Show enhanced fields
            enhanced_fields = [k for k, v in row.items() if k.startswith(('detailed_', 'additional_', 'property_', 'building_')) and pd.notna(v)]
            if enhanced_fields:
                print(f"  - Enhanced fields found: {len(enhanced_fields)}")
                for field in enhanced_fields[:3]:  # Show first 3
                    print(f"    • {field}: {row[field]}")
            else:
                print("  - No enhanced fields extracted")
            print()
        
        # Save test results
        enhanced_data.to_csv("test_enhanced_results.csv", index=False)
        print(f"✅ Test results saved to test_enhanced_results.csv")
        
        # Test merge
        final_test = fusionar_datos_mejorados(df_test, enhanced_data)
        final_test.to_csv("test_final_results.csv", index=False)
        print(f"✅ Test merge completed, saved to test_final_results.csv")
        
    else:
        print("❌ No data extracted in test")