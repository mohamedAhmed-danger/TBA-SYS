"""
engine/checks/sop_check.py
━━━━━━━━━━━━━━━━━━━━━━━━━━
Step 5 — AI Medical Necessity Check
BATCH MODE: sends up to 10 lines per Gemini call.
"""

from engine.gemini_client import ask_gemini_array, get_sop_context


POLICY_OVERRIDE = """
## تعليمات خاصة بهذه الوثيقة (تأخذ الأولوية على أي قاعدة أخرى):
- الوثيقة تغطي خطة A وخطة B — كلاهما يشمل العيادات الخارجية (Outpatient) بالكامل بدون شرط كارنيه جولد أو موافقة مسبقة
- العلاج الطبيعي مغطى بحد أقصى 21 جلسة سنوياً لكلا الخطتين — لا ترفض إلا لو الجلسات تجاوزت 21 فعلاً
- التحاليل والأشعة مغطاة مع تحمل 20% على المريض
- الصيدلية مغطاة مع تحمل 20% على المريض
- الأمراض المزمنة المستثناة هي فقط: السكر، ضغط الدم، القلب، الكلى، الكبد، السرطان، الروماتويد
- أمراض العمود الفقري والمفاصل (M50، M51، M54 وما شابه) ليست مزمنة مستثناة — تُعتمد
- BETOLVEX وفيتامين B12 مناسبان لأمراض الأعصاب والعمود الفقري — تُعتمد
- في حالة الشك في كون المرض مزمناً أم لا → approved=true دائماً
- في حالة الشك في أي شيء → approved=true دائماً
"""


def _classify_provider_type(row: dict) -> str:
    classification = str(
        row.get('Classification of Service') or
        row.get('classification') or ''
    ).strip().lower()

    mapping = {
        'lab': 'Laboratory', 'laboratory': 'Laboratory',
        'معمل': 'Laboratory', 'تحليل': 'Laboratory',
        'radiology': 'Radiology', 'اشعة': 'Radiology', 'أشعة': 'Radiology',
        'pharmacy': 'Pharmacy', 'صيدلية': 'Pharmacy', 'دواء': 'Pharmacy',
        'physiotherapy': 'Physiotherapy', 'علاج طبيعي': 'Physiotherapy',
        'doctor': 'Doctor', 'طبيب': 'Doctor', 'عيادة': 'Doctor',
        'clinic': 'Doctor', 'outpatient': 'Doctor',
        'hospital': 'Hospital', 'مستشفى': 'Hospital', 'inpatient': 'Hospital',
    }
    for key, ptype in mapping.items():
        if key in classification:
            return ptype
    return 'Hospital'


def check_sop_with_gemini(row, member, icd_result, cpt_result) -> dict:
    results = check_sop_batch([(row, member, icd_result, cpt_result)])
    return results[0]


def check_sop_batch(items: list) -> list:
    if not items:
        return []

    BATCH_SIZE = 10
    all_results = []

    for i in range(0, len(items), BATCH_SIZE):
        batch = items[i: i + BATCH_SIZE]
        all_results.extend(_process_batch(batch))

    return all_results


def _process_batch(batch: list) -> list:
    provider_type = _classify_provider_type(batch[0][0])
    sop_context   = get_sop_context(provider_type)

    lines_text = ""
    for idx, (row, member, icd_result, cpt_result) in enumerate(batch, 1):
        item_name = row.get('Item Name') or row.get('item_name') or 'غير محدد'
        billed    = row.get('Claimed Gross Amount') or 0
        svc_class = row.get('Classification of Service') or provider_type
        icd_code  = icd_result.get('icd_code', 'غير محدد')
        icd_name  = icd_result.get('icd_name', 'غير محدد')
        icd_instr = icd_result.get('instructions') or ''
        cpt_code  = cpt_result.get('cpt_code', 'غير محدد')
        cpt_name  = cpt_result.get('cpt_name', 'غير محدد')
        gender    = member.get('gender', 'Unknown')
        age       = member.get('age', 'Unknown')
        plan      = member.get('plan_name', '')
        physio_used = member.get('physio_sessions_used', 0)


        lines_text += f"""
--- سطر {idx} ---
المريض: {gender}، عمر {age}، خطة: {plan}
التشخيص: {icd_code} — {icd_name}
تعليمات: {icd_instr if icd_instr else 'لا توجد'}
الخدمة: {item_name} | CPT: {cpt_code} ({cpt_name})
تصنيف: {svc_class} | المبلغ: {billed} جنيه
جلسات العلاج الطبيعي المستخدمة: {physio_used}
"""

    prompt = f"""أنت مدقق طبي متخصص في مراجعة مطالبات التأمين الصحي في مصر.

{POLICY_OVERRIDE}

قواعد التشغيل العامة ({provider_type}):
{sop_context if sop_context else 'لا توجد قواعد محددة'}

═══════════════════════════
السطور:
{lines_text}
═══════════════════════════

أجب بـ JSON array فقط، بنفس ترتيب السطور، بدون أي نص أو markdown:
[
  {{"line": 1, "approved": true, "reason_en": "max 5 words", "reason_ar": "٥ كلمات بحد أقصى"}},
  {{"line": 2, "approved": false, "reason_en": "max 5 words", "reason_ar": "٥ كلمات بحد أقصى"}}
]

قواعد القرار:
- approved=true إذا الخدمة منطقية للتشخيص
- approved=false إذا في تعارض واضح جداً
- في حالة الشك → approved=true دائماً
- reason: 5 كلمات بحد أقصى
"""

    raw = ask_gemini_array(prompt, expected_count=len(batch))

    results = []
    for i in range(len(batch)):
        if raw and i < len(raw):
            entry = raw[i]
            results.append({
                'pass':      bool(entry.get('approved', True)),
                'reason_en': entry.get('reason_en', 'AI review completed'),
                'reason_ar': entry.get('reason_ar', 'تمت المراجعة'),
                'ai_used':   True,
            })
        else:
            results.append({
                'pass':      True,
                'reason_en': 'Defaulting to approve',
                'reason_ar': 'تمت الموافقة تلقائياً',
                'ai_used':   True,
            })

    return results