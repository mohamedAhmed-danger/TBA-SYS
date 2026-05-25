"""
engine/gemini_client.py
━━━━━━━━━━━━━━━━━━━━━━━
Gemini API wrapper — uses NEW google.genai package
Rate limiting: Free Tier = 5 RPM → we stay at 4 with buffer
"""

import os
import re
import json
import time
import threading
from collections import deque

from google import genai
from google.genai import types
from database.db import get_conn

# ── Configure Gemini (new SDK) ────────────────────────────────────────────────
_client = genai.Client(api_key=os.getenv('GEMINI_API_KEY', ''))
_MODEL  = 'gemini-2.5-flash'

# ── Rate limiter: Free Tier = 5 RPM ──────────────────────────────────────────
_RATE_LIMIT     = 4
_WINDOW_SECONDS = 62
_MAX_RETRIES    = 3
_lock           = threading.Lock()
_request_times: deque = deque()

# ── SOP Rules cache ───────────────────────────────────────────────────────────
SOP_RULES: dict[str, list[str]] = {}


def load_sop_rules():
    global SOP_RULES
    try:
        conn = get_conn()
        rows = conn.execute("SELECT provider_type, rule_text FROM sop_rule").fetchall()
        conn.close()
        for row in rows:
            pt = row['provider_type']
            SOP_RULES.setdefault(pt, []).append(row['rule_text'])
        print(f"✅ Loaded SOP rules for: {list(SOP_RULES.keys())}")
    except Exception as e:
        print(f"⚠️  Could not load SOP rules: {e}")


def get_sop_context(provider_type: str) -> str:
    rules = SOP_RULES.get(provider_type, [])
    if not rules:
        rules = SOP_RULES.get('Hospital', [])
    return '\n'.join(f'- {r}' for r in rules[:20])


def _wait_for_slot():
    while True:
        with _lock:
            now = time.time()
            while _request_times and now - _request_times[0] > _WINDOW_SECONDS:
                _request_times.popleft()
            if len(_request_times) < _RATE_LIMIT:
                _request_times.append(now)
                return
            oldest = _request_times[0]
            wait   = _WINDOW_SECONDS - (now - oldest) + 1
        print(f"⏳ Rate limit: waiting {wait:.1f}s for next Gemini slot...")
        time.sleep(wait)


def _extract_retry_delay(error_str: str) -> float:
    m = re.search(r'retry_delay\s*\{\s*seconds:\s*(\d+)', str(error_str))
    if m:
        return float(m.group(1)) + 2
    return 30.0


def _call_gemini(prompt: str) -> str:
    for attempt in range(1, _MAX_RETRIES + 1):
        try:
            _wait_for_slot()
            response = _client.models.generate_content(
                model=_MODEL,
                contents=prompt,
            )
            return response.text.strip()
        except Exception as e:
            err = str(e)
            if '429' in err:
                delay = _extract_retry_delay(err)
                print(f"⏳ Gemini 429 — waiting {delay:.0f}s (attempt {attempt}/{_MAX_RETRIES})")
                time.sleep(delay)
                with _lock:
                    if _request_times:
                        _request_times.pop()
            elif '503' in err:
                wait = 15 * attempt
                print(f"⏳ Gemini 503 (overloaded) — waiting {wait}s (attempt {attempt}/{_MAX_RETRIES})")
                time.sleep(wait)
                with _lock:
                    if _request_times:
                        _request_times.pop()
            else:
                print(f"⚠️  Gemini error: {err[:120]}")
                break
    return ''


def _clean_json(text: str) -> str:
    if '```' in text:
        m = re.search(r'```(?:json)?\s*([\[\{].*?)\s*```', text, re.DOTALL)
        if m:
            return m.group(1)
    for char, end in [('{', '}'), ('[', ']')]:
        s = text.find(char)
        e = text.rfind(end)
        if s != -1 and e != -1:
            return text[s:e+1]
    return text


def ask_gemini(prompt: str) -> dict:
    raw = _call_gemini(prompt)
    try:
        return json.loads(_clean_json(raw))
    except Exception:
        return {
            "approved": True,
            "reason_en": "AI check skipped — parse error, defaulting to approve",
            "reason_ar": "تم تخطي فحص الذكاء الاصطناعي — خطأ في التحليل"
        }


def ask_gemini_array(prompt: str, expected_count: int) -> list | None:
    raw = _call_gemini(prompt)
    try:
        cleaned = _clean_json(raw)
        arr = json.loads(cleaned)
        if isinstance(arr, list):
            return arr
    except Exception as e:
        print(f"⚠️  Array parse error: {e} — raw: {raw[:200]}")
    return None