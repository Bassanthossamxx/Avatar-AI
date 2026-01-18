# scripts/test_backend_fetch.py
import requests
import os
from dotenv import load_dotenv
from pathlib import Path
import json

def main():
    """
    This script tests the connection to the backend API by fetching a protected resource.
    It reads the URL and Superuser Token from the .env file in the project root.
    """
    # --- 1. LOAD ENVIRONMENT VARIABLES ---
    print("⏳ Loading configuration from .env file...")
    try:
        # --- CORRECTED PATH: Go up one level from 'scripts' to the project root ---
        env_path = Path(__file__).parent.parent / '.env'
        load_dotenv(dotenv_path=env_path)

        # --- CORRECTED VARIABLE NAME ---
        BASE_URL = os.getenv("BACKEND_API_URL")
        TOKEN = os.getenv("BACKEND_SUPERUSER_TOKEN")

        if not all([BASE_URL, TOKEN]):
            print("\n❌ ERROR: Missing `BACKEND_API_URL` or `BACKEND_SUPERUSER_TOKEN` in your .env file.")
            print("   Please run 'get_token.py' first and paste the token into your .env file.")
            return # Exit the function
        
        print("✅ Configuration loaded successfully.")
        
    except Exception as e:
        print(f"\n❌ ERROR: Could not load environment variables. {e}")
        return

    # --- 2. PREPARE AND SEND THE REQUEST ---
    headers = {
        "Authorization": f"Bearer {TOKEN}"
    }
    
    # According to the docs, this is a simple, protected endpoint we can test.
    endpoint = "/api/dashboard/business/"
    url = f"{BASE_URL}{endpoint}"
    
    print(f"\n🚀 Making a GET request to: {url}")
    
    try:
        response = requests.get(url, headers=headers)
        response.raise_for_status() 
        
        data = response.json()
        
        # --- CORRECTED LOGIC TO PARSE PAGINATED RESPONSE ---
        count = data.get("count", 0)
        results = data.get("results", [])
        
        print("\n✅ SUCCESS! Authentication was successful and data was fetched.")
        print(f"   The server responded with a {response.status_code} status code.")
        print(f"   Found {count} total businesses in the database. Displaying {len(results)}.")
        
        print("\n--- Business Data Received ---")
        # 'ensure_ascii=False' is important for correctly displaying Arabic characters
        print(json.dumps(results, indent=2, ensure_ascii=False))
        
    except requests.exceptions.HTTPError as e:
        print(f"\n❌ HTTP ERROR: {e.response.status_code}")
        print(f"   Response Body: {e.response.text}")
        print("\n   TROUBLESHOOTING:")
        print("   1. Is your `BACKEND_SUPERUSER_TOKEN` in the .env file correct and not expired?")
        print("   2. Is the `BACKEND_API_URL` correct?")
    except requests.exceptions.RequestException as e:
        print(f"\n❌ CONNECTION ERROR: Could not connect to the server.")
        print(f"   Error: {e}")
        print("\n   TROUBLESHOOTING:")
        print("   1. Is the backend server running?")
        print("   2. Is the `BACKEND_API_URL` in your .env file typed correctly?")
    except Exception as e:
        print(f"\n❌ An unexpected error occurred: {e}")

if __name__ == "__main__":
    main()