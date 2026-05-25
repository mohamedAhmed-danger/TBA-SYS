"""
routes/upload.py
POST /upload — receives Excel file, runs processing, stores results
"""

import os
import uuid
import json
from flask import Blueprint, request, redirect, url_for, session, render_template, current_app

upload_bp = Blueprint('upload', __name__)


@upload_bp.route('/', methods=['GET'])
def index():
    return render_template('upload.html')


@upload_bp.route('/upload', methods=['POST'])
def upload():
    if 'file' not in request.files:
        return render_template('upload.html', error='لم يتم رفع أي ملف')

    file = request.files['file']
    if file.filename == '':
        return render_template('upload.html', error='لم يتم اختيار ملف')

    if not file.filename.endswith(('.xlsx', '.xls')):
        return render_template('upload.html', error='يجب أن يكون الملف بصيغة Excel (.xlsx)')

    # Save file to temp
    tmp_dir = current_app.config.get('UPLOAD_FOLDER', '/tmp/revyai_uploads')
    os.makedirs(tmp_dir, exist_ok=True)
    filename = f"{uuid.uuid4().hex}_{file.filename}"
    filepath = os.path.join(tmp_dir, filename)
    file.save(filepath)

    # Run processing
    try:
        from engine.processor import process_claim_file
        results = process_claim_file(filepath)
    except Exception as e:
        return render_template('upload.html', error=f'خطأ في معالجة الملف: {str(e)}')

    # Store results + filepath in session
    results_path = os.path.join(tmp_dir, f"{uuid.uuid4().hex}_results.json")
    with open(results_path, 'w', encoding='utf-8') as f:
        json.dump(results, f, ensure_ascii=False, default=str)

    session['results_path'] = results_path
    session['original_file'] = filepath
    session['original_filename'] = file.filename

    return redirect(url_for('results.show_results'))