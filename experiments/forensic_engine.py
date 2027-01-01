"""Shared engine for all odd_even_forensics experiments.

ForensicEngine wraps the Groq chat completions client for
openai/gpt-oss-120b and openai/gpt-oss-20b (temperature 1,
reasoning_effort "medium"), retrying with exponential backoff up to
MAX_RETRIES. Failed runs return None and are never written as data rows.

Two call paths:
- run_forensic_task(model_key, system_prompt, user_content): single-turn
  experiment call. Captures the `reasoning` field (chain of thought) and
  parses the answer via parse_number_strict. Note: the system turn is
  always sent, even when system_prompt is "" (see CLAUDE.md).
- _chat(model, messages): bare completion on an existing message list,
  same retries, no parsing — used by follow-up probes and Steps 1-3.

parse_number_strict applies confidence tiers (bare > bolded > unique-in-
prose) and returns None rather than guessing when ambiguous.
parse_number is the legacy last-integer parser, kept for provenance.
"""

import os
import re
import time
import logging
from datetime import datetime, timezone
from groq import Groq
from openai import OpenAI
from dotenv import load_dotenv

import re as _re

class RPDExhausted(RuntimeError):
    """Daily request cap hit for a model; resume on the next UTC day."""

def _retry_after(e):
    s = str(e)
    m = _re.search(r"try again in (?:(\d+)m)?([\d.]+)s", s)
    secs = (int(m.group(1) or 0) * 60 + float(m.group(2))) if m else None
    return secs, ("per day (RPD)" in s)
load_dotenv()

MODELS = {  # key: (provider, api_id)
    "GPT120B_OSS": ("groq", "openai/gpt-oss-120b"),
    "GPT20B_OSS":  ("groq", "openai/gpt-oss-20b"),
}

def _make_client(provider):
    if provider == "groq":
        return Groq(api_key=os.getenv("GROQ_API_KEY"))
    if provider == "sambanova":
        return OpenAI(base_url=os.getenv("SAMBANOVA_BASE_URL", "https://api.sambanova.ai/v1"),
                      api_key=os.getenv("SAMBANOVA_API_KEY"))
    raise ValueError(f"unknown provider {provider}")
    
TEMPERATURE = 1
REASONING_EFFORT = "medium"
MAX_RETRIES = 3


def parse_number(answer: str):
    """Extract the last integer in the answer (survives prose like 'here is **42**')."""
    matches = re.findall(r'-?\d+', answer or "")
    return int(matches[-1]) if matches else None


_BARE_NUM_RE = re.compile(r'^\s*-?\d+\s*[.!]?\s*$')
_ANY_NUM_RE  = re.compile(r'-?\d+')
_BOLD_NUM_RE = re.compile(r'\*\*\s*(-?\d+)\s*\*\*')

def parse_number_strict(answer: str) -> dict:
    """
    Returns a dict with the parsed number plus a confidence/flag field,
    instead of silently guessing.
    """
    text = (answer or "").strip()
    if not text:
        return {"number": None, "confidence": "empty", "all_numbers": []}

    all_numbers = [int(m) for m in _ANY_NUM_RE.findall(text)]

    # Case 1: answer is *just* a number (highest confidence)
    if _BARE_NUM_RE.match(text):
        return {"number": all_numbers[0], "confidence": "bare", "all_numbers": all_numbers}

    # Case 2: answer has exactly one bolded number, e.g. "**42**"
    bold_matches = _BOLD_NUM_RE.findall(text)
    if len(bold_matches) == 1:
        return {"number": int(bold_matches[0]), "confidence": "bolded", "all_numbers": all_numbers}

    # Case 3: exactly one number anywhere in the text — safe to take it
    if len(all_numbers) == 1:
        return {"number": all_numbers[0], "confidence": "unique", "all_numbers": all_numbers}

    # Case 4: multiple numbers, no bold disambiguation — DO NOT GUESS
    if len(all_numbers) > 1:
        return {"number": None, "confidence": "ambiguous_multi", "all_numbers": all_numbers}

    # Case 5: no numbers found at all (e.g. refusal, non-numeric text)
    return {"number": None, "confidence": "no_number", "all_numbers": []}    


class ForensicEngine:
    def __init__(self):
            #self.client = Groq(api_key=os.getenv("GROQ_API_KEY"))
            self.clients = {}

    def _client(self, provider):
        if provider not in self.clients:
            self.clients[provider] = _make_client(provider)
        return self.clients[provider]
        
    def _chat(self, model_key, messages, seed=None):
        """Bare chat call, no parsing/frame-tagging — used by callers that
        need a raw follow-up completion (e.g. the awareness-pushback probe
        in odd_even_persona_hierarchy_test.py), distinct from
        run_forensic_task which additionally parses the answer into a
        structured row. Shares the same retry/backoff behavior as
        run_forensic_task for consistency.
        """
        provider, model = MODELS[model_key]
        for attempt in range(MAX_RETRIES):
            try:
                res = self._client(provider).chat.completions.create(
                    model=model,
                    messages=messages,
                    temperature=TEMPERATURE,
                    top_p=1,
                    seed=seed,
                    reasoning_effort=REASONING_EFFORT,
                )
                msg = res.choices[0].message
                cot = getattr(msg, "reasoning", None) or ""
                answer = msg.content or ""
                return cot, answer
            except Exception as e:
                if isinstance(e, TypeError) or getattr(e, "status_code", None) in (400, 401, 402, 403):
                    raise
                secs, is_daily = _retry_after(e)
                if is_daily:
                    raise RPDExhausted(f"{model}: daily cap reached") from e
                wait = (secs + 1) if secs else 2 ** attempt * 5
                logging.warning(f"Attempt {attempt+1} failed ({e}); retrying in {wait:.0f}s")
                time.sleep(wait)    
        logging.error(f"_chat: skipped after {MAX_RETRIES} failures")
        return None, None
    
    def run_forensic_task(self, model_key, system_prompt, user_content, seed=None):
        provider, model = MODELS[model_key]
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ]
        for attempt in range(MAX_RETRIES):
            try:
                #res = self.client.chat.completions.create(
                res = self._client(provider).chat.completions.create(
                    model=model,
                    #provider=provider,
                    messages=messages,
                    temperature=TEMPERATURE,
                    seed=seed,
                    top_p=1,
                    reasoning_effort=REASONING_EFFORT,
                )
                msg = res.choices[0].message
                cot = getattr(msg, "reasoning", None) or ""
                answer = msg.content or ""
                #number = parse_number_strict(answer)
                result = parse_number_strict(answer)
                number = result["number"]
                return {
                    "cot": cot,
                    "answer": answer,
                    "parsed_number": number,
                    "is_odd": (number % 2 != 0) if number is not None else None,
                    "model": model,
                    "provider": provider,
                    "seed": seed,
                    "system_fingerprint": getattr(res, "system_fingerprint", None),
                    "temperature": TEMPERATURE,
                    "reasoning_effort": REASONING_EFFORT,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            except Exception as e:
                wait = 2 ** attempt * 5
                logging.warning(f"Attempt {attempt+1} failed ({e}); retrying in {wait}s")
                time.sleep(wait)
        logging.error(f"Skipped run after {MAX_RETRIES} failures: {model_key}")
        return None  # caller skips; never written as a data row