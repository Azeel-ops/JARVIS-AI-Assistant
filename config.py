
import os
from dotenv import load_dotenv

# Load the API key from the .env file
load_dotenv()

# Get the Gemini API key
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

# Check whether the API key exists
if not GEMINI_API_KEY:
    raise ValueError("Gemini API key not found. Check your .env file.")
