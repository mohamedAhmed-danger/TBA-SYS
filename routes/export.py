"""
routes/export.py
GET /export — adds decision columns to original Excel and returns as download
"""

import os
import json
import io
from flask import Blueprint, session, redirect, url_for, send_file
import pandas as pd
from openpyxl.styles import PatternFill, Font, Alignment
from openpyxl import load_workbook

export_bp = Blueprint('export', __name__)


@export_bp.route('/export')
def export_excel():
    results_path  = session.get('results_path')
    original_file = session.get('original_file')
    orig_filename = session.get('original_filename', 'claims.xlsx')

    if not results_path or not original_file:
        return redirect(url_for('upload.index'))

    try:
        with open(results_path, 'r', encoding='utf-8') as f:
            results = json.load(f)
    except Exception:
        return redirect(url_for('upload.index'))

    # Build a lookup: form_id + item_name → line result
    lookup: dict[str, dict] = {}
    for claim in results:
        for line in claim.get('lines', []):
            key = f"{claim['form_id']}|{line.get('item_name', '')}"
            lookup[key] = line

    # Read original Excel
    df = pd.read_excel(original_file, dtype=str)

    # Add new columns
    decisions, rej_codes, reasons_ar, reasons_en, failed_steps, approved_amts = [], [], [], [], [], []

    for _, row in df.iterrows():
        form_id   = str(row.get('Form ID', ''))
        item_name = str(row.get('Item Name', ''))
        key = f"{form_id}|{item_name}"
        line = lookup.get(key, {})

        decisions.append(line.get('decision', 'APPROVED'))
        rej_codes.append(line.get('rejection_code', '') or '')
        reasons_ar.append(line.get('reason_ar', '') or '')
        reasons_en.append(line.get('reason_en', '') or '')
        failed_steps.append(line.get('failed_step', '') or '')
        try:
            approved_amts.append(float(line.get('approved_amount', row.get('Claimed Gross Amount', 0)) or 0))
        except Exception:
            approved_amts.append(0.0)

    df['Decision']              = decisions
    df['Rejection Code']        = rej_codes
    df['Rejection Reason AR']   = reasons_ar
    df['Rejection Reason EN']   = reasons_en
    df['Failed Step']           = failed_steps
    df['Approved Amount']       = approved_amts

    # Write to buffer
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Results')
        ws = writer.sheets['Results']

        # Color-code Decision column
        decision_col = df.columns.get_loc('Decision') + 1
        fills = {
            'APPROVED': PatternFill('solid', fgColor='C6EFCE'),
            'PARTIAL':  PatternFill('solid', fgColor='FFEB9C'),
            'REJECTED': PatternFill('solid', fgColor='FFC7CE'),
        }
        for row_idx in range(2, len(df) + 2):
            cell = ws.cell(row=row_idx, column=decision_col)
            fill = fills.get(str(cell.value), None)
            if fill:
                cell.fill = fill
                cell.font = Font(bold=True)

        # Auto-fit columns (approximate)
        for col in ws.columns:
            max_len = max((len(str(c.value or '')) for c in col), default=10)
            ws.column_dimensions[col[0].column_letter].width = min(max_len + 2, 50)

    output.seek(0)
    download_name = orig_filename.replace('.xlsx', '_reviewed.xlsx').replace('.xls', '_reviewed.xlsx')

    return send_file(
        output,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name=download_name
    )