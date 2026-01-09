import sys
import os
import asyncio
import json

# Add current directory to path
sys.path.append(os.getcwd())

async def main():
    print("--- CONTENT OF payload/nic.json ---")
    try:
        with open("payload/nic.json", "r", encoding="utf-8") as f:
            print(f.read())
    except Exception as e:
        print(f"Error reading payload/nic.json: {e}")
    print("-----------------------------------")

    # Mock arguments to ensure 'nic' mode is selected for config loading
    # We need to set this before importing core.config because it parses args at module level
    sys.argv = ["reproduce.py", "-m", "nic"]
    
    try:
        from core.config import settings
        print(f"Loaded settings for mode: nic")
        print(f"Browser launch type: {settings.json.browser_launch}")
        print(f"Headless from settings: {settings.json.headless}")
        
        from scrapers.config import SCRAPING
        from playwright.async_api import async_playwright

        print("Attempting to launch browser using SCRAPING.launch_browser...")
        async with async_playwright() as p:
            try:
                # Mock parameters
                page, browser, context = await SCRAPING.launch_browser(p, num_hilos=1, hilo_id=0, using_proxy=False)
                print("Browser launched successfully!")
                print(f"Page title: {await page.title()}")
                await asyncio.sleep(2)
                await browser.close()
                print("Browser closed.")
            except Exception as e:
                print(f"Error launching browser: {e}")
                import traceback
                traceback.print_exc()

    except Exception as e:
        print(f"Error during import or execution: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(main())
