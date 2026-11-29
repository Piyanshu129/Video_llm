# AutoShorts: topic in, finished AI Short out (100% free)

Give it a topic and it makes a ready-to-post YouTube Short / Instagram Reel for your
**"Learning AI from Scratch"** series:
- `video.mp4`: a 9:16, 45-60 sec animated explainer with voiceover and word-by-word captions
- `upload_details.txt`: YouTube title, description, tags and hashtags, the Instagram caption and hashtags, cover text and a comment to pin

```
topic --> Gemini/Groq (free) writes the script as JSON scenes
      --> edge-tts (free) speaks it, with word timings
      --> your theme sets the colours
      --> Pillow + ffmpeg animate the scenes and captions
      --> video.mp4 + upload_details.txt   (optionally sent to your Telegram)
```

---

## Quick start (Mac + PyCharm)

**1. Install ffmpeg** (PyCharm Terminal):
```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"   # skip if `brew --version` works
brew install ffmpeg
```
Restart PyCharm afterwards.

**2. Python environment:** PyCharm → Settings → Project → Python Interpreter → Add Local Interpreter →
Virtualenv → New (Python 3.10+). Then, in a new Terminal tab showing `(.venv)`:
```bash
pip install -r requirements.txt
```

**3. Free Gemini key:** https://aistudio.google.com/apikey → *Create API key*. Save it once:
```bash
echo 'export GEMINI_API_KEY="paste_your_key_here"' >> ~/.zshrc && source ~/.zshrc
```

**4. Make a video:**
```bash
python make_short.py --topic "Gradient Descent" --day 9 --next-topic "Learning Rate" --voice en-IN-NeerjaNeural
```
After about 1-2 minutes, open `output/day_09_gradient_descent/`.

---

## The make_short command

```bash
python make_short.py --topic "TOPIC" --day N --next-topic "TOMORROW'S TOPIC" --voice VOICE [options]
```

| Option | What it does | Example |
|---|---|---|
| `--topic` | Today's topic (required for manual runs) | `--topic "Gradient Descent"` |
| `--day` | Day number shown in the video and title. Leave it out to auto-count up | `--day 9` |
| `--next-topic` | Tomorrow's topic, announced at the end. Leave it out to use the next line of `topics.txt` | `--next-topic "Learning Rate"` |
| `--voice` | Voice for this video (default `en-IN-PrabhatNeural`) | `--voice en-IN-NeerjaNeural` |
| `--rate` | Speaking speed (default `+8%`). **Use `=`** | `--rate=+15%`, `--rate=-5%` |
| `--extra` | **Additional changes** for the AI script, in plain English (optional) | `--extra "use a cricket analogy"` |
| `--theme` | Colour theme (default `midnight`) | `--theme neon` |
| `--script-json` | Render your own script file instead of calling the AI | `--script-json examples/day01_ai_ml_dl.json` |
| `--tts silent` | Test the visuals without a voice (works offline) | `--tts silent` |

**Full example:**
```bash
python make_short.py --topic "Backpropagation" --day 18 --next-topic "Epochs and Batches" --voice en-US-AndrewNeural --rate=+10% --theme ocean --extra "use a school exam analogy"
```

### Additional changes (`--extra`)
Tell the AI anything extra for this one video. Your instructions override the default style, but the
video format stays the same:
```bash
python make_short.py --topic "Gradient Descent" --day 9 --next-topic "Learning Rate" --extra "Explain it with a cricket analogy and show the formula"
```
More ideas:
- `--extra "Keep it under 40 seconds"`
- `--extra "Use Hinglish words naturally, audience is Indian students"`
- `--extra "Start with a common interview question about this topic"`
- `--extra "Mention a real example from ChatGPT or self-driving cars"`
- `--extra "Use a flowchart for the main explanation"`

Use double quotes around the text. `--extra` only affects AI-written scripts, so it does nothing with `--script-json`.

### Voices
| Voice | Sound |
|---|---|
| `en-IN-PrabhatNeural` | Indian male (default) |
| `en-IN-NeerjaNeural` | Indian female |
| `en-US-AndrewNeural` | US male, warm |
| `en-US-AvaNeural` | US female |
| `en-GB-RyanNeural` | British male |

List them all with `edge-tts --list-voices`. To hear one first:
```bash
edge-tts --voice en-IN-NeerjaNeural --text "Gradient descent is how AI learns." --write-media test.mp3 && afplay test.mp3
```

