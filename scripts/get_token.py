# scripts/get_token.py
import requests
import json
import os
from dotenv import load_dotenv
from pathlib import Path

def get_superuser_token():
    """
    Logs in as a superuser using the URL from the .env file and prints the access token.
    """
    
    # --- 1. LOAD CONFIGURATION ---
    print("⏳ Loading configuration...")
    try:
        # Go up one directory from 'scripts' to find the '.env' file
        env_path = Path(__file__).parent.parent / '.env'
        load_dotenv(dotenv_path=env_path)

        # Load the NEW base URL from the environment variables
        BASE_URL = os.getenv("BACKEND_API_URL")
        
        if not BASE_URL:
            print("\n❌ ERROR: `BACKEND_API_URL` not found in your .env file.")
            return

    except Exception as e:
        print(f"\n❌ ERROR: Could not load .env file. {e}")
        return

    # --- 2. PREPARE REQUEST ---
    LOGIN_ENDPOINT = "/api/superuser/login/"
    USERNAME = "admin"  # Superuser credential
    PASSWORD = "123"    # Superuser credential
    
    url = f"{BASE_URL}{LOGIN_ENDPOINT}"
    
    payload = {
        "username": USERNAME,
        "password": PASSWORD
    }
    
    headers = {
        "Content-Type": "application/json"
    }
    
    print(f"\n🚀 Sending login request to: {url}")
    
    # --- 3. EXECUTE REQUEST AND PRINT TOKEN ---
    try:
        response = requests.post(url, headers=headers, json=payload)
        response.raise_for_status() # Raise an error for non-200 responses
        
        data = response.json()
        
        if "access" in data:
            access_token = data["access"]
            print("\n✅ SUCCESS! Login successful.")
            print("\n--- YOUR NEW ACCESS TOKEN ---")
            print(access_token)
            print("---------------------------")
            print("\nACTION: Copy the token above and paste it into your .env file as `BACKEND_SUPERUSER_TOKEN`.")
        else:
            print("\n❌ ERROR: Login succeeded, but no 'access' token was found in the response.")
            print("   Full Response:", data)

    except requests.exceptions.HTTPError as e:
        print(f"\n❌ HTTP ERROR: {e.response.status_code}")
        print(f"   Response Body: {e.response.text}")
        print("\n   TROUBLESHOOTING: Check if the username, password, and URL are correct.")
    except requests.exceptions.RequestException as e:
        print(f"\n❌ CONNECTION ERROR: Could not connect to the server.")
        print(f"   Error: {e}")
        print("\n   TROUBLESHOOTING: Is the backend server running and the URL correct?")
    except Exception as e:
        print(f"\n❌ An unexpected error occurred: {e}")

if __name__ == "__main__":
    get_superuser_token()