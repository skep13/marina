"""A Wyoming wake word service that wakes only on her name, "Marina".

No wake word model knows "Marina", so this hears it the way her desktop app
does: find speech in the audio stream, transcribe each short burst with a
small local Whisper model, and report a detection when her name is in it.

Everything runs on the machine with the mic. Audio and transcripts are never
sent anywhere or written down; only the fact that she was called is logged.

When the command comes in the same breath ("Marina, what time is it?") the
satellite would only start listening after it was said. So with --ha-url,
what follows her name goes straight to Home Assistant: its own agent first
(lights, the TV), Marina's agent when that doesn't understand, and the answer
is spoken on this satellite. Only that command text leaves the machine.

Run it next to wyoming-satellite and point --wake-uri at it:

    python marina_wake.py --uri tcp://127.0.0.1:10400
"""

import argparse
import asyncio
import logging
import json
import re
import urllib.request
from functools import partial
from pathlib import Path

import numpy as np
import webrtcvad
from faster_whisper import WhisperModel
from wyoming.audio import AudioChunk, AudioChunkConverter, AudioStart, AudioStop
from wyoming.event import Event
from wyoming.info import Attribution, Describe, Info, WakeModel, WakeProgram
from wyoming.server import AsyncEventHandler, AsyncServer
from wyoming.wake import Detect, Detection, NotDetected

LOG = logging.getLogger("marina_wake")

RATE = 16000
FRAME_MS = 30
FRAME_BYTES = RATE * 2 * FRAME_MS // 1000
# A burst ends after this much quiet, and is cut at this length.
END_SILENCE_MS = 450
MAX_BURST_MS = 4000
MIN_BURST_MS = 250

# Her name, and the ways Whisper tends to spell it when it mishears.
SHOW_HEARD = False
# marina, marana, marena, merina, mareena, marinna, mariner; not "marine" or "Maria".
# Her name and the ways Whisper mishears it: Marina, Marana, Merina, Moreena, Murina, Mari-na,
# Mary Na, Marinah, Mariner, Marino, Ma rina, Mreena... but not marine, Maria, Mary, Marie,
# Maureen, Marianne, Marion, Corina, Lorena, marinade or mariners.
NAME = re.compile(
    r"\b(?:"
    r"m[aeiouy]h?[\s'-]?r+[aeiouy]+[\s'-]?n+(?:a+h?|er|ah)"
    r"|m[ae]r+[iey]+[\s-]?nn?[ao]"
    r"|ma\s+r[ie]+n[ae]r?|mr[ie]+n+a"
    r")\b",
    re.IGNORECASE,
)
PROMPT = "Marina."

ATTRIBUTION = Attribution(name="Marina", url="https://github.com/skep13/marina")
MODEL_NAME = "marina"


def heard_name(text: str) -> bool:
    return bool(NAME.search(text or ""))


def command_after_name(text: str) -> str:
    """What was said after her name in the same burst, if it's a command."""
    m = NAME.search(text or "")
    rest = (text[m.end():] if m else "").strip(" ,.!?-–—")
    return rest if len(rest.split()) >= 2 else ""


# White light HA's own sentences don't know ("warm white" etc.), done here
# directly so it never has to wait for Marina.
WHITES = [  # longest phrases first
    ("daylight white", 5500), ("daylight", 5500), ("soft white", 2700),
    ("warm white", 2700), ("cool white", 4500), ("cold white", 5000),
    ("bright white", 4000), ("neutral white", 4000), ("natural white", 4000),
    ("candle light", 2200), ("candlelight", 2200), ("warm", 2700),
    ("cool", 4500), ("white", 4000),
]
LIGHTS = [  # what was said -> which lights
    (re.compile(r"\b(?:lamp|bulb|wiz)\b", re.I), ["light.lamp"]),
    (re.compile(r"\b(?:rgb|led|leds|strip|govee)\b", re.I), ["light.led_strip"]),
    (re.compile(r"\b(?:lights|both)\b", re.I), ["light.lamp", "light.led_strip"]),
]


