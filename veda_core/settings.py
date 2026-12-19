"""User settings, saved as JSON in ~/.veda/settings.json (plain text on your own PC)."""

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

DATA_DIR = Path.home() / ".veda"
SETTINGS_FILE = DATA_DIR / "settings.json"
CONVERSATION_LOG = DATA_DIR / "conversations.jsonl"


@dataclass
class Settings:
    # Which brain answers you: "gemini" | "openai_compat" | "my_model"  (see veda_core/brains)
    provider: str = "gemini"

    # Google Gemini (free tier)
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_api_key: str = ""

    # Local or custom model through an OpenAI-compatible server (Ollama, LM Studio, vLLM, your own server)
    custom_base_url: str = "http://localhost:11434/v1"
    custom_model: str = "llama3.2"
    custom_api_key: str = ""

    # Voice
    wake_word: str = "veda"
    require_wake: bool = True
    whisper_model: str = "base.en"
    speak_replies: bool = True
    speech_rate: int = 175

    # General
    timeout_seconds: int = 30
    log_conversations: bool = False  # saves your chats as future training data for your own model

    @classmethod
    def load(cls) -> "Settings":
        s = cls()
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            for f in fields(cls):
                if f.name in data and isinstance(data[f.name], type(getattr(s, f.name))):
                    setattr(s, f.name, data[f.name])
        except (OSError, ValueError):
            pass
        return s

    def save(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")

    def gemini_key(self) -> str:
        return self.gemini_api_key.strip() or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
