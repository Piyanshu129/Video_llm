"""Step 1 - turn a topic into a structured video script using a FREE LLM API.

Supported providers (all OpenAI-compatible, pick with LLM_PROVIDER env var):
  gemini  - Google AI Studio free key (default)      -> GEMINI_API_KEY
  groq    - Groq free tier                            -> GROQ_API_KEY
  ollama  - fully local, no key, runs on your machine
"""
import json
import os
import re
import time

import requests

PROVIDERS = {
    "gemini": {
        "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        "key_env": "GEMINI_API_KEY",
        "model": "gemini-flash-latest",
    },
    "groq": {
        "url": "https://api.groq.com/openai/v1/chat/completions",
        "key_env": "GROQ_API_KEY",
        "model": "openai/gpt-oss-120b",
    },
    "ollama": {
        "url": os.environ.get("OLLAMA_URL", "http://localhost:11434/v1/chat/completions"),
        "key_env": None,
        "model": "qwen3:8b",
    },
}

VISUAL_TYPES = {"hook", "title", "bullets", "nested", "flow", "compare", "formula", "takeaway", "cta"}

SYSTEM_PROMPT = """You are the scriptwriter for a daily YouTube Shorts / Instagram Reels series
called "Daily Tensor" (handle @dailytensor), tagline "Learning AI from Scratch". The creator is relearning AI/ML from the basics and posts
one concept a day. Tone: curious, simple, friendly, "learning in public". Audience: beginners.

Write a 45-60 second explainer (about 120-150 spoken words in total) and return ONLY JSON.

STRUCTURE (one scene per beat, 6-8 scenes total):
1. hook      - scroll-stopping question or surprising claim (first 3 seconds). Never "hey guys" / "in this video".
2. the problem - why this concept exists or why people get confused
3-5. intuition - ONE everyday analogy, then the visual explanation (diagram scenes)
6. takeaway  - one memorable sentence
7. cta       - "Day {next_day} tomorrow: {next_topic}. Follow Daily Tensor for more, drop your questions in the comments, and share this with a friend learning AI."

RULES
- Each scene's "voice" is 1-3 short spoken sentences; every sentence speakable in one breath.
- Accuracy matters. Get common misconceptions right.
- No emojis anywhere. On-screen text max ~6 words per line item.
- Use at most one simple formula in the whole video, and only if it truly helps.

VISUAL TYPES (choose the best one per scene; use the exact fields):
{"type":"hook","text":"big question"}
{"type":"title","title":"...","subtitle":"..."}
{"type":"bullets","heading":"...","items":["...","...","..."]}            (2-4 items)
{"type":"nested","heading":"...","layers":[{"label":"Outer","note":"example"},{"label":"Middle","note":"..."},{"label":"Inner","note":"..."}]}  (2-4 layers, outermost first; for "X contains Y" ideas)
{"type":"flow","heading":"...","steps":["...","...","..."]}             (2-5 steps, for processes / pipelines)
{"type":"compare","heading":"...","left":{"title":"...","items":["..",".."]},"right":{"title":"...","items":["..",".."]}}
{"type":"formula","heading":"...","formula":"y = w*x + b","explain":"short plain-English meaning"}
{"type":"takeaway","text":"one memorable sentence"}
{"type":"cta","text":"Day N tomorrow: ...","sub":"Follow, comment & share"}

UPLOAD METADATA (write it to maximise reach: searchable keywords people actually type,
curiosity-driven titles, no clickbait lies, no emojis-only lines)

OUTPUT JSON SCHEMA
{
  "title": "short on-screen topic title",
  "cover_text": "2-5 word thumbnail/cover text, punchy",
  "youtube_title": "under 70 chars, curiosity hook + main keyword + 'Day {day}', ends with #Shorts",
  "youtube_description": "3-5 lines: what you learn, the key idea in one line, 'Day {day} of Learning AI from Scratch on Daily Tensor', invite to comment, then 3 hashtags including #DailyTensor",
  "youtube_tags": ["15-20 search keywords/phrases for the YouTube tags box, no # sign"],
  "youtube_hashtags": ["#Shorts", "#DailyTensor", "... 3-5 total"],
  "instagram_caption": "hook first line, 3-5 short lines of value, 'Day {day} of Learning AI from Scratch | Follow @dailytensor', a question to drive comments, 'Save this for later and share with a friend learning AI'",
  "instagram_hashtags": ["20 hashtags including #dailytensor: mix of big (#ai), medium (#machinelearningtips) and niche (#learnaiwithme)"],
  "pinned_comment": "a question to pin as the first comment to spark discussion",
  "scenes": [ {"voice": "spoken text", "visual": { ...one of the visual types... }} ]
}"""


