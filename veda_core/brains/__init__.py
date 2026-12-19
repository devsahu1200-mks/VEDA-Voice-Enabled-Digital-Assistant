"""Registry of brains. To add a new one: write a class that follows Brain, then add it to PROVIDERS."""

from .base import Brain, BrainError
from .gemini_brain import GeminiBrain
from .my_model_brain import MyModelBrain
from .openai_compat_brain import OpenAICompatBrain

PROVIDERS = {
    "gemini": GeminiBrain,
    "openai_compat": OpenAICompatBrain,
    "my_model": MyModelBrain,
}


def make_brain(settings, tools, system_prompt) -> Brain:
    cls = PROVIDERS.get(settings.provider)
    if cls is None:
        raise BrainError(f"Unknown brain '{settings.provider}'.")
    return cls(settings, tools, system_prompt)


__all__ = ["Brain", "BrainError", "PROVIDERS", "make_brain"]
