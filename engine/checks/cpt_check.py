"""
engine/checks/cpt_check.py
━━━━━━━━━━━━━━━━━━━━━━━━━━
Step 4 — CPT Code Software Check

Checks (in order, stop on first fail):
  1. هل الكود موجود في الـ DB؟     → لو مش موجود: APPROVE (pass to Gemini)
  2. هل في تعارض مع الـ gender؟   → gender_restriction check
  3. هل في تعارض مع الـ age؟      → min_age / max_age check
"""

import re
from database.db import get_conn


def parse_cpt_code(item_name: str) -> str | None:
    """
    Try to extract a CPT code from the item name or a dedicated CPT column.

    CPT codes are:
      - 5-char alphanumeric: 99213, 00100, 0001F, G0008
      - Sometimes embedded in item name: 'CPT 99213 - Office Visit'

    Returns the code as string, or None if not found.
    """
    if not item_name:
        return None

    raw = str(item_name).strip()

    # Pattern 1: explicit 'CPT XXXXX'
    m = re.search(r'\bCPT\s*:?\s*([A-Z0-9]{4,6})\b', raw, re.IGNORECASE)
    if m:
        return m.group(1).upper()

    # Pattern 2: standalone 5-char code at start (e.g. '99213 - Office Visit')
    m = re.match(r'^([A-Z0-9]{4,6})\s*[-–\s]', raw)
    if m:
        candidate = m.group(1)
        # Must look like a CPT (starts with digit or letter + digits)
        if re.match(r'^[0-9A-Z]{4,6}$', candidate):
            return candidate

    # Pattern 3: pure numeric 4-5 digit standalone
    m = re.match(r'^(\d{4,5})$', raw.strip())
    if m:
        return m.group(1)

    return None


def check_cpt(row: dict, member: dict) -> dict:
    """
    Main CPT check function.

    Args:
        row:    dict of one claim line (from Excel)
        member: dict from member table

    Returns:
        {
            'pass': bool,
            'cpt_code': str or None,
            'cpt_found': bool,
            'cpt_name': str,
            'reason_ar': str,
            'reason_en': str,
        }
    """

    result = {
        'pass': True,
        'cpt_code': None,
        'cpt_found': False,
        'cpt_name': None,
        'reason_ar': None,
        'reason_en': None,
    }

    # ── Try to find CPT code ──────────────────────────────────────────────────
    # Check dedicated column first, then try to parse from item name
    cpt_raw = (
        row.get('CPT Code') or
        row.get('CPT') or
        row.get('cpt_code') or
        row.get('Procedure Code') or
        ''
    )

    cpt_code = None
    if cpt_raw:
        cpt_code = str(cpt_raw).strip()
    else:
        # Try to extract from item name
        item_name = row.get('Item Name') or row.get('item_name') or ''
        cpt_code = parse_cpt_code(str(item_name))

    result['cpt_code'] = cpt_code

    # ── No CPT code found → pass to Gemini ───────────────────────────────────
    if not cpt_code:
        result['reason_en'] = 'No CPT code identified — passed to AI review'
        result['reason_ar'] = 'لم يتم تحديد كود CPT — تم التمرير للمراجعة الذكية'
        return result

    # ── Query DB ──────────────────────────────────────────────────────────────
    conn = get_conn()
    try:
        cpt = conn.execute(
            "SELECT * FROM cpt_code WHERE cpt_code = ?", (cpt_code,)
        ).fetchone()
    finally:
        conn.close()

    # ── CHECK 1: Code not in DB → APPROVE ────────────────────────────────────
    if not cpt:
        result['cpt_found'] = False
        result['cpt_name']  = cpt_code
        result['reason_en'] = f'CPT code {cpt_code} not in reference list — passed to AI review'
        result['reason_ar'] = f'كود CPT {cpt_code} غير موجود في القائمة المرجعية — تم التمرير للمراجعة الذكية'
        return result

    result['cpt_found'] = True
    result['cpt_name']  = cpt['short_description'] or cpt_code

    # ── CHECK 2: Gender restriction ───────────────────────────────────────────
    gender_restriction = cpt['gender_restriction']   # 'Male', 'Female', or None
    member_gender      = member.get('gender', '')

    if gender_restriction and member_gender:
        if gender_restriction.strip() != member_gender.strip():
            result['pass'] = False
            result['reason_en'] = (
                f'CPT {cpt_code} ({cpt["short_description"]}) is restricted to '
                f'{gender_restriction} patients. Member is {member_gender}.'
            )
            result['reason_ar'] = (
                f'كود الإجراء {cpt_code} ({cpt["short_description"]}) مخصص لـ'
                f'{_gender_ar(gender_restriction)} فقط. '
                f'العضو {_gender_ar(member_gender)}.'
            )
            return result

    # ── CHECK 3: Age restriction ──────────────────────────────────────────────
    member_age = member.get('age')
    if member_age is not None:
        min_age = cpt['min_age'] if cpt['min_age'] is not None else 0
        max_age = cpt['max_age'] if cpt['max_age'] is not None else 999

        if not (min_age <= member_age <= max_age):
            result['pass'] = False
            result['reason_en'] = (
                f'CPT {cpt_code} is only valid for ages {min_age}–{max_age}. '
                f'Member age is {member_age}.'
            )
            result['reason_ar'] = (
                f'كود الإجراء {cpt_code} صالح فقط للأعمار من {min_age} إلى {max_age}. '
                f'عمر العضو {member_age} سنة.'
            )
            return result

    # ── All checks passed ─────────────────────────────────────────────────────
    result['pass'] = True
    result['reason_en'] = f'CPT {cpt_code} passed all checks'
    result['reason_ar'] = f'اجتاز كود الإجراء {cpt_code} جميع الفحوصات'
    return result


def _gender_ar(gender: str) -> str:
    return 'ذكر' if gender == 'Male' else 'أنثى'