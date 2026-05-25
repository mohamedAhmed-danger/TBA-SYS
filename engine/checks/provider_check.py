"""
engine/checks/provider_check.py — Step 2
هل المزود في الشبكة؟
"""

from database.db import get_conn


def check_provider(row: dict) -> dict:

    result = {
        'pass': True,
        'provider': None,
        'reason_ar': None,
        'reason_en': None
    }

    provider_name = str(
        row.get('Provider Name') or
        row.get('provider_name') or ''
    ).strip()

    # No provider name
    if not provider_name:
        result['reason_en'] = 'No provider name — passed'
        result['reason_ar'] = 'لا يوجد اسم مزود — تم التمرير'
        return result

    # Suspicious provider naming
    suspicious_provider = any(
        k in provider_name.lower()
        for k in [
            'approval',
            'internal',
            'team'
        ]
    )

    conn = get_conn()

    try:

        # Exact match
        provider = conn.execute(
            """
            SELECT *
            FROM provider
            WHERE
                (name_ar = ? OR name_en = ?)
                AND status = 'ACTIVE'
            """,
            (provider_name, provider_name)
        ).fetchone()

        # Fuzzy match
        if not provider:

            provider = conn.execute(
                """
                SELECT *
                FROM provider
                WHERE
                    (name_ar LIKE ? OR name_en LIKE ?)
                    AND status = 'ACTIVE'
                """,
                (
                    f'%{provider_name[:8]}%',
                    f'%{provider_name[:8]}%'
                )
            ).fetchone()

    finally:
        conn.close()

    # Provider not found
    if not provider:

        result['pass'] = False

        # Smarter message for suspicious names
        if suspicious_provider:

            result['reason_en'] = (
                f'"{provider_name}" appears to be an internal team '
                f'or invalid provider name'
            )

            result['reason_ar'] = (
                f'"{provider_name}" يبدو كفريق داخلي '
                f'أو اسم مزود غير صالح'
            )

        else:

            result['reason_en'] = (
                f'Provider "{provider_name}" not found in SehaOne network'
            )

            result['reason_ar'] = (
                f'المزود "{provider_name}" غير موجود في شبكة صحة ون'
            )

        return result

    # Out of network
    if provider['network_status'] != 'IN_NETWORK':

        result['pass'] = False

        result['reason_en'] = (
            f'Provider "{provider_name}" is out of network'
        )

        result['reason_ar'] = (
            f'المزود "{provider_name}" خارج الشبكة'
        )

        return result

    # Success
    result['provider'] = dict(provider)

    result['reason_en'] = (
        f'Provider "{provider_name}" is in-network'
    )

    result['reason_ar'] = (
        f'المزود "{provider_name}" ضمن الشبكة'
    )

    return result