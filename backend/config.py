import os
from pathlib import Path

from dotenv import load_dotenv


# ==========================================
# PROJECT DIRECTORY CONFIGURATION
# ==========================================

# Location of the backend folder
BACKEND_DIR = Path(__file__).resolve().parent

# Location of the main project folder
PROJECT_ROOT = BACKEND_DIR.parent


# ==========================================
# ENVIRONMENT VARIABLE CONFIGURATION
# ==========================================

# Load environment variables from the root .env file
load_dotenv(PROJECT_ROOT / ".env")


# Retrieve Gemini API key
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")


# Validate API key
if not GEMINI_API_KEY:
    raise RuntimeError(
        "GEMINI_API_KEY is missing. "
        "Please configure it in the project root .env file."
    )


# ==========================================
# APPLICATION FILE PATHS
# ==========================================

# Excel file containing user information
EXCEL_FILE_PATH = BACKEND_DIR / "Users.xlsx"

# JSON file containing interview history
HISTORY_FILE_PATH = BACKEND_DIR / "interview_history.json"


# ==========================================
# RESUME UPLOAD CONFIGURATION
# ==========================================

# Supported resume file extensions
ALLOWED_RESUME_EXTENSIONS = {
    ".pdf",
    ".docx"
}

# Maximum resume upload size: 5 MB
MAX_RESUME_SIZE_BYTES = 5 * 1024 * 1024



# ==========================================
# CORS CONFIGURATION
# ==========================================

# Trusted frontend origins allowed to access the backend
FRONTEND_ORIGINS = [
    "http://127.0.0.1:5500"
]