"""The contract every brain follows. Veda only talks to this interface, so brains can be swapped freely."""

from abc import ABC, abstractmethod


class BrainError(Exception):
    """A problem with the brain that the user can understand (missing key, server not running...)."""


class Brain(ABC):
    #: Name shown in the Model Lab dropdown.
    label = "Base brain"

    def __init__(self, settings, tools, system_prompt: str):
        self.settings = settings
        self.tools = tools  # list of Python functions Veda can run (see veda_core/tools.py)
        self.system_prompt = system_prompt

    @abstractmethod
    def think(self, user_text: str) -> str:
        """Take what the user said, use tools if needed, and return a short reply to speak aloud."""

    def reset(self) -> None:
        """Forget the conversation so far."""

    def ping(self) -> str:
        """Used by the 'Test connection' button. Return a short human-readable result or raise BrainError."""
        return "No test available for this brain."
