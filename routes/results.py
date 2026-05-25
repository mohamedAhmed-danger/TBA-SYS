"""
routes/results.py
GET /results        — summary + claims table
GET /results/<id>   — single claim detail
"""

import json
from flask import Blueprint, render_template, session, redirect, url_for, abort

results_bp = Blueprint('results', __name__)


def _load_results():
    path = session.get('results_path')
    if not path:
        return None
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return None


@results_bp.route('/results')
def show_results():
    results = _load_results()
    if results is None:
        return redirect(url_for('upload.index'))

    # Build summary
    total_claims    = len(results)
    approved_count  = sum(1 for r in results if r['status'] == 'APPROVED')
    partial_count   = sum(1 for r in results if r['status'] == 'PARTIAL')
    rejected_count  = sum(1 for r in results if r['status'] == 'REJECTED')
    total_billed    = sum(r.get('total_billed', 0) for r in results)
    total_approved  = sum(r.get('total_approved', 0) for r in results)
    total_rejected  = sum(r.get('total_rejected', 0) for r in results)

    summary = {
        'total_claims':   total_claims,
        'approved_count': approved_count,
        'partial_count':  partial_count,
        'rejected_count': rejected_count,
        'total_billed':   total_billed,
        'total_approved': total_approved,
        'total_rejected': total_rejected,
        'filename':       session.get('original_filename', 'claims.xlsx'),
    }

    return render_template('results.html', results=results, summary=summary)


@results_bp.route('/results/<form_id>')
def claim_detail(form_id):
    results = _load_results()
    if results is None:
        return redirect(url_for('upload.index'))

    claim = next((r for r in results if str(r['form_id']) == str(form_id)), None)
    if not claim:
        abort(404)

    return render_template('claim_detail.html', claim=claim)