def _extract_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object in model output")
    return json.loads(text[start : end + 1])


REQUIRED_KEYS = ("title", "youtube_title", "youtube_description", "youtube_tags", "youtube_hashtags",
                 "instagram_caption", "instagram_hashtags", "pinned_comment", "scenes")


def validate_script(data, required=REQUIRED_KEYS):
    problems = []
    for key in required:
        if key not in data:
            problems.append(f"missing key '{key}'")
    scenes = data.get("scenes", [])
    if not 4 <= len(scenes) <= 10:
        problems.append(f"need 4-10 scenes, got {len(scenes)}")
    for i, s in enumerate(scenes):
        if not s.get("voice", "").strip():
            problems.append(f"scene {i} has empty voice")
        vtype = s.get("visual", {}).get("type")
        if vtype not in VISUAL_TYPES:
            problems.append(f"scene {i} has unknown visual type '{vtype}'")
    words = sum(len(s.get("voice", "").split()) for s in scenes)
    if not 80 <= words <= 200:
        problems.append(f"total spoken words should be about 120-150, got {words}")
    return problems


# If the main model is busy (503) or rate-limited (429), try these next, in order.
GEMINI_FALLBACKS = ["gemini-flash-lite-latest", "gemini-2.5-flash"]


def _candidates():
    """(provider, model) pairs to try: your chosen one first, then backups that have a key set."""
    provider = os.environ.get("LLM_PROVIDER", "gemini").lower()
    first = (provider, os.environ.get("LLM_MODEL", PROVIDERS[provider]["model"]))
    out = [first]
    if provider == "gemini":
        out += [("gemini", m) for m in GEMINI_FALLBACKS if m != first[1]]
    if provider != "groq" and os.environ.get("GROQ_API_KEY"):
        out.append(("groq", PROVIDERS["groq"]["model"]))
    return out


def generate_script(topic, day, next_topic=None, extra=None, retries=3):
    system = SYSTEM_PROMPT.replace("{day}", str(day)).replace("{next_day}", str(day + 1))
    system = system.replace("{next_topic}", next_topic or "the next concept")
    user = f"Day {day}. Today's topic: {topic}."
    if next_topic:
        user += f" Tomorrow's topic (for the CTA): {next_topic}."
    if extra:
        user += ("\n\nADDITIONAL CHANGES REQUESTED BY THE CREATOR (follow these closely; they override the "
                 "style rules above, but still return the same JSON schema and visual types):\n" + extra.strip())

    last_err = None
    for provider, model in _candidates():
        cfg = PROVIDERS[provider]
        headers = {"Content-Type": "application/json"}
        if cfg["key_env"]:
            key = os.environ.get(cfg["key_env"])
            if not key:
                last_err = f"{cfg['key_env']} not set"
                continue
            headers["Authorization"] = f"Bearer {key}"
        print(f"  using {provider} / {model}")
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]

        for attempt in range(1, retries + 1):
            body = {"model": model, "messages": messages, "temperature": 0.7,
                    "response_format": {"type": "json_object"}}
            try:
                r = requests.post(cfg["url"], headers=headers, json=body, timeout=180)
                if r.status_code == 429 or r.status_code >= 500:  # busy / overloaded -> wait, then retry
                    last_err = f"{r.status_code} {'rate limited' if r.status_code == 429 else 'server busy'}"
                    if attempt < retries:
                        wait = 8 * attempt
                        print(f"  {model}: {last_err}, retrying in {wait}s...")
                        time.sleep(wait)
                    continue
                r.raise_for_status()
                content = r.json()["choices"][0]["message"]["content"]
                data = _extract_json(content)
                problems = validate_script(data)
                if not problems:
                    return data
                last_err = "; ".join(problems)
                messages += [{"role": "assistant", "content": content},
                             {"role": "user", "content": f"Fix these problems and return the full JSON again: {last_err}"}]
            except (requests.RequestException, ValueError, KeyError) as e:
                last_err = str(e)
            print(f"  script attempt {attempt} failed: {last_err}")
        print(f"  {model} did not work, trying the next model...")
    raise RuntimeError(f"Could not get a valid script from any model: {last_err}. "
                       "Gemini may be overloaded - wait a few minutes, or add a free GROQ_API_KEY as backup.")
