"""
app.py — RevyAI Flask entry point
"""

import os
from flask import Flask
from dotenv import load_dotenv

load_dotenv()

from database.db import init_db
from engine.gemini_client import load_sop_rules
from routes.upload import upload_bp
from routes.results import results_bp
from routes.export import export_bp


def create_app():
    app = Flask(__name__)
    app.secret_key = os.getenv('FLASK_SECRET_KEY', 'dev-secret-revyai-2025')
    app.config['UPLOAD_FOLDER'] = '/app/uploads'
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024  # 50 MB

    # Add enumerate filter for templates
    app.jinja_env.filters['enumerate'] = enumerate

    # Init DB + load SOP rules
    init_db()
    load_sop_rules()

    # Register blueprints
    app.register_blueprint(upload_bp)
    app.register_blueprint(results_bp)
    app.register_blueprint(export_bp)

    return app


app = create_app()

if __name__ == '__main__':
    app.run(debug=os.getenv('FLASK_DEBUG', 'false') == 'false', host='0.0.0.0', port=3030)