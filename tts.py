"""Step 2 - free voiceover with word-level timings (for synced captions).

Uses edge-tts (Microsoft Edge neural voices, no API key, free).
Good voices:  en-IN-PrabhatNeural (Indian male), en-IN-NeerjaNeural (Indian female),
              en-US-AndrewNeural, en-US-AvaNeural, en-GB-RyanNeural
List all:     edge-tts --list-voices
"""
import asyncio
import os
import subprocess

SAMPLE_RATE = 24000
SCENE_GAP = 0.25  # seconds of silence between scenes


def _ffmpeg(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def _duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", path], capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def _spread_words(text, start, end):
    """Fallback timing: spread words across a span proportional to their length."""
    words = text.split()
    total = sum(len(w) + 1 for w in words) or 1
    t, out = start, []
    for w in words:
        d = (end - start) * (len(w) + 1) / total
        out.append({"start": t, "end": t + d, "word": w})
        t += d
    return out


async def _edge_scene(text, voice, rate, mp3_path):
    import edge_tts
    try:
        comm = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
    except TypeError:  # older edge-tts versions emit WordBoundary by default
        comm = edge_tts.Communicate(text, voice, rate=rate)
    words = []
    with open(mp3_path, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                s = chunk["offset"] / 1e7
                words.append({"start": s, "end": s + chunk["duration"] / 1e7, "word": chunk["text"]})
    return words


def _attach_punctuation(words, text):
    """edge-tts word events drop punctuation; re-attach it from the source text for nicer captions."""
    tokens = text.split()
    if len(tokens) == len(words):
        for w, tok in zip(words, tokens):
            w["word"] = tok
    return words


def synthesize(scenes, workdir, voice=None, rate=None, engine=None):
    """Returns (audio_wav_path, [scene durations], [word timings across the whole track])."""
    voice = voice or os.environ.get("TTS_VOICE", "en-IN-PrabhatNeural")
    rate = rate or os.environ.get("TTS_RATE", "+8%")
    engine = engine or os.environ.get("TTS_ENGINE", "edge")
    os.makedirs(workdir, exist_ok=True)

    wavs, durations, all_words, offset = [], [], [], 0.0
    for i, scene in enumerate(scenes):
        text = scene["voice"].strip()
        wav = os.path.join(workdir, f"scene_{i:02d}.wav")
        if engine == "silent":  # offline test mode: silence sized like real speech (~2.6 words/sec)
            dur = max(1.5, len(text.split()) / 2.6)
            _ffmpeg("-f", "lavfi", "-i", f"anullsrc=r={SAMPLE_RATE}:cl=mono", "-t", f"{dur:.3f}", wav)
            words = _spread_words(text, 0.0, dur)
        else:
            mp3 = os.path.join(workdir, f"scene_{i:02d}.mp3")
            words = asyncio.run(_edge_scene(text, voice, rate, mp3))
            _ffmpeg("-i", mp3, "-ar", str(SAMPLE_RATE), "-ac", "1", wav)
            dur = _duration(wav)
            words = _attach_punctuation(words, text) if words else _spread_words(text, 0.0, dur)
        dur += SCENE_GAP
        for w in words:
            all_words.append({"start": w["start"] + offset, "end": w["end"] + offset, "word": w["word"]})
        wavs.append(wav)
        durations.append(dur)
        offset += dur

    # concatenate scenes with a short gap between them
    gap = os.path.join(workdir, "gap.wav")
    _ffmpeg("-f", "lavfi", "-i", f"anullsrc=r={SAMPLE_RATE}:cl=mono", "-t", str(SCENE_GAP), gap)
    listfile = os.path.join(workdir, "concat.txt")
    with open(listfile, "w") as f:
        for w in wavs:
            f.write(f"file '{os.path.abspath(w)}'\nfile '{os.path.abspath(gap)}'\n")
    voice_wav = os.path.join(workdir, "voice.wav")
    _ffmpeg("-f", "concat", "-safe", "0", "-i", listfile, "-ar", str(SAMPLE_RATE), "-ac", "1", voice_wav)
    return voice_wav, durations, all_words
