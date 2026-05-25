"""
extract_policies.py — Single mode with delay & resume
"""

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from llama_cloud import ExtractConfig
from llama_cloud_services import LlamaExtract

_ = load_dotenv()

POLICY_SCHEMA = {
    "type": "object",
    "properties": {
        "policy_number": {"type": "string"},
        "client_name": {"type": "string"},
        "insurance_company": {"type": "string"},
        "broker_name": {"type": ["string", "null"]},
        "broker_code": {"type": ["string", "null"]},
        "geographic_scope": {"type": "string", "default": "Egypt"},
        "start_date": {"type": "string", "description": "YYYY-MM-DD"},
        "end_date": {"type": "string", "description": "YYYY-MM-DD"},
        "annual_premium": {"type": ["number", "null"]},
        "total_amount_due": {"type": ["number", "null"]},
        "payment_installments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "installment_number": {"type": "integer"},
                    "amount": {"type": "number"},
                    "due_date": {"type": "string"}
                }
            }
        },
        "plans": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "plan_name": {"type": "string"},
                    "annual_limit": {"type": ["number", "null"]},
                    "inpatient_covered": {"type": "boolean"},
                    "outpatient_covered": {"type": "boolean"},
                    "dental_limit": {"type": ["number", "null"]},
                    "optical_limit": {"type": ["number", "null"]},
                    "pharmacy_copayment_pct": {"type": ["number", "null"]},
                    "lab_copayment_pct": {"type": ["number", "null"]},
                    "physiotherapy_sessions_limit": {"type": ["integer", "null"]},
                    "maternity_covered": {"type": "boolean"},
                    "chronic_diseases_covered": {"type": "boolean"},
                    "room_type": {"type": ["string", "null"]}
                }
            }
        },
        "exclusions_specific": {"type": "array", "items": {"type": "string"}},
        "exclusions_general":  {"type": "array", "items": {"type": "string"}},
        "members": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "serial":        {"type": ["integer", "null"]},
                    "full_name":     {"type": "string"},
                    "date_of_birth": {"type": ["string", "null"]},
                    "gender":        {"type": "string", "enum": ["Male", "Female"]},
                    "relation":      {"type": "string", "default": "Self"},
                    "plan_name":     {"type": "string"}
                },
                "required": ["full_name", "gender"]
            }
        },
        "tpa_notes": {"type": "array", "items": {"type": "string"}}
    },
    "required": ["policy_number", "client_name", "start_date", "end_date"]
}

SYSTEM_PROMPT = """
أنت خبير في استخراج بيانات وثائق التأمين الطبي الجماعي المصرية.
استخرج جميع البيانات بدقة. قواعد:
- التواريخ بصيغة YYYY-MM-DD
- الأرقام المالية بدون فواصل أو عملة
- نسب المشاركة كأرقام (10% = 10)
- الحقل الغير موجود = null
- استخرج كل المؤمن عليهم من جدول الأعضاء
- افصل الاستثناءات الخاصة عن العامة
- لو في Plan A و B استخرجهم الاتنين
"""


def list_pdf_files(path: str, recursive: bool = True) -> list[str]:
    p = Path(path)
    if p.is_file() and p.suffix.lower() == ".pdf":
        return [str(p)]
    elif p.is_dir():
        return sorted([str(f) for f in p.glob("**/*.pdf")])
    raise ValueError(f"'{path}' مش PDF ولا folder")


def load_existing(output_path: str) -> list[dict]:
    out = Path(output_path)
    if out.exists():
        with open(out, "r", encoding="utf-8") as f:
            data = json.load(f)
        print(f"[↺] Resume — {len(data)} وثيقة موجودة")
        return data
    return []


def save(results: list[dict], output_path: str):
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)


def get_agent(extractor: LlamaExtract):
    existing = [a.name for a in extractor.list_agents()]
    name = "tpa-policy-extractor-v1"
    if name in existing:
        print(f"[✓] Agent موجود")
        return extractor.get_agent(name=name)
    print(f"[+] إنشاء agent جديد")
    return extractor.create_agent(
        name=name,
        data_schema=POLICY_SCHEMA,
        config=ExtractConfig(system_prompt=SYSTEM_PROMPT),
    )


def extract_one(agent, pdf_path: str, retries: int = 5, delay: int = 15) -> Optional[dict]:
    name = Path(pdf_path).name
    for attempt in range(1, retries + 1):
        try:
            result = agent.extract(pdf_path)
            data = result.data if hasattr(result, "data") else result
            return {"source_file": name, "extracted": data}
        except Exception as e:
            err = type(e).__name__
            print(f"  [!] محاولة {attempt}/{retries} — {err}")
            if attempt < retries:
                wait = delay * attempt
                print(f"  [~] استنى {wait} ثانية...")
                time.sleep(wait)
    print(f"  [✗] فشل نهائي: {name}")
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input",  "-i", required=True)
    parser.add_argument("--output", "-o", default="./output/policies.json")
    parser.add_argument("--delay",  type=int, default=3,
                        help="ثواني بين كل ملف (default: 3)")
    parser.add_argument("--retries", type=int, default=5,
                        help="عدد المحاولات لكل ملف (default: 5)")
    parser.add_argument("--no-recursive", action="store_true",
                        help="لا تدخل في الـ subfolders")
    parser.add_argument("--update-agent", action="store_true")
    args = parser.parse_args()

    extractor = LlamaExtract()

    if args.update_agent:
        for a in extractor.list_agents():
            if a.name == "tpa-policy-extractor-v1":
                extractor.delete_agent(a.id)
                print("[✓] Agent القديم اتحذف")
                break

    agent = get_agent(extractor)

    all_pdfs  = list_pdf_files(args.input, recursive=not args.no_recursive)
    existing  = load_existing(args.output)
    done      = {r["source_file"] for r in existing}
    remaining = [f for f in all_pdfs if Path(f).name not in done]

    print(f"[→] الكل: {len(all_pdfs)} | تم: {len(done)} | متبقي: {len(remaining)}")

    if not remaining:
        print("[✓] كل الملفات اتعملت!")
        return

    results = list(existing)
    failed  = []

    for i, pdf in enumerate(remaining, 1):
        name = Path(pdf).name
        print(f"\n[{i}/{len(remaining)}] {name}")

        r = extract_one(agent, pdf, retries=args.retries, delay=15)
        if r:
            results.append(r)
            save(results, args.output)
            print(f"  [✓] محفوظ — إجمالي: {len(results)}")
        else:
            failed.append(name)

        # delay بين الملفات
        if i < len(remaining):
            time.sleep(args.delay)

    print(f"\n{'─'*40}")
    print(f"[✓] خلص! نجح: {len(results)} | فشل: {len(failed)}")
    if failed:
        print("الملفات اللي فشلت:")
        for f in failed:
            print(f"  • {f}")
        # حفظ الفاشلين في ملف منفصل
        fail_path = Path(args.output).parent / "failed.txt"
        fail_path.write_text("\n".join(failed), encoding="utf-8")
        print(f"  → محفوظين في: {fail_path}")


if __name__ == "__main__":
    main()