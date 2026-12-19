"""
The controller. It listens, thinks, acts and speaks, and tells the UI what is happening through an event queue.

Events put on `events` are (kind, text) pairs:
  status    idle | loading | listening | thinking | speaking | waiting
  user      what the user said or typed
  veda      Veda's reply
  error     something went wrong (shown in red)
  tool      a tool Veda just ran
  heard     speech Veda heard but ignored (no wake word)
  confirm / confirm_done   show or hide the yes/no question
  listening on | off       the microphone loop started or stopped
  lab / lab_error          result of the Model Lab "Test connection" button
"""

import datetime
import difflib
import json
import queue
import re
import threading
import time

from . import tools
from .brains import BrainError, make_brain
from .settings import CONVERSATION_LOG, DATA_DIR, Settings
from .voice import Voice

ACTIVE_WINDOW_SECONDS = 20  # after a command you can keep talking without repeating the wake word
YES = re.compile(r"\b(yes|yeah|yep|sure|go ahead|do it|confirm|okay|ok|proceed)\b", re.I)
GOODBYE = re.compile(r"(goodbye|good bye|stop listening)[.!]*", re.I)


def build_system_prompt() -> str:
    return f"""You are Veda, a small voice assistant running on the user's own computer.
The user speaks to you through a microphone (or types) and you answer out loud.
- Do only what the user asks. Never take actions on your own.
- Use the tools for anything involving the computer. Use web_search for current or unknown facts.
- Reply in one to three short, natural spoken sentences. No markdown, bullet points, or emoji.
- If a tool result says the user declined or something failed, say so plainly.
- If a request is unclear, ask one short question.
Current date and time: {datetime.datetime.now():%A %d %B %Y, %I:%M %p}."""


# ----------------------------------------------------------------------------
# Wake word. Speech recognition often mishears the name, so we accept close spellings.
# ----------------------------------------------------------------------------

def wake_aliases(word: str) -> set:
    if word == "veda":
        return {"veda", "vida", "vita", "vito", "vader", "beda", "veeda", "vedah", "vedha", "weda", "veder"}
    return {word}


def strip_wake_word(text: str, word: str = "veda"):
    """Return (heard_wake_word, remaining_command)."""
    aliases = wake_aliases(word)

    def is_wake(token: str) -> bool:
        return token in aliases or difflib.SequenceMatcher(None, token, word).ratio() >= 0.75

    tokens = list(re.finditer(r"[\w']+", text))
    for i, t in enumerate(tokens):
        span_end = None
        if is_wake(t.group().lower()):
            span_end = t.end()
        elif i + 1 < len(tokens) and is_wake((t.group() + tokens[i + 1].group()).lower()):
            span_end = tokens[i + 1].end()  # e.g. "Be Da"
        if span_end is not None:
            before = re.sub(r"^\s*(?:hey|hi|hello|ok|okay)\b[\s,]*", "", text[:t.start()], flags=re.I)
            command = re.sub(r"\s+", " ", before + " " + text[span_end:])
            return True, command.strip(" ,.!?-")
    return False, text


def friendly_error(e: Exception) -> str:
    s = str(e).lower()
    if "429" in s or "quota" in s or "resource_exhausted" in s:
        return "I've hit the usage limit for now. Please wait a minute and try again."
    if "timed out" in s or "timeout" in s:
        return "The model took too long to answer. Please try again."
    if "api key" in s or "401" in s or "403" in s or "permission" in s:
        return "My API key was rejected. Please check it in Model Lab."
    return "Something went wrong. The details are in the log."


# ----------------------------------------------------------------------------

