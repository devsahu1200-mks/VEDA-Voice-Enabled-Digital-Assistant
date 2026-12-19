"""Brain #1: Google Gemini (has a free tier)."""

from .base import Brain, BrainError


class GeminiBrain(Brain):
    label = "Google Gemini (free tier)"

    def __init__(self, settings, tools, system_prompt):
        super().__init__(settings, tools, system_prompt)
        key = settings.gemini_key()
        if not key:
            raise BrainError("I don't have a Gemini API key yet. Paste one in Model Lab and press Save.")
        from google import genai
        from google.genai import types

        self._types = types
        # Keep the client on self: if it is garbage collected, the connection closes and every request fails.
        self._client = genai.Client(
            api_key=key, http_options=types.HttpOptions(timeout=int(settings.timeout_seconds * 1000))
        )
        self._config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            tools=tools,  # the SDK builds the tool schemas from the functions and runs them for us
            automatic_function_calling=types.AutomaticFunctionCallingConfig(maximum_remote_calls=6),
        )
        self._chat = self._client.chats.create(model=settings.gemini_model, config=self._config)

    def think(self, user_text: str) -> str:
        response = self._chat.send_message(user_text)
        return (response.text or "").strip() or "Done."

    def reset(self) -> None:
        self._chat = self._client.chats.create(model=self.settings.gemini_model, config=self._config)

    def ping(self) -> str:
        reply = self._client.models.generate_content(
            model=self.settings.gemini_model, contents="Reply with the single word OK."
        )
        return f"Connected. {self.settings.gemini_model} replied: {(reply.text or '').strip()[:40]}"
