"""
Brain #3: YOUR OWN MODEL (future scope). This file is the place to plug it in.

There are two ways to use a model you build yourself:

  A) Easiest: serve it with Ollama / llama.cpp / LM Studio / vLLM, then in Veda's Model Lab choose
     "Local / custom model" and enter its address. You don't need to edit any code.

  B) Fully custom: implement MyModelBrain below and choose "My own model" in Model Lab.

Roadmap for building your own assistant model:

  1. Collect data      Turn on "Save my conversations" in Model Lab. Veda writes your commands and its replies
                       to ~/.veda/conversations.jsonl. Clean it, and add examples of the tools you want it to call.
  2. Pick a base       Start from a small open model (for example Llama, Qwen or Gemma, 1B to 8B parameters).
  3. Fine-tune         Use LoRA / QLoRA (Hugging Face transformers + peft + trl) on a GPU, e.g. Google Colab.
  4. Export and serve  Convert to GGUF and run it with Ollama, or serve it with vLLM.
  5. Connect           Option A above. Compare it against Gemini on the same commands.

The contract is small: think(text) -> str. Use self.tools (plain Python functions) to act on the computer,
and self.system_prompt for the assistant's instructions.
"""

from .base import Brain, BrainError


class MyModelBrain(Brain):
    label = "My own model (future scope)"

    def __init__(self, settings, tools, system_prompt):
        super().__init__(settings, tools, system_prompt)
        # Load your model here once, for example with Hugging Face transformers:
        #
        #   from transformers import AutoModelForCausalLM, AutoTokenizer
        #   self.tokenizer = AutoTokenizer.from_pretrained("path/to/your-model")
        #   self.model = AutoModelForCausalLM.from_pretrained("path/to/your-model")

    def think(self, user_text: str) -> str:
        # 1. Build the prompt from self.system_prompt + user_text.
        # 2. Run your model (generate text).
        # 3. If it asks for a tool, find it in self.tools by __name__, call it, and feed the result back.
        # 4. Return the final short reply.
        raise BrainError("My own model isn't built yet. See veda_core/brains/my_model_brain.py to add it.")

    def ping(self) -> str:
        raise BrainError("My own model isn't built yet. See veda_core/brains/my_model_brain.py to add it.")
