"""Strands Agents explainer (AWS open-source agent framework).
It ONLY writes the student-side summary and a short call script. It never decides risk and never writes the
parent's safety advice (that is fixed text in copy.py). If the AI is off, slow or returns bad output we fall back to
a template and mark live_ai = False, so the dashboard never pretends."""
import json
import os
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutTimeout

from . import copy as C

SYSTEM_PROMPT = (
    "You help a student whose family member may be at risk of carbon monoxide poisoning tonight. "
    "You receive a risk level and a reason that are ALREADY decided. Never change the level, never diagnose, "
    "never add new medical or safety advice. Reply with JSON only, no markdown: "
    '{"summary": "max 2 short sentences", "call_script": "max 2 short sentences the student can say to their relative"}. '
    "Write in simple, warm {language}."
)
MAX_LEN = 240
TIMEOUT_S = 6
_pool = ThreadPoolExecutor(max_workers=2)


def _template(lang, name, relation, reason):
    summary = (f"{name} ({relation}): {reason}।" if lang != "en" else f"{name} ({relation}): {reason}.")
    return {"summary": summary, "call_script": C.t(lang, "script"), "live_ai": False}


def _build_agent(lang):
    provider = os.getenv("MODEL_PROVIDER", "none").lower()
    if provider == "none":
        return None
    from strands import Agent
    if provider == "bedrock":
        from strands.models import BedrockModel
        model = BedrockModel(model_id=os.getenv("BEDROCK_MODEL_ID", "amazon.nova-lite-v1:0"),
                             region_name=os.getenv("AWS_REGION", "ap-south-1"))
    elif provider == "openai":
        from strands.models.openai import OpenAIModel
        model = OpenAIModel(client_args={"api_key": os.environ["OPENAI_API_KEY"]},
                            model_id=os.getenv("OPENAI_MODEL", "gpt-4o-mini"))
    else:
        return None
    language = "English" if lang == "en" else "Hindi (Devanagari script)"
    return Agent(model=model, system_prompt=SYSTEM_PROMPT.replace("{language}", language), callback_handler=None)


def _run_agent(lang, name, relation, level, reason):
    """Call the Strands agent. Returns the raw text. Separate function so tests can replace it."""
    agent = _build_agent(lang)
    if agent is None:
        return None
    return str(agent(f"Risk level: {level}. Reason: {reason}. Relative: {name} ({relation})."))


def _parse(raw):
    raw = (raw or "").strip().replace("```json", "").replace("```", "").strip()
    data = json.loads(raw)
    summary, script = str(data["summary"]).strip(), str(data["call_script"]).strip()
    if not summary or not script or len(summary) > MAX_LEN or len(script) > MAX_LEN:
        raise ValueError("bad length")
    return {"summary": summary, "call_script": script, "live_ai": True}


def explain(lang, name, relation, level, reason):
    fallback = _template(lang, name, relation, reason)
    if os.getenv("MODEL_PROVIDER", "none").lower() == "none":
        return fallback
    try:
        fut = _pool.submit(_run_agent, lang, name, relation, level, reason)
        return _parse(fut.result(timeout=TIMEOUT_S))
    except (FutTimeout, Exception) as e:
        print("explainer fallback:", type(e).__name__, e)
        return fallback
