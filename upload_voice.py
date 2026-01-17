import requests
import os
from dotenv import load_dotenv

# 1. Load credentials
load_dotenv()
API_KEY = os.getenv("LIVEAVATAR_API_KEY") 

# 2. Path to your voice file (Ensure it's a clean 1-2 min recording)
VOICE_FILE = r"C:\Users\shada\OneDrive\Desktop\avatar-ai-pro-core\ref_female.wav"

def upload_custom_voice(voice_name):
    url = "https://api.liveavatar.com/v1/voices"
    
    # Pro Headers: Lowercase 'x-api-key' is often preferred by the Pro gateway
    headers = {
        "accept": "application/json",
        "x-api-key": API_KEY,
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
    }

    if not os.path.exists(VOICE_FILE):
        print(f"❌ File not found: {VOICE_FILE}")
        return

    # Prepare multipart upload
    files = {
        'file': (os.path.basename(VOICE_FILE), open(VOICE_FILE, 'rb'), 'audio/wav')
    }
    data = {
        'name': voice_name
    }

    print(f"🚀 Uploading '{voice_name}' to LiveAvatar Pro...")
    
    try:
        # We add a long timeout (120s) because file uploads take time
        response = requests.post(url, headers=headers, data=data, files=files, timeout=120)
        
        if response.status_code == 200:
            res_json = response.json()
            # Extract voice_id from the data block
            voice_id = res_json.get("data", {}).get("voice_id")
            print(f"\n✅ SUCCESS!")
            print(f"🎤 Voice Name: {voice_name}")
            print(f"🆔 New Voice ID: {voice_id}")
            print("\nACTION: Copy this ID and update your DRF Backend or .env file.")
            return voice_id
        else:
            print(f"❌ API Error {response.status_code}: {response.text}")
    except Exception as e:
        print(f"❌ Connection Failed: {e}")

if __name__ == "__main__":
    if not API_KEY:
        print("❌ Error: LIVEAVATAR_API_KEY missing in .env")
    else:
        upload_custom_voice("Pro_Female_Arabic_Cloned")