"""
engine/processor.py
━━━━━━━━━━━━━━━━━━━
Main processing engine — chains all 6 checks for each claim line.
BATCH MODE for Step 5: collects all lines that pass Steps 1-4,
sends them to Gemini in batches of 20, then applies results.
"""
import pandas as pd

from engine.checks.member_check   import check_member
from engine.checks.provider_check import check_provider
from engine.checks.icd10_check    import check_icd10
from engine.checks.cpt_check      import check_cpt
from engine.checks.sop_check      import check_sop_batch
from engine.checks.tariff_check   import check_tariff


def process_claim_file(excel_path: str) -> list[dict]:
    print("FILE:", excel_path)

    df = pd.read_excel(excel_path, dtype=str)

    print(df[['Form ID', 'Provider Name']].head(10))
    df = pd.read_excel(excel_path, dtype=str)
    df = df.where(pd.notna(df), None)
    physio_count: dict[str, int] = {}
    for _, row in df.iterrows():
      cls = str(row.get('Classification of Service') or '').lower()
      if 'physio' in cls or 'علاج طبيعي' in cls:
        name = str(row.get('Member Full Name') or '')
        physio_count[name] = physio_count.get(name, 0) + 1

    # ── PASS 1: Steps 1-4 (software checks) ──────────────────────────────────
    # Build partial results and collect lines that need AI (Step 5)
    all_claims      = []   # final claim-level dicts
    ai_queue        = []   # (claim_idx, line_idx, row, member, icd_res, cpt_res)

    for form_id, group in df.groupby('Form ID'):
        claim_result = {
            'form_id':         str(form_id),
            'member_name':     group.iloc[0].get('Member Full Name') or '',
            'provider_name':   group.iloc[0].get('Provider Name') or '',
            'date_of_service': group.iloc[0].get('Date of Service') or '',
            'total_billed':    0.0,
            'total_approved':  0.0,
            'total_rejected':  0.0,
            'status':          'APPROVED',
            'lines':           [],
        }

        claim_idx = len(all_claims)
        all_claims.append(claim_result)

        for _, row in group.iterrows():
            row_dict  = row.to_dict()
            billed    = _to_float(row_dict.get('Claimed Gross Amount'))
            claim_result['total_billed'] += billed

            line = {
                'item_name':       row_dict.get('Item Name') or '',
                'icd_code':        None,
                'cpt_code':        None,
                'billed_amount':   billed,
                'approved_amount': billed,
                'decision':        'APPROVED',
                'rejection_code':  None,
                'reason_ar':       None,
                'reason_en':       None,
                'failed_step':     None,
                'checks':          {},
                '_row':            row_dict,   # temp, removed later
                '_needs_ai':       False,
            }

            line_idx = len(claim_result['lines'])
            claim_result['lines'].append(line)

            # Step 1: Member
            member_res = check_member(row_dict)
            line['checks']['member'] = member_res
            if not member_res['pass']:
                _reject(line, 'ELIG-001', member_res, 'Member Eligibility')
                continue

            member = member_res['member']
            plan   = member_res['plan']

            member['physio_sessions_used'] = physio_count.get(
            row_dict.get('Member Full Name', ''), 0
)

            # Step 2: Provider
            provider_res = check_provider(row_dict)
            line['checks']['provider'] = provider_res
            if not provider_res['pass']:
                _reject(line, 'NET-001', provider_res, 'Provider Network')
                continue

            # Step 3: ICD-10
            icd_res = check_icd10(row_dict, member, plan)
            line['checks']['icd10'] = icd_res
            line['icd_code'] = icd_res.get('icd_code')
            if not icd_res['pass']:
                _reject(line, 'MED-ICD-001', icd_res, 'ICD-10 Diagnosis')
                continue

            # Step 4: CPT
            cpt_res = check_cpt(row_dict, member)
            line['checks']['cpt'] = cpt_res
            line['cpt_code'] = cpt_res.get('cpt_code')
            if not cpt_res['pass']:
                _reject(line, 'MED-ICD-001', cpt_res, 'CPT Code')
                continue

            # Mark for AI batch
            line['_needs_ai']  = True
            line['_member']    = member
            line['_icd_res']   = icd_res
            line['_cpt_res']   = cpt_res
            ai_queue.append((claim_idx, line_idx))

    # ── PASS 2: Step 5 — Gemini batch ────────────────────────────────────────
    if ai_queue:
        batch_items = []
        for claim_idx, line_idx in ai_queue:
            line = all_claims[claim_idx]['lines'][line_idx]
            batch_items.append((
                line['_row'],
                line['_member'],
                line['_icd_res'],
                line['_cpt_res'],
            ))

        print(f"🤖 Sending {len(batch_items)} lines to Gemini in batches of 20...")
        sop_results = check_sop_batch(batch_items)

        for i, (claim_idx, line_idx) in enumerate(ai_queue):
            line    = all_claims[claim_idx]['lines'][line_idx]
            sop_res = sop_results[i]
            line['checks']['sop_ai'] = sop_res

            if not sop_res['pass']:
                _reject(line, 'MED-SOC-001', sop_res, 'AI Medical Review')
                continue

            # Step 6: Tariff
            tariff_res = check_tariff(line['_row'])
            line['checks']['tariff'] = tariff_res

            if not tariff_res['pass']:
                agreed = tariff_res.get('agreed_price') or line['billed_amount']
                line['approved_amount'] = agreed
                line['decision']        = 'PARTIAL'
                line['rejection_code']  = 'FIN-PR-001'
                line['reason_ar']       = tariff_res['reason_ar']
                line['reason_en']       = tariff_res['reason_en']
                line['failed_step']     = 'Tariff Price'
            else:
                line['reason_en'] = 'All checks passed'
                line['reason_ar'] = 'اجتازت المطالبة جميع الفحوصات'

    # ── PASS 3: Aggregate totals ──────────────────────────────────────────────
    for claim in all_claims:
        for line in claim['lines']:
            # Clean temp keys
            for k in ('_row', '_needs_ai', '_member', '_icd_res', '_cpt_res'):
                line.pop(k, None)

            billed = line['billed_amount']
            if line['decision'] == 'APPROVED':
                claim['total_approved'] += _to_float(line.get('approved_amount', billed))
            elif line['decision'] == 'PARTIAL':
                approved = _to_float(line.get('approved_amount', 0))
                claim['total_approved'] += approved
                claim['total_rejected'] += billed - approved
                claim['status'] = 'PARTIAL'
            else:  # REJECTED
                claim['total_rejected'] += billed
                if claim['status'] == 'APPROVED':
                    claim['status'] = 'PARTIAL'

        if claim['total_approved'] == 0 and claim['total_billed'] > 0:
            claim['status'] = 'REJECTED'

    return all_claims


def _reject(line: dict, code: str, check_res: dict, step: str):
    line['decision']        = 'REJECTED'
    line['approved_amount'] = 0.0
    line['rejection_code']  = code
    line['reason_ar']       = check_res.get('reason_ar', '')
    line['reason_en']       = check_res.get('reason_en', '')
    line['failed_step']     = step


def _to_float(val) -> float:
    try:
        return float(str(val).replace(',', '').strip())
    except (TypeError, ValueError):
        return 0.0