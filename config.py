# config.py
import os
from dotenv import load_dotenv
from pathlib import Path

# This robust path ensures it finds the .env file
env_path = Path(__file__).parent / '.env'
load_dotenv(dotenv_path=env_path)

# Load all the necessary variables from the .env file
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
BACKEND_API_URL = os.getenv("BACKEND_API_URL")

# --- THESE ARE THE MISSING LINES ---
BACKEND_USERNAME = os.getenv("BACKEND_SUPERUSER_USERNAME")
BACKEND_PASSWORD = os.getenv("BACKEND_SUPERUSER_PASSWORD")