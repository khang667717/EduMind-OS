#!/usr/bin/env python3
"""
download.py — EduMind OS v3.7
Download frontend libraries from CDN to local for offline serving.
"""

import urllib.request
import urllib.error
import os
import sys
import time

# Cấu hình: (url, đường_dẫn_local, fallback_url_if_needed)
files = [
    ("https://cdn.jsdelivr.net/npm/tailwindcss@3.4.17/dist/tailwind.min.js", 
     "static/js/lib/tailwindcss.js"),
    ("https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.js", 
     "static/js/lib/chart.js"),
    ("https://cdn.jsdelivr.net/npm/lucide@0.344.0/dist/umd/lucide.min.js", 
     "static/js/lib/lucide.js"),
]

# Fallback URLs (dùng jsdelivr nếu unpkg lỗi)
fallback_urls = {
    "lucide": "https://cdn.jsdelivr.net/npm/lucide@0.344.0/dist/umd/lucide.min.js",
}

def download_file(url, path, max_retries=3):
    """Download a file with retry logic."""
    for attempt in range(max_retries):
        try:
            print(f"  Attempt {attempt + 1}/{max_retries}: Downloading {url}")
            req = urllib.request.Request(
                url, 
                headers={'User-Agent': 'Mozilla/5.0 (EduMind/3.7)'}
            )
            with urllib.request.urlopen(req, timeout=30) as response:
                content = response.read()
                if len(content) < 100:
                    raise Exception(f"Downloaded file too small ({len(content)} bytes)")
                
                # Đảm bảo thư mục tồn tại
                os.makedirs(os.path.dirname(path), exist_ok=True)
                
                with open(path, 'wb') as out_file:
                    out_file.write(content)
                
                print(f"  ✓ Saved to {path} ({len(content)} bytes)")
                return True
                
        except urllib.error.URLError as e:
            print(f"  ✗ Network error: {e.reason}")
        except Exception as e:
            print(f"  ✗ Error: {str(e)}")
        
        if attempt < max_retries - 1:
            wait_time = 2 ** attempt
            print(f"  Retrying in {wait_time} seconds...")
            time.sleep(wait_time)
    
    return False


def main():
    print("=" * 50)
    print("EduMind OS - Downloading Frontend Libraries")
    print("=" * 50)
    
    success_count = 0
    fail_count = 0
    
    for url, path in files:
        print(f"\n📥 Processing: {os.path.basename(path)}")
        
        if download_file(url, path):
            success_count += 1
        else:
            # Thử fallback nếu có
            if "lucide" in url and "lucide" in fallback_urls:
                print(f"  Trying fallback URL for lucide...")
                if download_file(fallback_urls["lucide"], path):
                    success_count += 1
                    continue
            fail_count += 1
    
    print("\n" + "=" * 50)
    print(f"Download complete: {success_count} succeeded, {fail_count} failed")
    
    if fail_count > 0:
        print("\n⚠️  WARNING: Some libraries failed to download.")
        print("   The app will fall back to CDN or may not work correctly.")
        sys.exit(1)
    else:
        print("\n✅ All frontend libraries downloaded successfully.")
        sys.exit(0)


if __name__ == "__main__":
    main()