### What you get in `output/day_XX_topic/`
| File | Contents |
|---|---|
| `video.mp4` | The final Short/Reel (1080x1920, under 60 sec) |
| `upload_details.txt` | **YouTube:** title (with #Shorts), description, hashtags, 15-20 tags · **Instagram:** caption, 20 hashtags, cover text · **Pinned comment** for both · full voiceover script |
| `script.json` | The scene-by-scene script, so you can edit it and re-render with `--script-json` |

### How every video ends
The last scene is added automatically, whatever the AI writes:
> "Day 10 tomorrow: Learning Rate. Follow for more, drop your questions in the comments, and share this with a friend learning AI."

On screen, the **FOLLOW · COMMENT · SHARE** buttons pop in as each word is spoken.
To change this sentence, edit `ENGAGEMENT` in `make_short.py`.

### Day counter
The day number and finished topics are saved in `state.json`. Pass `--day` to set it yourself.
To start over from Day 1, delete `state.json`.

---

## Themes
```bash
python theme_tool.py --list                     # presets: midnight, neon, sunset, ocean, light
python theme_tool.py --preview neon             # see it before making a video (opens on Mac)
python make_short.py --topic "..." --theme neon
```
**Copy the look of any image or video** (a reel you like, a thumbnail, your brand colours):
```bash
python theme_tool.py ~/Downloads/reference.mp4 --name mystyle          # measures the colours (no AI needed)
python theme_tool.py ~/Downloads/reference.mp4 --name mystyle --llm    # + local AI reads the style (optional)
python make_short.py --topic "..." --theme mystyle
```
Saved to `themes/mystyle.json`, which you can edit by hand.

**Optional local AI (free, private, runs on your Mac):** install Ollama from https://ollama.com, then run
`ollama pull qwen2.5vl:7b` (about 6 GB; needs about 8 GB of free RAM, and works well on Apple Silicon). Without Ollama,
`--llm` just falls back to the measured colours. To use another vision model, set `OLLAMA_VISION_MODEL=llava:7b`.

---

## Optional: full automation (Telegram + GitHub, laptop can stay off)
You send a topic to your Telegram bot, and the video plus `upload_details.txt` text come back to Telegram.
If you send nothing that day, at 8 PM IST it makes the next line of `topics.txt`.

**1. Telegram bot:** in Telegram, open **@BotFather** → `/newbot` → copy the **token**. Send your bot "hi", then open
`https://api.telegram.org/bot<TOKEN>/getUpdates` and copy the number in `"chat":{"id": ...}`. That's your **chat ID**.

**2. GitHub:** create a **public** repo (unlimited free Actions minutes), then push this folder:
```bash
git init && git add . && git commit -m "AutoShorts"
git branch -M main
git remote add origin https://github.com/<your-username>/autoshorts.git
git push -u origin main
```

**3. Secrets:** Repo → Settings → Secrets and variables → Actions:

| Secret | Value |
|---|---|
| `GEMINI_API_KEY` | your Gemini key (or `GROQ_API_KEY`) |
| `TELEGRAM_BOT_TOKEN` | from step 1 |
| `TELEGRAM_CHAT_ID` | from step 1 |

Optional **Variables** (same page, Variables tab): `TTS_VOICE`, `TTS_RATE`, `THEME` (commit `themes/<name>.json` for custom themes),
`LLM_PROVIDER` (`gemini` / `groq`), `LLM_MODEL`.

**4. Test:** Actions → Daily AI Short → Run workflow → type a topic. The video arrives on Telegram in about 3-5 minutes.

**Daily use:** send the topic to your bot and the video arrives within about 2 hours (it checks every 2 hours).
Send several lines at once and they're queued for the next days. For a video right away, use Run workflow in the GitHub app.

---

## Customize
- **Background music:** drop a royalty-free track at `assets/music.mp3` (YouTube Audio Library is free). It's mixed in quietly.
- **Ending sentence:** `ENGAGEMENT` in `make_short.py`.
- **Script style, tone and hashtag strategy:** `SYSTEM_PROMPT` in `llm.py`.
- **Series name:** the `series=` argument in `render_video` (`render.py`).
- **Layout / caption size:** `render.py` (`CAPTION_Y`, `font(70, ...)` in `caption_image`).
- **Fonts:** uses Inter if installed, otherwise Arial on Mac. For Inter, put its `.ttf` files in `fonts/`.
- **Fully offline scripts:** install Ollama, run `ollama pull qwen3:8b`, then `export LLM_PROVIDER=ollama`.

## Troubleshooting
| Error | Fix |
|---|---|
| `SSL: CERTIFICATE_VERIFY_FAILED` | `pip install --upgrade certifi`, or run *Install Certificates.command* in your Python folder |
| `ffmpeg: not found` | `brew install ffmpeg`, then restart PyCharm |
| `Set GEMINI_API_KEY` | Do step 3 of Quick start, then open a new Terminal tab |
| `429` / quota errors | Free limit reached: wait a bit, or `export LLM_PROVIDER=groq` + `GROQ_API_KEY` |
| `Could not get a valid script` | Run again; the AI occasionally returns bad JSON |
| `--rate` error | Write it with `=`: `--rate=-5%` |

## What it costs: nothing (no paid features are used)
| Part | Service | Cost | Catch |
|---|---|---|---|
| Script writing | Gemini API free tier | Free | Daily request limits; Google may use free-tier prompts to improve its products (fine for public educational content) |
| Script backup | Groq free tier | Free | Smaller limits per day |
| Script, fully offline | Ollama (local) | Free | Needs a decent Mac/PC |
| Voice | edge-tts (Microsoft Edge read-aloud voices) | Free | Unofficial, no key needed; could stop working if Microsoft changes it |
| Theme from reference | Pillow colour analysis + optional Ollama vision | Free | Ollama needs about 6 GB of disk space |
| Rendering | Python + ffmpeg | Free | — |
| Automation | GitHub Actions | Free | Public repo: unlimited. Private: 2,000 min/month (about 60-100 videos) |
| Delivery | Telegram bot | Free | Videos up to 50 MB (ours are about 5-15 MB) |

Optional paid upgrades if you ever want them: ElevenLabs voices (more natural or your cloned voice), a paid Gemini tier (higher limits).

## Honest limits
- The visuals are clean motion-graphics templates (hook, bullets, nested circles, flowchart, compare, formula, takeaway, call to action). They aren't hand-animated, so check each video before posting; LLMs occasionally get a detail wrong.
- Posting is manual: upload `video.mp4` to Shorts and Reels and paste from `upload_details.txt` (about 2 minutes). Auto-uploading to YouTube is possible with the free YouTube Data API if you want to add it later.
- Hashtags and tags help discovery, but on Shorts and Reels the hook and how many people watch to the end matter most.
- Free tiers change their limits sometimes. If Gemini errors, switch `LLM_PROVIDER` to `groq`.
