# Veda - desktop voice assistant

A dark, Jarvis-style window with an animated orb. It listens on your mic (or takes typed commands), operates your PC,
answers questions and searches the web. The "brain" is swappable: Gemini today, a local model or your own model later.

```
mic -> speech-to-text (offline) -> BRAIN (Gemini / local / your own) -> tools + web search -> voice reply
                                          ^ chosen in the Model Lab page
```

## Run it (Windows)

1. Open a terminal in this folder and activate your virtual environment: `C:\venvs\veda\Scripts\activate`
2. `pip install -r requirements.txt` (new packages: customtkinter, requests)
3. `python run_veda.py`  (or double-click `start_veda.bat` after editing the venv path inside it if yours differs)
4. In the window: **Model Lab** -> paste your Gemini API key -> **Save and apply** -> **Test connection**
5. **Assistant** page: type a command, or press **Start listening** and say "Veda, open the documents".

The first time you press Start listening, the speech model (about 150 MB) downloads once.

## The pages

- **Assistant** - the orb (cyan = listening, purple = thinking, green = speaking, amber = waiting for your yes/no),
  the conversation log, a text box and the mic button. Risky actions show a Yes / No banner (you can also say it).
- **Model Lab** - pick the brain and its settings, test the connection, and see the roadmap for building your own model.
- **Settings** - wake word, speech model size, voice speed, speak replies on or off.

## Project layout

```
run_veda.py                 starts the app
veda_core/
  assistant.py              controller: listen -> think -> act -> speak
  tools.py                  abilities (open apps/folders, organise files, volume, screenshot, web search...)
  voice.py                  microphone, speech-to-text, text-to-speech
  settings.py               saved in ~/.veda/settings.json
  brains/
    base.py                 the Brain contract: think(text) -> reply
    gemini_brain.py         Google Gemini (free tier)
    openai_compat_brain.py  Ollama / LM Studio / vLLM / your own server
    my_model_brain.py       <- PLUG IN YOUR OWN MODEL HERE (future scope)
  ui/app.py                 the window
```

## Using a local model (no key, works offline)

1. Install Ollama (ollama.com) and run: `ollama run llama3.2`
2. Model Lab -> choose **Local / custom model** -> address `http://localhost:11434/v1`, model `llama3.2`
3. Save and apply, then Test connection.

Small models are less reliable at calling tools than Gemini. Veda falls back to plain chat if the model can't use tools.

## Building your own model later

1. Turn on **Save my conversations** in Model Lab (writes `~/.veda/conversations.jsonl`, on your PC only).
2. Fine-tune a small open model (Llama / Qwen / Gemma) with LoRA on that data.
3. Serve it with Ollama or LM Studio and select **Local / custom model**.
4. Or write fully custom code in `veda_core/brains/my_model_brain.py` and select **My own model**.

## Adding an ability

Write a function in `veda_core/tools.py` with type hints and a docstring, and add it to `ALL_TOOLS`.
Every brain sees it automatically.

## Safety built in

- Only touches Downloads, Desktop, Documents and Pictures (including OneDrive-redirected ones).
- Never deletes or overwrites files. Organising only moves files and keeps an undo log.
- Asks for confirmation before organising, closing apps, and lock/shutdown/restart.
- Your API key is stored as plain text in `~/.veda/settings.json` on your PC. Don't share that file.
  (The `GEMINI_API_KEY` environment variable also works.)

## Troubleshooting

- `No module named 'customtkinter'` or `'google'`: the virtual environment isn't active, or step 2 was skipped.
- `No module named 'tkinter'`: reinstall Python with tcl/tk included.
- It mishears the wake word: use the **small.en** speech model in Settings, or change the wake word.
- Hits a 429 or quota message: the free limit is used up for now. Wait a minute, or try another Gemini model name.
