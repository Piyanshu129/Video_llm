"""Topic in -> finished Short out.

  python make_short.py --topic "Gradient Descent"      # one-off, auto day number
  python make_short.py                                 # next topic from Telegram or topics.txt
  python make_short.py --script-json my.json           # skip the LLM, render your own script

  python make_short.py --topic "Gradient Descent" --day 9 --next-topic "Learning Rate" --voice en-IN-NeerjaNeural
  python make_short.py --topic "Gradient Descent" --extra "use a cricket analogy, add the formula"

Outputs go to output/day_XX_<slug>/ : video.mp4, upload_details.txt, script.json
"""
import argparse
import json
import os
import re
import shutil
import sys

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from llm import generate_script, validate_script  # noqa: E402
from render import render_video  # noqa: E402
from themes import load_theme  # noqa: E402
from tts import synthesize  # noqa: E402

STATE = os.path.join(HERE, "state.json")
TOPICS = os.path.join(HERE, "topics.txt")


# ---------------------------------------------------------------- state & topics
def today():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo(os.environ.get("TZ_NAME", "Asia/Kolkata"))).strftime("%Y-%m-%d")


def load_state():
    if os.path.exists(STATE):
        with open(STATE) as f:
            return json.load(f)
    return {"day": 0, "done": [], "telegram_offset": 0}


def save_state(state):
    with open(STATE, "w") as f:
        json.dump(state, f, indent=2)


def queued_topics(state):
    if not os.path.exists(TOPICS):
        return []
    with open(TOPICS) as f:
        lines = [l.strip() for l in f if l.strip() and not l.startswith("#")]
    return [t for t in lines if t not in state["done"]]


# ---------------------------------------------------------------- telegram (free bot = your inbox + remote control)
def tg_token():
    return os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")


def telegram_topics(state):
    """Messages you sent to your bot since last run become topics (one per line)."""
    token, chat = tg_token()
    if not token:
        return []
    r = requests.get(f"https://api.telegram.org/bot{token}/getUpdates",
                     params={"offset": state.get("telegram_offset", 0) + 1, "timeout": 0}, timeout=30)
    topics = []
    for upd in r.json().get("result", []):
        state["telegram_offset"] = upd["update_id"]
        msg = upd.get("message") or {}
        if chat and str(msg.get("chat", {}).get("id")) != str(chat):
            continue
        text = (msg.get("text") or "").strip()
        if text and not text.startswith("/"):
            topics += [t.strip() for t in text.splitlines() if t.strip()]
    return topics


def telegram_send(video, post_text):
    token, chat = tg_token()
    if not (token and chat):
        return
    base = f"https://api.telegram.org/bot{token}"
    with open(video, "rb") as f:
        requests.post(f"{base}/sendVideo", data={"chat_id": chat, "supports_streaming": "true"},
                      files={"video": f}, timeout=300)
    requests.post(f"{base}/sendMessage", data={"chat_id": chat, "text": post_text[:4000]}, timeout=60)


def telegram_notify(text):
    token, chat = tg_token()
    if token and chat:
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      data={"chat_id": chat, "text": text}, timeout=60)


# ---------------------------------------------------------------- pipeline
def slugify(s):
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:40]


def _tags(items, hash_sign=True):
    out = []
    for t in items or []:
        t = t.strip()
        if not t:
            continue
        if hash_sign:
            t = "#" + t.lstrip("#").replace(" ", "")
        out.append(t)
    return out


def post_text(script, day, topic):
    """Everything you need to paste when uploading, in one text file."""
    g = script.get
    yt_hash = " ".join(_tags(g("youtube_hashtags") or g("hashtags") or ["#Shorts"]))
    ig_hash = " ".join(_tags(g("instagram_hashtags") or g("hashtags")))
    yt_tags = ", ".join(_tags(g("youtube_tags"), hash_sign=False))
    line = "=" * 60
    return f"""DAY {day}: {topic}
{line}
YOUTUBE SHORTS
{line}
TITLE (paste in the title box):
{g("youtube_title", f"Day {day}: {topic} #Shorts")}

DESCRIPTION:
{g("youtube_description", g("instagram_caption", ""))}

{yt_hash}

TAGS (paste in Show more > Tags):
{yt_tags}

{line}
INSTAGRAM REELS
{line}
CAPTION:
{g("instagram_caption", "")}

.
.
{ig_hash}

COVER TEXT (for the reel cover / thumbnail):
{g("cover_text", g("title", topic))}

{line}
PIN THIS AS THE FIRST COMMENT (both platforms)
{line}
{g("pinned_comment", "What topic should I cover next? Tell me below!")}

{line}
VOICEOVER SCRIPT
{line}
""" + "\n".join(s["voice"] for s in script["scenes"]) + "\n"


