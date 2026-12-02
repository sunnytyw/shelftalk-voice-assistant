import json, os, shutil, subprocess, sys, tempfile, wave
from functools import lru_cache
from pathlib import Path
import numpy as np
from settings import ROOT


def duration(path):
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / w.getframerate()


@lru_cache(maxsize=2)
def whisper_model(name):
    from faster_whisper import WhisperModel

    return WhisperModel(name, device="cpu", compute_type="int8")


def transcribe(path):
    mode = os.getenv("ASR_BACKEND", "whisper")
    # Decode once, limit runtime/size, reject silence before either recognizer.
    result = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(path),
            "-t",
            "61",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-f",
            "s16le",
            "pipe:1",
        ],
        capture_output=True,
        check=True,
        timeout=30,
    )
    pcm = result.stdout
    a = np.frombuffer(pcm, dtype="<i2")
    if (
        len(a) < 2400
        or len(a) > 960000
        or np.sqrt(np.mean((a.astype("float32") / 32768) ** 2)) < 0.002
    ):
        raise ValueError("Record a clear request between 0.15 and 60 seconds.")
    if mode == "whisper":
        parts, _ = whisper_model(os.getenv("WHISPER_MODEL", "base.en")).transcribe(
            a.astype("float32") / 32768,
            language="en",
            beam_size=5,
            vad_filter=True,
            condition_on_previous_text=False,
        )
        segments = [
            {"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()}
            for s in parts
        ]
        text = " ".join(s["text"] for s in segments)
    elif mode == "commands":
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "audio.pcm"
            raw.write_bytes(pcm)
            out = Path(tmp) / "asr.json"
            subprocess.run(
                ["node", str(ROOT / "tools/voice.cjs"), "hear", str(raw), str(out)],
                check=True,
                timeout=30,
                capture_output=True,
            )
            answer = json.loads(out.read_text())
            text = answer["text"]
            segments = answer["segments"]
    else:
        raise ValueError("Unknown ASR_BACKEND")
    if not text.strip():
        raise ValueError("Speech was unclear. Please record it again.")
    return {"backend": mode, "text": text, "segments": segments}


def synthesize(text, path, rate=170, fit=True):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    preset = os.getenv("TTS_BACKEND", "auto")
    voice = os.getenv("TTS_VOICE")
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "raw.wav"
        if preset == "openai":
            # Natural voice from OpenAI TTS; falls back to the local engines on any error.
            try:
                from openai import OpenAI

                reply = OpenAI(timeout=20).audio.speech.create(
                    model=os.getenv("TTS_MODEL", "gpt-4o-mini-tts"),
                    voice=voice or "alloy",
                    input=text,
                    response_format="mp3",
                )
                mp3 = Path(tmp) / "speech.mp3"
                mp3.write_bytes(reply.content)
                subprocess.run(
                    ["ffmpeg", "-y", "-v", "error", "-i", str(mp3), str(raw)],
                    check=True,
                    capture_output=True,
                    timeout=15,
                )
            except Exception:
                preset = "auto"
        if raw.exists():
            pass
        elif preset == "mac" or (preset in ("auto", "native") and sys.platform == "darwin" and shutil.which("say")):
            # macOS voices sound far more natural than eSpeak; TTS_VOICE picks one (say -v '?').
            aiff = Path(tmp) / "speech.aiff"
            subprocess.run(
                ["say", "-r", str(rate)] + (["-v", voice] if voice else []) + ["-o", str(aiff), text],
                check=True,
                capture_output=True,
                timeout=20,
            )
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(aiff), str(raw)],
                check=True,
                capture_output=True,
                timeout=15,
            )
        elif preset in ("auto", "native") and (
            shutil.which("espeak-ng") or shutil.which("espeak")
        ):
            subprocess.run(
                [
                    shutil.which("espeak-ng") or shutil.which("espeak"),
                    "-v",
                    "en-us",
                    "-s",
                    str(rate),
                    "-w",
                    str(raw),
                    text,
                ],
                check=True,
                capture_output=True,
                timeout=20,
            )
        elif preset in ("auto", "native") and shutil.which("say"):
            aiff = Path(tmp) / "speech.aiff"
            subprocess.run(
                ["say", "-r", str(rate), "-o", str(aiff), text],
                check=True,
                capture_output=True,
                timeout=20,
            )
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(aiff), str(raw)],
                check=True,
                capture_output=True,
                timeout=15,
            )
        if not raw.exists() or duration(raw) < 0.1:
            subprocess.run(
                [
                    "node",
                    str(ROOT / "tools/voice.cjs"),
                    "speak",
                    text,
                    str(raw),
                    str(rate),
                ],
                check=True,
                capture_output=True,
                timeout=25,
            )
        seconds = duration(raw)
        if seconds < 0.1:
            raise ValueError("The voice engine returned empty audio.")
        cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(raw)]
        if fit and seconds > 14.8:
            cmd += ["-af", f"atempo={seconds/14.7:.4f}"]
        subprocess.run(
            cmd + ["-ac", "1", "-ar", "22050", str(path)],
            check=True,
            capture_output=True,
            timeout=20,
        )
    return round(duration(path), 2)