def white_request(text):
    """(lights, kelvin) for "make the lamp warm white" and the like, else None."""
    t = (text or "").lower()
    if not re.search(r"\b(?:make|set|turn|change|switch|put|go)\b|\bto\b", t):
        return None
    kelvin = next((k for phrase, k in WHITES if re.search(r"\b" + phrase + r"\b", t)), None)
    if kelvin is None:
        return None
    lights = next((ids for rx, ids in LIGHTS if rx.search(t)), None)
    return (lights, kelvin) if lights else None


class HomeAssistant:
    """Hands a command straight to Home Assistant and speaks the answer here."""

    def __init__(self, url: str, token_file: str, satellite: str, agent: str):
        self.url = url.rstrip("/")
        self.token = Path(token_file).read_text().strip()
        self.satellite = satellite
        self.agent = agent
        self.device_id = None

    def _call(self, method, path, body=None, timeout=120):
        req = urllib.request.Request(
            self.url + path, method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Authorization": f"Bearer {self.token}", "content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b"null")

    def _ask(self, text, agent, timeout=60):
        body = {"text": text, "language": "en", "agent_id": agent}
        if self.device_id:
            body["device_id"] = self.device_id   # so "the lights" means this room's
        resp = self._call("POST", "/api/conversation/process", body, timeout=timeout).get("response") or {}
        said = ((resp.get("speech") or {}).get("plain") or {}).get("speech") or ""
        return resp.get("response_type"), said

    def handle(self, text):
        if self.device_id is None:
            try:
                tpl = {"template": "{{ device_id('%s') }}" % self.satellite}
                req = urllib.request.Request(
                    self.url + "/api/template", method="POST", data=json.dumps(tpl).encode(),
                    headers={"Authorization": f"Bearer {self.token}", "content-type": "application/json"})
                with urllib.request.urlopen(req, timeout=10) as r:
                    self.device_id = r.read().decode().strip() or ""
            except Exception:
                self.device_id = ""
        white = white_request(text)
        if white:
            lights, kelvin = white
            self._call("POST", "/api/services/light/turn_on",
                       {"entity_id": lights, "color_temp_kelvin": kelvin}, timeout=15)
            self._say("Done.")
            return
        kind, said = self._ask(text, "conversation.home_assistant", timeout=15)
        if kind == "error":
            # Not a device command HA knows: ask Marina, but don't wait forever.
            self._say("One sec.")
            try:
                kind, said = self._ask(text, self.agent, timeout=60)
            except Exception as e:
                LOG.warning("Marina did not answer: %s", e)
                said = "Sorry, I couldn't get an answer just now."
        if said:
            self._say(said)

    def _say(self, words):
        self._call("POST", "/api/services/assist_satellite/announce",
                   {"entity_id": self.satellite, "message": words, "preannounce": False}, timeout=60)

    def handle_safely(self, text):
        try:
            self.handle(text)
        except Exception as e:  # never let one command take the ears down
            LOG.warning("command failed: %s", e)


class Ears:
    """Shared by every connection: one Whisper model, one transcription at a time."""

    def __init__(self, model: str, threads: int):
        self.model = WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=threads)
        self.lock = asyncio.Lock()

    async def heard(self, pcm: bytes) -> str:
        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        async with self.lock:
            text = await asyncio.get_running_loop().run_in_executor(None, self._transcribe, audio)
        if SHOW_HEARD:
            level = float(np.sqrt(np.mean(audio ** 2))) if audio.size else 0.0
            LOG.info("heard %r (level %.3f)", text.strip(), level)
        return text

    def _transcribe(self, audio: np.ndarray) -> str:
        segments, _ = self.model.transcribe(audio, language="en", beam_size=1, initial_prompt=PROMPT, condition_on_previous_text=False, vad_filter=False)
        return " ".join(s.text for s in segments)


