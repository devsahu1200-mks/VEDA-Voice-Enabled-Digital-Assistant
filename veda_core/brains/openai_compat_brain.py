"""
Brain #2: any model served through an OpenAI-compatible API.

That includes Ollama (http://localhost:11434/v1), LM Studio (http://localhost:1234/v1), vLLM, llama.cpp's server,
and the model you train yourself in the future: serve it with one of those and point Veda at its address in Model Lab.
"""

import json

from .base import Brain, BrainError
from .schema import tool_schema


class OpenAICompatBrain(Brain):
    label = "Local / custom model (Ollama, LM Studio, your own server)"

    def __init__(self, settings, tools, system_prompt):
        super().__init__(settings, tools, system_prompt)
        self._by_name = {t.__name__: t for t in tools}
        self._schemas = [tool_schema(t) for t in tools]
        self._use_tools = True  # switched off automatically if the model doesn't support tool calling
        self._history = []

    # -- HTTP --------------------------------------------------------------------------------------

    def _post(self, path: str, payload: dict) -> dict:
        import requests

        url = self.settings.custom_base_url.rstrip("/") + path
        headers = {"Content-Type": "application/json"}
        if self.settings.custom_api_key:
            headers["Authorization"] = f"Bearer {self.settings.custom_api_key}"
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=self.settings.timeout_seconds * 4)
        except requests.exceptions.ConnectionError:
            raise BrainError(f"I can't reach the model server at {self.settings.custom_base_url}. "
                             "Is Ollama (or your server) running?")
        except requests.exceptions.Timeout:
            raise BrainError("The model took too long to answer.")
        if r.status_code >= 400:
            raise BrainError(f"The model server returned an error ({r.status_code}): {r.text[:200]}")
        return r.json()

    def _chat(self, messages: list) -> dict:
        payload = {"model": self.settings.custom_model, "messages": messages, "temperature": 0.3}
        if self._use_tools:
            payload["tools"] = self._schemas
        try:
            return self._post("/chat/completions", payload)
        except BrainError as e:
            if self._use_tools and "400" in str(e):
                self._use_tools = False  # small models often can't call tools: fall back to plain chat
                payload.pop("tools", None)
                return self._post("/chat/completions", payload)
            raise

    # -- Brain interface ----------------------------------------------------------------------------

    def think(self, user_text: str) -> str:
        user_msg = {"role": "user", "content": user_text}
        messages = [{"role": "system", "content": self.system_prompt}] + self._history + [user_msg]

        for _ in range(6):  # safety cap on tool rounds
            message = self._chat(messages)["choices"][0]["message"]
            calls = message.get("tool_calls")
            if not calls:
                reply = (message.get("content") or "").strip() or "Done."
                self._history = (self._history + [user_msg, {"role": "assistant", "content": reply}])[-12:]
                return reply

            messages.append({"role": "assistant", "content": message.get("content") or "", "tool_calls": calls})
            for call in calls:
                fn = self._by_name.get(call["function"]["name"])
                try:
                    args = json.loads(call["function"].get("arguments") or "{}")
                except ValueError:
                    args = {}
                result = fn(**args) if fn else f"Unknown tool {call['function']['name']}."
                messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": str(result)})
        return "Sorry, that took too many steps. Could you try again?"

    def reset(self) -> None:
        self._history = []

    def ping(self) -> str:
        import requests

        url = self.settings.custom_base_url.rstrip("/") + "/models"
        try:
            r = requests.get(url, timeout=8)
            names = [m.get("id", "?") for m in r.json().get("data", [])][:5]
            return f"Connected to the server. Models it offers: {', '.join(names) or 'none listed'}."
        except requests.exceptions.ConnectionError:
            raise BrainError(f"Can't reach {self.settings.custom_base_url}. Is the server running?")
        except Exception as e:
            raise BrainError(f"The server answered, but not in the expected format: {e}")
