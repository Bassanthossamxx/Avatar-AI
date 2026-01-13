import os
from dotenv import load_dotenv
from pathlib import Path

env_path = Path(__file__).parent / '.env'
load_dotenv(dotenv_path=env_path)

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
LIVEAVATAR_API_KEY = os.getenv("LIVEAVATAR_API_KEY")

BACKEND_API_URL = os.getenv("BACKEND_API_URL")
BACKEND_USERNAME = os.getenv("BACKEND_SUPERUSER_USERNAME")
BACKEND_PASSWORD = os.getenv("BACKEND_SUPERUSER_PASSWORD")

HF_BASE_URL = os.getenv("HF_BASE_URL")
TTS_API_URL = os.getenv("TTS_API_URL")