import os
from dotenv import load_dotenv
load_dotenv()
 
GEMINI_API_KEY  = os.getenv('GEMINI_API_KEY', '')
FLASK_SECRET_KEY= os.getenv('FLASK_SECRET_KEY', 'revyai-dev-secret-2025')
DB_PATH         = os.getenv('DB_PATH', 'database/revyai.db')
UPLOAD_FOLDER   = os.getenv('UPLOAD_FOLDER', 'uploads')
DATA_RAW_PATH   = 'data/raw/'
POLICIES_JSON   = 'data/policies.json'
 