ENGAGEMENT = "Follow for more, drop your questions in the comments, and share this with a friend learning AI."


def enforce_cta(script, day, next_topic):
    """Guarantee the last scene says tomorrow's topic + follow/comment/share, whatever the LLM wrote."""
    first = f"Day {day + 1} tomorrow: {next_topic}." if next_topic else "New AI concept every day."
    cta = {"voice": f"{first} {ENGAGEMENT}",
           "visual": {"type": "cta", "text": first.rstrip("."), "sub": "Follow, comment & share"}}
    if script["scenes"] and script["scenes"][-1].get("visual", {}).get("type") == "cta":
        script["scenes"][-1] = cta
    else:
        script["scenes"].append(cta)
    return script


def make_one(topic, day, next_topic=None, script_json=None, tts_engine=None, theme=None,
             voice=None, rate=None, extra=None):
    out_dir = os.path.join(HERE, "output", f"day_{day:02d}_{slugify(topic)}")
    work = os.path.join(out_dir, "_work")
    os.makedirs(work, exist_ok=True)

    print(f"[1/3] Writing script for Day {day}: {topic}")
    if script_json:
        with open(script_json) as f:
            script = json.load(f)
        problems = validate_script(script, required=("title", "scenes"))
        if problems:
            print("  warning:", "; ".join(problems))
    else:
        script = generate_script(topic, day, next_topic, extra)
    script = enforce_cta(script, day, next_topic)
    with open(os.path.join(out_dir, "script.json"), "w") as f:
        json.dump(script, f, indent=2, ensure_ascii=False)

    print("[2/3] Generating voiceover")
    voice_wav, durations, words = synthesize(script["scenes"], work, voice=voice, rate=rate, engine=tts_engine)

    print("[3/3] Rendering video")
    video = os.path.join(out_dir, "video.mp4")
    music = os.path.join(HERE, "assets", "music.mp3")
    render_video(script, day, durations, words, voice_wav, video, music=music, theme=load_theme(theme))

    text = post_text(script, day, topic)
    with open(os.path.join(out_dir, "upload_details.txt"), "w") as f:
        f.write(text)
    shutil.rmtree(work, ignore_errors=True)
    print(f"Done -> {video}")
    return video, text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--topic", help="today's topic (otherwise taken from Telegram, then topics.txt)")
    ap.add_argument("--day", type=int, help="override the day number")
    ap.add_argument("--next-topic", help="tomorrow's topic for the call-to-action")
    ap.add_argument("--script-json", help="render this script instead of calling the LLM")
    ap.add_argument("--tts", choices=["edge", "silent"], help="silent = offline test without voice")
    ap.add_argument("--max", type=int, default=1, help="max videos to make in this run")
    ap.add_argument("--voice", help="edge-tts voice, e.g. en-IN-NeerjaNeural (default en-IN-PrabhatNeural)")
    ap.add_argument("--rate", help="speaking speed, e.g. +0%%, +15%% or --rate=-5%% (default +8%%)")
    ap.add_argument("--extra", help='additional changes for the AI script, e.g. "use a cricket analogy, keep it under 40 sec"')
    ap.add_argument("--theme", help="preset (midnight, neon, sunset, ocean, light) or saved theme name")
    ap.add_argument("--no-queue", action="store_true", help="only use Telegram topics, never topics.txt")
    args = ap.parse_args()

    state = load_state()
    if args.topic:
        topics = [args.topic]
    else:
        tg = telegram_topics(state)
        if len(tg) > args.max:  # extra topics sent in one go are queued for the next days
            with open(TOPICS, "a") as f:
                f.write("\n" + "\n".join(tg[args.max:]) + "\n")
        topics = tg[: args.max]
        if not topics and not args.no_queue and state.get("last_made") != today():
            topics = queued_topics(state)[:1]  # nothing sent today -> take the next planned topic
        save_state(state)  # remember the Telegram offset even if nothing is new
    if not topics:
        print("No new topic. Send one to your Telegram bot or add lines to topics.txt.")
        return

    for topic in topics[: args.max]:
        day = args.day or state["day"] + 1
        upcoming = [t for t in queued_topics(state) if t != topic]
        nxt = args.next_topic or (upcoming[0] if upcoming else None)
        try:
            video, text = make_one(topic, day, nxt, args.script_json, args.tts, args.theme, args.voice, args.rate,
                                   args.extra)
        except Exception as e:
            telegram_notify(f"Day {day} ({topic}) failed: {e}")
            raise
        telegram_send(video, text)
        state["day"] = max(state["day"], day)
        state["done"].append(topic)
        state["last_made"] = today()
        save_state(state)


if __name__ == "__main__":
    main()
