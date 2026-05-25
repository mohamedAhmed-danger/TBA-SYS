"""
engine/checks/member_check.py — Step 1
هل العضو موجود وسارى؟
"""
from datetime import date
from database.db import get_conn


def _calc_age(dob_str: str) -> int:
    try:
        if isinstance(dob_str, date):
            dob = dob_str
        else:
            from datetime import datetime
            for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%m/%d/%Y', '%Y/%m/%d'):
                try:
                    dob = datetime.strptime(str(dob_str)[:10], fmt).date()
                    break
                except ValueError:
                    continue
            else:
                return 0
        today = date.today()
        return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    except Exception:
        return 0


def check_member(row: dict) -> dict:
    result = {'pass': True, 'member': None, 'plan': None,
              'reason_ar': None, 'reason_en': None}

    card_number = str(row.get('SehaOne Card Number') or '').strip()
    member_name = str(row.get('Member Full Name') or '').strip()

    conn = get_conn()
    try:
        member = None
        if card_number and card_number.lower() not in ('nan', 'none', ''):
            member = conn.execute(
                "SELECT m.*, pl.* FROM member m "
                "LEFT JOIN plan pl ON m.plan_id = pl.id "
                "WHERE m.sehaone_card_number = ? AND m.status = 'ACTIVE'",
                (card_number,)
            ).fetchone()

        if not member and member_name:
            member = conn.execute(
                "SELECT m.*, pl.* FROM member m "
                "LEFT JOIN plan pl ON m.plan_id = pl.id "
                "WHERE m.full_name = ? AND m.status = 'ACTIVE'",
                (member_name,)
            ).fetchone()

        if not member and member_name:
            member = conn.execute(
                "SELECT m.*, pl.* FROM member m "
                "LEFT JOIN plan pl ON m.plan_id = pl.id "
                "WHERE m.full_name LIKE ? AND m.status = 'ACTIVE'",
                (f'%{member_name[:6]}%',)
            ).fetchone()
    finally:
        conn.close()

    if not member:
        result['pass'] = False
        result['reason_en'] = f'Member not found: card={card_number}, name={member_name}'
        result['reason_ar'] = f'العضو غير موجود: بطاقة={card_number}, اسم={member_name}'
        return result

    member_dict = dict(member)
    member_dict['age'] = _calc_age(member_dict.get('date_of_birth', ''))

    result['member'] = member_dict
    result['plan']   = member_dict
    result['reason_en'] = f'Member found: {member_dict.get("full_name")}'
    result['reason_ar'] = f'تم العثور على العضو: {member_dict.get("full_name")}'
    return result