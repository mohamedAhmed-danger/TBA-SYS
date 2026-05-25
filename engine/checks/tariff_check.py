"""
engine/checks/tariff_check.py — Step 6
هل السعر مناسب للتعريفة؟
ملاحظة: tariff fail = partial approval بالسعر المتفق عليه، مش رفض كامل
"""
from database.db import get_conn


def check_tariff(row: dict) -> dict:
    result = {
        'pass': True,
        'agreed_price': None,
        'billed_amount': None,
        'reason_ar': None,
        'reason_en': None,
    }

    item_name     = str(row.get('Item Name') or '').strip()
    provider_name = str(row.get('Provider Name') or '').strip()
    billed        = row.get('Claimed Gross Amount') or 0
    try:
        billed = float(billed)
    except (ValueError, TypeError):
        billed = 0

    result['billed_amount'] = billed

    if not item_name:
        result['reason_en'] = 'No item name — tariff check skipped'
        result['reason_ar'] = 'لا يوجد اسم خدمة — تم تخطي فحص التعريفة'
        return result

    conn = get_conn()
    try:
        # 1. Exact provider + service match
        tariff = conn.execute(
            "SELECT agreed_price FROM tariff_rule "
            "WHERE provider_name = ? AND service_name = ? "
            "ORDER BY valid_year DESC LIMIT 1",
            (provider_name, item_name)
        ).fetchone()

        # 2. Fuzzy service match for same provider
        if not tariff and provider_name:
            tariff = conn.execute(
                "SELECT agreed_price FROM tariff_rule "
                "WHERE provider_name LIKE ? AND service_name LIKE ? "
                "ORDER BY valid_year DESC LIMIT 1",
                (f'%{provider_name[:6]}%', f'%{item_name[:8]}%')
            ).fetchone()

        # 3. Fallback: نقابة الأطباء as standard reference
        if not tariff:
            tariff = conn.execute(
                "SELECT agreed_price FROM tariff_rule "
                "WHERE provider_name = 'نقابة الأطباء' AND service_name LIKE ? "
                "ORDER BY valid_year DESC LIMIT 1",
                (f'%{item_name[:8]}%',)
            ).fetchone()
    finally:
        conn.close()

    if not tariff:
        result['reason_en'] = 'No tariff found — billed amount accepted'
        result['reason_ar'] = 'لا توجد تعريفة — تم قبول المبلغ المطالب به'
        return result

    agreed = float(tariff['agreed_price'])
    result['agreed_price'] = agreed

    if billed > agreed:
        result['pass'] = False
        result['reason_en'] = (
            f'Billed {billed:.2f} EGP exceeds agreed tariff {agreed:.2f} EGP. '
            f'Approved at tariff price.'
        )
        result['reason_ar'] = (
            f'المبلغ المطالب {billed:.2f} جنيه يتجاوز التعريفة المتفق عليها {agreed:.2f} جنيه. '
            f'تمت الموافقة بسعر التعريفة.'
        )
    else:
        result['reason_en'] = f'Billed amount {billed:.2f} EGP within tariff'
        result['reason_ar'] = f'المبلغ المطالب {billed:.2f} جنيه ضمن حدود التعريفة'

    return result