class Handler(AsyncEventHandler):
    def __init__(self, ears: Ears, vad_level: int, ha, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.ears = ears
        self.ha = ha
        self.vad = webrtcvad.Vad(vad_level)
        self.convert = AudioChunkConverter(rate=RATE, width=2, channels=1)
        self.pending = b""
        self.burst = bytearray()
        self.quiet_ms = 0
        self.checking = False

    async def handle_event(self, event: Event) -> bool:
        if Describe.is_type(event.type):
            await self.write_event(
                Info(
                    wake=[
                        WakeProgram(
                            name="marina-whisper",
                            description="Wakes on her name, heard with a local Whisper",
                            attribution=ATTRIBUTION,
                            installed=True,
                            version="1",
                            models=[WakeModel(name=MODEL_NAME, description="Marina", phrase="Marina", attribution=ATTRIBUTION, installed=True, languages=["en"], version="1")],
                        )
                    ]
                ).event()
            )
            return True
        if Detect.is_type(event.type) or AudioStart.is_type(event.type):
            self._reset()
            return True
        if AudioStop.is_type(event.type):
            await self.write_event(NotDetected().event())
            self._reset()
            return True
        if AudioChunk.is_type(event.type):
            chunk = self.convert.convert(AudioChunk.from_event(event))
            self.pending += chunk.audio
            while len(self.pending) >= FRAME_BYTES:
                frame, self.pending = self.pending[:FRAME_BYTES], self.pending[FRAME_BYTES:]
                await self._frame(frame)
        return True

    def _reset(self) -> None:
        self.pending = b""
        self.burst.clear()
        self.quiet_ms = 0

    async def _frame(self, frame: bytes) -> None:
        speech = self.vad.is_speech(frame, RATE)
        if speech:
            self.burst.extend(frame)
            self.quiet_ms = 0
        elif self.burst:
            self.burst.extend(frame)
            self.quiet_ms += FRAME_MS
        burst_ms = len(self.burst) * 1000 // (RATE * 2)
        if self.burst and (self.quiet_ms >= END_SILENCE_MS or burst_ms >= MAX_BURST_MS):
            pcm = bytes(self.burst)
            self._reset()
            if burst_ms >= MIN_BURST_MS and not self.checking:
                # Check in the background so the stream keeps flowing.
                asyncio.create_task(self._check(pcm))

    async def _check(self, pcm: bytes) -> None:
        self.checking = True
        try:
            text = await self.ears.heard(pcm)
            if heard_name(text):
                command = command_after_name(text) if self.ha else ""
                if command:
                    # Said in one breath: the satellite would miss it, so
                    # Home Assistant gets the words directly.
                    # Handled on the side: she keeps listening while it runs,
                    # even if Marina takes a while to answer.
                    LOG.info("heard her name with a command")
                    asyncio.get_running_loop().run_in_executor(None, self.ha.handle_safely, command)
                else:
                    LOG.info("heard her name")
                    await self.write_event(Detection(name=MODEL_NAME).event())
        except Exception as e:  # a failed check must not stop listening
            LOG.warning("check failed: %s", e)
        finally:
            self.checking = False


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--uri", default="tcp://127.0.0.1:10400")
    parser.add_argument("--model", default="base.en", help="faster-whisper model name or folder")
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--vad", type=int, default=2, choices=[0, 1, 2, 3], help="how strict speech detection is")
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--show-heard", action="store_true",
                        help="log what each burst was heard as: for testing only, it writes down the room")
    parser.add_argument("--ha-url", help="Home Assistant, for commands said in the same breath as her name")
    parser.add_argument("--ha-token-file", default="/etc/marina-wake/ha-token")
    parser.add_argument("--ha-satellite", default="assist_satellite.lab2", help="where to speak the answer")
    parser.add_argument("--ha-agent", default="conversation.marina", help="who answers what HA's own agent can't")
    args = parser.parse_args()
    global SHOW_HEARD
    SHOW_HEARD = args.show_heard
    ha = (HomeAssistant(args.ha_url, args.ha_token_file, args.ha_satellite, args.ha_agent)
          if args.ha_url else None)
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO)
    ears = Ears(args.model, args.threads)
    LOG.info("ready on %s", args.uri)
    await AsyncServer.from_uri(args.uri).run(partial(Handler, ears, args.vad, ha))


if __name__ == "__main__":
    asyncio.run(main())