class Assistant:
    def __init__(self, settings: Settings, events: "queue.Queue"):
        self.settings = settings
        self.events = events
        self.voice = Voice(settings)
        self.brain = None  # built on the first command, so a missing key shows up as a message, not a crash

        self.listening = False
        self.status_name = "idle"
        self._cmd_q = queue.Queue()
        self._stop = threading.Event()  # stops the microphone loop
        self._gate = threading.Event()  # set = microphone may record; cleared while Veda is busy or speaking
        self._gate.set()
        self._confirm = None  # {"event": Event, "answer": bool} while waiting for yes/no
        self._last_active = 0.0

        tools.set_hooks(confirm=self._ask_confirm, log=lambda m: self._emit("tool", m))
        threading.Thread(target=self._worker_loop, daemon=True).start()

    # -- plumbing ------------------------------------------------------------------------------

    def _emit(self, kind: str, text: str = ""):
        self.events.put((kind, text))

    def _status(self, name: str):
        self.status_name = name
        self._emit("status", name)

    def apply_settings(self):
        """Call after changing settings: the brain is rebuilt on the next command."""
        self.brain = None

    # -- public actions (called from the UI) ------------------------------------------------------

    def submit_text(self, text: str):
        text = text.strip()
        if text:
            self._cmd_q.put(("command", text))

    def start_listening(self):
        if self.listening:
            return
        self.listening = True
        self._stop.clear()
        self._emit("listening", "on")
        threading.Thread(target=self._listen_loop, daemon=True).start()

    def stop_listening(self):
        self.listening = False
        self._stop.set()
        self._emit("listening", "off")
        if self._confirm is None:
            self._status("idle")

    def answer_confirm(self, yes: bool):
        waiter = self._confirm
        if waiter is not None:
            waiter["answer"] = bool(yes)
            waiter["event"].set()

    def test_brain(self):
        """Check the chosen brain works (Model Lab 'Test connection' button)."""
        def run():
            try:
                brain = make_brain(self.settings, tools.ALL_TOOLS, build_system_prompt())
                self._emit("lab", brain.ping())
            except BrainError as e:
                self._emit("lab_error", str(e))
            except Exception as e:
                self._emit("lab_error", f"{type(e).__name__}: {e}")

        threading.Thread(target=run, daemon=True).start()

    def shutdown(self):
        self._stop.set()
        self._cmd_q.put(None)

    # -- worker thread: runs commands one at a time ---------------------------------------------

    def _worker_loop(self):
        tools.init_com()
        while True:
            item = self._cmd_q.get()
            if item is None:
                return
            kind, text = item
            self._gate.clear()
            try:
                if kind == "say":
                    self._emit("veda", text)
                    self._speak(text)
                else:
                    self._run_command(text)
            finally:
                self._last_active = time.time()
                self._status("listening" if self.listening else "idle")
                self._gate.set()

    def _run_command(self, text: str):
        self._emit("user", text)
        self._status("thinking")
        kind = "veda"
        try:
            if self.brain is None:
                self.brain = make_brain(self.settings, tools.ALL_TOOLS, build_system_prompt())
            reply = self.brain.think(text)
        except BrainError as e:
            reply, kind = str(e), "error"
        except Exception as e:
            self._emit("error", f"{type(e).__name__}: {e}")
            reply, kind = friendly_error(e), "veda"
            if "429" not in str(e):
                self.brain = None  # rebuild a fresh connection next time
        self._emit(kind, reply)
        if kind == "veda":
            self._log_conversation(text, reply)
        self._speak(reply)

    def _speak(self, text: str):
        if self.settings.speak_replies:
            self._status("speaking")
            self.voice.speak(text)

    def _log_conversation(self, user: str, reply: str):
        """Optional: keep your chats as training data for a model of your own (see Model Lab)."""
        if not self.settings.log_conversations:
            return
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            row = {"time": datetime.datetime.now().isoformat(timespec="seconds"), "user": user, "assistant": reply}
            with open(CONVERSATION_LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        except OSError:
            pass

    # -- yes/no questions, asked from inside a tool (runs on the worker thread) --------------------

    def _ask_confirm(self, question: str) -> bool:
        waiter = {"event": threading.Event(), "answer": False}
        self._confirm = waiter
        self._emit("confirm", question)
        self._speak(question)
        self._status("waiting")
        if self.listening:
            self._gate.set()  # let the microphone hear "yes" or "no"
        waiter["event"].wait(timeout=60)  # or the Yes / No buttons in the window
        self._confirm = None
        self._gate.clear()
        self._emit("confirm_done", "")
        self._status("thinking")
        return waiter["answer"]

    # -- microphone thread ----------------------------------------------------------------------

    def _listen_loop(self):
        try:
            self._status("loading")
            self.voice.load_whisper()
            self.voice.calibrate()
        except Exception as e:
            self._emit("error", f"Microphone or speech setup failed: {type(e).__name__}: {e}")
            self.stop_listening()
            return
        self._status("listening")

        def should_stop():
            return self._stop.is_set() or not self._gate.is_set()

        while not self._stop.is_set():
            if not self._gate.wait(timeout=0.2):
                continue
            try:
                audio = self.voice.record(should_stop)
                if audio is None:
                    continue
                text = self.voice.transcribe(audio)
            except Exception as e:
                self._emit("error", f"Listening failed: {type(e).__name__}: {e}")
                self.stop_listening()
                return
            if text:
                self._handle_speech(text)

    def _handle_speech(self, text: str):
        if self._confirm is not None:  # we were waiting for yes / no
            self._emit("heard", text)
            self.answer_confirm(bool(YES.search(text)))
            return

        heard_wake, command = strip_wake_word(text, self.settings.wake_word)
        active = time.time() - self._last_active <= ACTIVE_WINDOW_SECONDS
        if self.settings.require_wake and not heard_wake and not active:
            self._emit("heard", f"(ignored, no wake word) {text}")
            return
        if not heard_wake:
            command = text

        if not command:
            self._cmd_q.put(("say", "Yes?"))
        elif GOODBYE.fullmatch(command.strip()):
            self._cmd_q.put(("say", "Goodbye."))
            self.stop_listening()
        else:
            self._cmd_q.put(("command", command))
