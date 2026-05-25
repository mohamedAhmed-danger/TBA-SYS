"""
engine/checks/icd10_check.py
━━━━━━━━━━━━━━━━━━━━━━━━━━━
Step 3 — ICD-10 Software Check

Checks (in order, stop on first fail):
  1. هل الكود موجود في الـ DB؟         → لو مش موجود: APPROVE (هيتشيك بـ Gemini)
  2. هل الكود مرفوض في قائمة إسكان؟    → rule_iskan = 'غير مغطى' → REJECT
  3. هل في تعارض مع الـ gender؟        → gender_eligibility check
  4. هل في تعارض مع الـ age؟           → age_eligibility check
  5. هل الخدمة تحتاج تغطية خاصة؟      → dental/optical/maternity vs plan
"""

import re
from database.db import get_conn


def parse_icd_code(diagnoses_str: str) -> str:
    """
    Extract ICD code from string like 'N23 - Unspecified renal colic'
    or 'J06.9' or 'A01.00 - Typhoid fever'
    Returns the code only (e.g. 'N23', 'J06.9')
    """
    if not diagnoses_str:
        return None
    # Take everything before ' - ' or space
    raw = str(diagnoses_str).strip()
    # Split on ' - ' first
    parts = raw.split(' - ')
    code = parts[0].strip()
    # Remove any trailing spaces or dots
    code = code.rstrip('.')
    return code if code else None


def parse_age_range(age_str: str):
    """
    Parse age eligibility string like '0-100', '18-55', '0-17'
    Returns (min_age, max_age) tuple or (0, 999) if unparseable
    """
    if not age_str:
        return (0, 999)
    try:
        m = re.match(r'(\d+)\s*[-–]\s*(\d+)', str(age_str))
        if m:
            return (int(m.group(1)), int(m.group(2)))
    except Exception:
        pass
    return (0, 999)


def check_icd10(row: dict, member: dict, plan: dict) -> dict:
    """
    Main ICD-10 check function.

    Args:
        row:    dict of one claim line (from Excel)
        member: dict from member table (gender, date_of_birth, etc.)
        plan:   dict from plan table (maternity_covered, dental_limit, etc.)

    Returns:
        {
            'pass': bool,
            'icd_code': str,
            'icd_name': str,
            'reason_ar': str,
            'reason_en': str,
            'rule': str,          # APPROVE / REJECT / MANUAL APPROVAL
            'is_chronic': bool,
            'is_maternity': bool,
            'is_dental': bool,
            'is_optics': bool,
            'instructions': str,  # تعليمات إسكان (for Gemini context)
            'required_docs': str, # المستندات/الضوابط
        }
    """

    result = {
        'pass': True,
        'icd_code': None,
        'icd_name': None,
        'reason_ar': None,
        'reason_en': None,
        'rule': None,
        'is_chronic': False,
        'is_maternity': False,
        'is_dental': False,
        'is_optics': False,
        'instructions': None,
        'required_docs': None,
    }

    # ── Parse ICD code from claim row ────────────────────────────────────────
    diagnoses_raw = row.get('Diagnoses') or row.get('diagnoses') or ''
    icd_code = parse_icd_code(str(diagnoses_raw))
    result['icd_code'] = icd_code

    if not icd_code:
        # No diagnosis code — pass through to Gemini
        result['reason_en'] = 'No ICD code found — passed to AI review'
        result['reason_ar'] = 'لا يوجد كود تشخيص — تم تمرير المطالبة للمراجعة الذكية'
        return result

    # ── Query DB ──────────────────────────────────────────────────────────────
    conn = get_conn()
    try:
        icd = conn.execute(
            "SELECT * FROM icd10_code WHERE code = ?", (icd_code,)
        ).fetchone()
    finally:
        conn.close()

    # ── CHECK 1: Code not found ───────────────────────────────────────────────
    if not icd:
        # Unknown code → APPROVE, let Gemini decide
        result['icd_name'] = icd_code
        result['reason_en'] = f'ICD code {icd_code} not in reference list — passed to AI review'
        result['reason_ar'] = f'كود التشخيص {icd_code} غير موجود في القائمة المرجعية — تم التمرير للمراجعة الذكية'
        return result

    # Populate result fields from DB
    result['icd_name']     = icd['name'] or icd_code
    result['rule']         = icd['rule']
    result['is_chronic']   = bool(icd['is_chronic'])
    result['is_maternity'] = bool(icd['is_maternity'])
    result['is_dental']    = bool(icd['is_dental'])
    result['is_optics']    = bool(icd['is_optics'])
    result['instructions'] = icd['instructions']
    result['required_docs']= icd['required_docs']

    # ── CHECK 2: إسكان rejection decision ────────────────────────────────────
    rule_iskan = (icd['rule_iskan'] or '').strip()
    if rule_iskan == 'غير مغطى':
        result['pass'] = False
        result['reason_en'] = f'Diagnosis {icd_code} ({icd["name"]}) is not covered per Iskan policy'
        result['reason_ar'] = f'التشخيص {icd_code} ({icd["name"]}) غير مغطى حسب قائمة إسكان'
        return result

    # Also check the rule column
    rule = (icd['rule'] or '').strip().upper()
    if rule == 'REJECT':
        result['pass'] = False
        result['reason_en'] = f'Diagnosis {icd_code} ({icd["name"]}) is rejected by rule catalogue'
        result['reason_ar'] = f'التشخيص {icd_code} ({icd["name"]}) مرفوض حسب كتالوج القواعد'
        return result

    # ── CHECK 3: Gender eligibility ───────────────────────────────────────────
    gender_required = icd['gender_eligibility']  # 'Male', 'Female', or None
    member_gender   = member.get('gender', '')   # 'Male' or 'Female'

    if gender_required and member_gender:
        if gender_required.strip() != member_gender.strip():
            result['pass'] = False
            result['reason_en'] = (
                f'Diagnosis {icd_code} is restricted to {gender_required} patients. '
                f'Member is {member_gender}.'
            )
            result['reason_ar'] = (
                f'التشخيص {icd_code} مخصص للمرضى من {_gender_ar(gender_required)} فقط. '
                f'العضو {_gender_ar(member_gender)}.'
            )
            return result

    # ── CHECK 4: Age eligibility ──────────────────────────────────────────────
    age_str = icd['age_eligibility']
    member_age = member.get('age')  # computed int age

    if age_str and member_age is not None:
        min_age, max_age = parse_age_range(age_str)
        if not (min_age <= member_age <= max_age):
            result['pass'] = False
            result['reason_en'] = (
                f'Diagnosis {icd_code} is only covered for ages {min_age}–{max_age}. '
                f'Member age is {member_age}.'
            )
            result['reason_ar'] = (
                f'التشخيص {icd_code} يُغطى فقط للأعمار من {min_age} إلى {max_age}. '
                f'عمر العضو {member_age} سنة.'
            )
            return result

    # ── CHECK 5: Special benefit coverage ────────────────────────────────────
    if icd['is_dental'] and not plan.get('dental_limit'):
        result['pass'] = False
        result['reason_en'] = f'Diagnosis {icd_code} is dental — dental coverage not included in plan'
        result['reason_ar'] = f'التشخيص {icd_code} علاج أسنان — الخطة لا تشمل تغطية الأسنان'
        return result

    if icd['is_optics'] and not plan.get('optical_limit'):
        result['pass'] = False
        result['reason_en'] = f'Diagnosis {icd_code} is optical — optical coverage not included in plan'
        result['reason_ar'] = f'التشخيص {icd_code} علاج نظر — الخطة لا تشمل تغطية النظر'
        return result

    if icd['is_maternity'] and not plan.get('maternity_covered'):
        result['pass'] = False
        result['reason_en'] = f'Diagnosis {icd_code} is maternity — maternity not covered in plan'
        result['reason_ar'] = f'التشخيص {icd_code} حمل وولادة — الخطة لا تشمل تغطية الأمومة'
        return result

    # ── All checks passed ─────────────────────────────────────────────────────
    result['pass'] = True
    result['reason_en'] = f'ICD-10 {icd_code} passed all checks'
    result['reason_ar'] = f'اجتاز كود التشخيص {icd_code} جميع الفحوصات'
    return result


def _gender_ar(gender: str) -> str:
    return 'ذكر' if gender == 'Male' else 'أنثى'