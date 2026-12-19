"""Veda's desktop window, built with customtkinter."""

import math
import os
import queue
import subprocess
import sys
import time
import tkinter as tk

import customtkinter as ctk

from ..assistant import Assistant
from ..brains import PROVIDERS
from ..settings import CONVERSATION_LOG, DATA_DIR, Settings

ctk.set_appearance_mode("dark")

BG = "#0a0e14"
PANEL = "#111823"
PANEL2 = "#18222f"
ACCENT = "#19d3ff"
ACCENT2 = "#8b6cff"
OK = "#2ee6a6"
WARN = "#ffb84d"
ERR = "#ff6b6b"
TEXT = "#dbe7f3"
MUTED = "#6f8196"
FONT = "Segoe UI"

STATUS_TEXT = {
    "idle": "Idle",
    "loading": "Loading speech model...",
    "listening": "Listening",
    "thinking": "Thinking",
    "speaking": "Speaking",
    "waiting": "Waiting for your answer",
}
STATUS_COLOR = {
    "idle": MUTED, "loading": WARN, "listening": ACCENT, "thinking": ACCENT2, "speaking": OK, "waiting": WARN,
}

ROADMAP = [
    ("Collect data", "Turn on 'Save my conversations' below. Your commands and Veda's replies are kept on this PC."),
    ("Pick a small base model", "For example Llama, Qwen or Gemma (1B to 8B parameters). Small enough for one GPU."),
    ("Fine-tune it", "Train with LoRA on your data, for instance on Google Colab, so it learns your commands and tools."),
    ("Export and serve", "Convert it to GGUF and run it with Ollama or LM Studio. It then has a local address."),
    ("Connect it here", "Choose 'Local / custom model' above and enter that address. No code changes needed."),
]


def _blend(c1: str, c2: str, f: float) -> str:
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(x * f + y * (1 - f)) for x, y in zip(a, b))


class VedaApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Veda")
        self.geometry("1100x740")
        self.minsize(940, 640)
        self.configure(fg_color=BG)

        self.settings = Settings.load()
        self.events = queue.Queue()
        self.assistant = Assistant(self.settings, self.events)
        self.status = "idle"
        self.label_to_key = {cls.label: key for key, cls in PROVIDERS.items()}
        self.key_to_label = {key: cls.label for key, cls in PROVIDERS.items()}

        self._build_sidebar()
        self.content = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        self.content.pack(side="left", fill="both", expand=True)
        self.pages = {
            "assistant": self._build_assistant_page(),
            "lab": self._build_lab_page(),
            "settings": self._build_settings_page(),
        }
        self.show_page("assistant")
        self._welcome()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(50, self._poll)
        self.after(33, self._animate)

    # ------------------------------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------------------------------

    def _build_sidebar(self):
        bar = ctk.CTkFrame(self, width=220, corner_radius=0, fg_color=PANEL)
        bar.pack(side="left", fill="y")
        bar.pack_propagate(False)
        ctk.CTkLabel(bar, text="VEDA", font=(FONT, 32, "bold"), text_color=ACCENT).pack(pady=(32, 0))
        ctk.CTkLabel(bar, text="voice assistant", font=(FONT, 12), text_color=MUTED).pack(pady=(0, 30))

        self.nav = {}
        for key, label in (("assistant", "Assistant"), ("lab", "Model Lab"), ("settings", "Settings")):
            b = ctk.CTkButton(bar, text=label, anchor="w", height=42, corner_radius=8, fg_color="transparent",
                              hover_color=PANEL2, text_color=TEXT, font=(FONT, 15),
                              command=lambda k=key: self.show_page(k))
            b.pack(fill="x", padx=14, pady=3)
            self.nav[key] = b

        self.brain_label = ctk.CTkLabel(bar, text="", font=(FONT, 12), text_color=MUTED, wraplength=190,
                                        justify="left", anchor="w")
        self.brain_label.pack(side="bottom", anchor="w", padx=18, pady=20)
        self._update_brain_label()

    def show_page(self, key: str):
        for page in self.pages.values():
            page.pack_forget()
        self.pages[key].pack(fill="both", expand=True)
        for k, b in self.nav.items():
            b.configure(fg_color=PANEL2 if k == key else "transparent", text_color=ACCENT if k == key else TEXT)

    def _update_brain_label(self):
        name = self.key_to_label.get(self.settings.provider, self.settings.provider)
        self.brain_label.configure(text=f"Brain:\n{name}")

    # -- Assistant page -------------------------------------------------------------------------

    def _build_assistant_page(self):
        page = ctk.CTkFrame(self.content, fg_color=BG, corner_radius=0)

        self.status_label = ctk.CTkLabel(page, text="Idle", font=(FONT, 14, "bold"), text_color=MUTED)
        self.status_label.pack(pady=(18, 0))

        self.orb = tk.Canvas(page, width=240, height=240, bg=BG, highlightthickness=0)
        self.orb.pack()

        self.log = ctk.CTkTextbox(page, fg_color=PANEL, corner_radius=14, font=(FONT, 14), wrap="word",
                                  text_color=TEXT, border_width=0)
        self.log.pack(fill="both", expand=True, padx=24, pady=(4, 10))
        for tag, color in (("user_who", ACCENT), ("veda_who", ACCENT2), ("tool", MUTED), ("heard", MUTED),
                           ("error", ERR), ("note", WARN), ("text", TEXT)):
            self.log.tag_config(tag, foreground=color)
        self.log.configure(state="disabled")

        self.confirm_bar = ctk.CTkFrame(page, fg_color=PANEL2, corner_radius=12, border_width=1, border_color=WARN)
        self.confirm_label = ctk.CTkLabel(self.confirm_bar, text="", font=(FONT, 14), text_color=TEXT,
                                          wraplength=560, justify="left", anchor="w")
        self.confirm_label.pack(side="left", padx=16, pady=12, fill="x", expand=True)
        ctk.CTkButton(self.confirm_bar, text="No", width=70, fg_color=PANEL, hover_color="#223044",
                      command=lambda: self.assistant.answer_confirm(False)).pack(side="right", padx=(6, 14))
        ctk.CTkButton(self.confirm_bar, text="Yes", width=70, fg_color=OK, text_color="#04141c",
                      hover_color="#7af0c8", command=lambda: self.assistant.answer_confirm(True)
                      ).pack(side="right", padx=6)

        self.input_row = ctk.CTkFrame(page, fg_color="transparent")
        self.input_row.pack(fill="x", padx=24, pady=(0, 20))
        self.entry = ctk.CTkEntry(self.input_row, placeholder_text="Type a command, or press Start listening and say "
                                  "'Veda, ...'", height=44, corner_radius=22, fg_color=PANEL, border_color=PANEL2,
                                  text_color=TEXT, font=(FONT, 14))
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<Return>", lambda e: self._send())
        ctk.CTkButton(self.input_row, text="Send", width=80, height=44, corner_radius=22, fg_color=ACCENT,
                      text_color="#04141c", hover_color="#6be4ff", font=(FONT, 14, "bold"),
                      command=self._send).pack(side="left", padx=(10, 0))
        self.mic_btn = ctk.CTkButton(self.input_row, text="Start listening", width=150, height=44, corner_radius=22,
                                     fg_color=PANEL2, border_width=1, border_color=ACCENT, text_color=ACCENT,
                                     hover_color=PANEL, font=(FONT, 14, "bold"), command=self._toggle_mic)
        self.mic_btn.pack(side="left", padx=(10, 0))
        return page

    # -- helpers for the Model Lab and Settings pages ----------------------------------------------

    def _card(self, parent, title, subtitle=""):
        card = ctk.CTkFrame(parent, fg_color=PANEL, corner_radius=14)
        card.pack(fill="x", padx=24, pady=(0, 16))
        ctk.CTkLabel(card, text=title, font=(FONT, 18, "bold"), text_color=TEXT, anchor="w"
                     ).pack(fill="x", padx=20, pady=(18, 2))
        if subtitle:
            ctk.CTkLabel(card, text=subtitle, font=(FONT, 13), text_color=MUTED, anchor="w", justify="left",
                         wraplength=720).pack(fill="x", padx=20, pady=(0, 10))
        return card

    def _field(self, parent, label, value="", show=None):
        box = ctk.CTkFrame(parent, fg_color=PANEL)
        box.pack(fill="x", padx=20, pady=(0, 10))
        ctk.CTkLabel(box, text=label, font=(FONT, 12), text_color=MUTED, anchor="w").pack(fill="x")
        entry = ctk.CTkEntry(box, height=38, fg_color=PANEL2, border_color="#223044", text_color=TEXT,
                             font=(FONT, 13), show=show)
        entry.pack(fill="x")
        entry.insert(0, value)
        return entry

    # -- Model Lab page ------------------------------------------------------------------------

    def _build_lab_page(self):
        page = ctk.CTkScrollableFrame(self.content, fg_color=BG, corner_radius=0)
        ctk.CTkLabel(page, text="Model Lab", font=(FONT, 26, "bold"), text_color=TEXT, anchor="w"
                     ).pack(fill="x", padx=24, pady=(24, 0))
        ctk.CTkLabel(page, text="Choose the brain behind Veda, and plan the model you will build yourself.",
                     font=(FONT, 13), text_color=MUTED, anchor="w").pack(fill="x", padx=24, pady=(0, 18))
        s = self.settings

        # Active brain
        card = self._card(page, "Active brain", "Veda sends everything you say to this brain and speaks its reply.")
        row = ctk.CTkFrame(card, fg_color=PANEL)
        row.pack(fill="x", padx=20, pady=(0, 10))
        self.provider_menu = ctk.CTkOptionMenu(row, values=list(self.label_to_key), width=420, height=38,
                                               fg_color=PANEL2, button_color="#223044", text_color=TEXT,
                                               command=self._on_provider)
        self.provider_menu.set(self.key_to_label.get(s.provider, self.key_to_label["gemini"]))
        self.provider_menu.pack(side="left")

        self.brain_boxes = ctk.CTkFrame(card, fg_color=PANEL)
        self.brain_boxes.pack(fill="x")
        self.box_gemini = ctk.CTkFrame(self.brain_boxes, fg_color=PANEL)
        self.e_gemini_model = self._field(self.box_gemini, "Model", s.gemini_model)
        self.e_gemini_key = self._field(self.box_gemini, "API key (free at aistudio.google.com, Get API key)",
                                        s.gemini_api_key, show="*")
        self.box_custom = ctk.CTkFrame(self.brain_boxes, fg_color=PANEL)
        self.e_custom_url = self._field(self.box_custom, "Server address (Ollama default shown)", s.custom_base_url)
        self.e_custom_model = self._field(self.box_custom, "Model name", s.custom_model)
        self.e_custom_key = self._field(self.box_custom, "API key (leave empty for local servers)",
                                        s.custom_api_key, show="*")
        self.box_mine = ctk.CTkFrame(self.brain_boxes, fg_color=PANEL)
        ctk.CTkLabel(self.box_mine, text="Your own model plugs in here. Open veda_core/brains/my_model_brain.py and "
                     "implement the think() function. The file explains how.", font=(FONT, 13), text_color=WARN,
                     anchor="w", justify="left", wraplength=720).pack(fill="x", padx=20, pady=(0, 10))
        self._on_provider(self.provider_menu.get())

        btns = ctk.CTkFrame(card, fg_color=PANEL)
        btns.pack(fill="x", padx=20, pady=(4, 6))
        ctk.CTkButton(btns, text="Save and apply", width=140, height=38, fg_color=ACCENT, text_color="#04141c",
                      hover_color="#6be4ff", font=(FONT, 13, "bold"), command=self._save_lab).pack(side="left")
        ctk.CTkButton(btns, text="Test connection", width=140, height=38, fg_color=PANEL2, text_color=TEXT,
                      hover_color="#223044", command=self._test_brain).pack(side="left", padx=10)
        self.lab_result = ctk.CTkLabel(card, text="", font=(FONT, 13), text_color=MUTED, anchor="w",
                                       justify="left", wraplength=720)
        self.lab_result.pack(fill="x", padx=20, pady=(0, 18))

        # Future scope: own model
        card2 = self._card(page, "Build your own model (future scope)",
                           "A path from today's cloud brain to an assistant model that is fully yours.")
        for i, (title, desc) in enumerate(ROADMAP, 1):
            step = ctk.CTkFrame(card2, fg_color=PANEL)
            step.pack(fill="x", padx=20, pady=4)
            ctk.CTkLabel(step, text=str(i), width=30, height=30, corner_radius=15, fg_color=PANEL2,
                         text_color=ACCENT, font=(FONT, 13, "bold")).pack(side="left", anchor="n")
            col = ctk.CTkFrame(step, fg_color=PANEL)
            col.pack(side="left", padx=12, fill="x", expand=True)
            ctk.CTkLabel(col, text=title, font=(FONT, 14, "bold"), text_color=TEXT, anchor="w").pack(fill="x")
            ctk.CTkLabel(col, text=desc, font=(FONT, 12), text_color=MUTED, anchor="w", justify="left",
                         wraplength=640).pack(fill="x")
        ctk.CTkLabel(card2, text="Fully custom code path: veda_core/brains/my_model_brain.py", font=(FONT, 12),
                     text_color=MUTED, anchor="w").pack(fill="x", padx=20, pady=(10, 6))

        row2 = ctk.CTkFrame(card2, fg_color=PANEL)
        row2.pack(fill="x", padx=20, pady=(4, 4))
        self.sw_log = ctk.CTkSwitch(row2, text="Save my conversations as training data (stays on this PC)",
                                    font=(FONT, 13), text_color=TEXT, progress_color=ACCENT,
                                    command=self._toggle_logging)
        if s.log_conversations:
            self.sw_log.select()
        self.sw_log.pack(side="left")
        ctk.CTkButton(card2, text="Open data folder", width=140, height=36, fg_color=PANEL2, text_color=TEXT,
                      hover_color="#223044", command=self._open_data_folder).pack(anchor="w", padx=20, pady=(8, 18))
        return page

    def _on_provider(self, label: str):
        for box in (self.box_gemini, self.box_custom, self.box_mine):
            box.pack_forget()
        key = self.label_to_key.get(label, "gemini")
        {"gemini": self.box_gemini, "openai_compat": self.box_custom, "my_model": self.box_mine}[key].pack(fill="x")

    def _save_lab(self):
        s = self.settings
        s.provider = self.label_to_key[self.provider_menu.get()]
        s.gemini_model = self.e_gemini_model.get().strip() or s.gemini_model
        s.gemini_api_key = self.e_gemini_key.get().strip()
        s.custom_base_url = self.e_custom_url.get().strip() or s.custom_base_url
        s.custom_model = self.e_custom_model.get().strip() or s.custom_model
        s.custom_api_key = self.e_custom_key.get().strip()
        s.save()
        self.assistant.apply_settings()
        self._update_brain_label()
        self.lab_result.configure(text="Saved. The new brain is used from your next command.", text_color=OK)

    def _test_brain(self):
        self._save_lab()
        self.lab_result.configure(text="Testing...", text_color=MUTED)
        self.assistant.test_brain()

    def _toggle_logging(self):
        self.settings.log_conversations = bool(self.sw_log.get())
        self.settings.save()

    def _open_data_folder(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(DATA_DIR))
        else:
            subprocess.Popen(["xdg-open", str(DATA_DIR)])

    # -- Settings page -------------------------------------------------------------------------

    def _build_settings_page(self):
        page = ctk.CTkScrollableFrame(self.content, fg_color=BG, corner_radius=0)
        ctk.CTkLabel(page, text="Settings", font=(FONT, 26, "bold"), text_color=TEXT, anchor="w"
                     ).pack(fill="x", padx=24, pady=(24, 18))
        s = self.settings

        card = self._card(page, "Voice")
        self.e_wake = self._field(card, "Wake word (say it before a command)", s.wake_word)
        self.sw_require = ctk.CTkSwitch(card, text="Only react when I say the wake word", font=(FONT, 13),
                                        text_color=TEXT, progress_color=ACCENT)
        if s.require_wake:
            self.sw_require.select()
        self.sw_require.pack(anchor="w", padx=20, pady=(0, 10))
        self.sw_speak = ctk.CTkSwitch(card, text="Speak replies out loud", font=(FONT, 13), text_color=TEXT,
                                      progress_color=ACCENT)
        if s.speak_replies:
            self.sw_speak.select()
        self.sw_speak.pack(anchor="w", padx=20, pady=(0, 10))

        ctk.CTkLabel(card, text="Speech recognition model (bigger is more accurate but slower)", font=(FONT, 12),
                     text_color=MUTED, anchor="w").pack(fill="x", padx=20)
        self.whisper_menu = ctk.CTkOptionMenu(card, values=["tiny.en", "base.en", "small.en"], width=200, height=36,
                                              fg_color=PANEL2, button_color="#223044", text_color=TEXT)
        self.whisper_menu.set(s.whisper_model if s.whisper_model in ("tiny.en", "base.en", "small.en") else "base.en")
        self.whisper_menu.pack(anchor="w", padx=20, pady=(2, 12))

        ctk.CTkLabel(card, text="Voice speed", font=(FONT, 12), text_color=MUTED, anchor="w"
                     ).pack(fill="x", padx=20)
        self.rate_slider = ctk.CTkSlider(card, from_=120, to=240, number_of_steps=24, progress_color=ACCENT,
                                         button_color=ACCENT, width=300)
        self.rate_slider.set(s.speech_rate)
        self.rate_slider.pack(anchor="w", padx=20, pady=(2, 18))

        btn_row = ctk.CTkFrame(page, fg_color="transparent")
        btn_row.pack(fill="x", padx=24)
        ctk.CTkButton(btn_row, text="Save settings", width=140, height=38, fg_color=ACCENT, text_color="#04141c",
                      hover_color="#6be4ff", font=(FONT, 13, "bold"), command=self._save_settings).pack(side="left")
        self.settings_result = ctk.CTkLabel(btn_row, text="", font=(FONT, 13), text_color=OK)
        self.settings_result.pack(side="left", padx=14)
        return page

    def _save_settings(self):
        s = self.settings
        s.wake_word = (self.e_wake.get().strip().lower() or "veda")
        s.require_wake = bool(self.sw_require.get())
        s.speak_replies = bool(self.sw_speak.get())
        s.whisper_model = self.whisper_menu.get()
        s.speech_rate = int(self.rate_slider.get())
        s.save()
        self.settings_result.configure(text="Saved.")

    # ------------------------------------------------------------------------------------------
    # Behaviour
    # ------------------------------------------------------------------------------------------

    def _welcome(self):
        self._append_line("note", "Hi, I'm Veda. Type a command below, or press Start listening and say 'Veda, ...'.")
        if self.settings.provider == "gemini" and not self.settings.gemini_key():
            self._append_line("note", "First, open Model Lab and paste your free Gemini API key.")

    def _send(self):
        text = self.entry.get().strip()
        if text:
            self.entry.delete(0, "end")
            self.assistant.submit_text(text)

    def _toggle_mic(self):
        if self.assistant.listening:
            self.assistant.stop_listening()
        else:
            self.assistant.start_listening()

    def _append(self, parts):
        self.log.configure(state="normal")
        for text, tag in parts:
            self.log.insert("end", text, tag)
        self.log.configure(state="disabled")
        self.log.see("end")

    def _append_line(self, tag, text):
        self._append([(text + "\n", tag)])

    def _handle_event(self, kind: str, text: str):
        if kind == "status":
            self.status = text
            self.status_label.configure(text=STATUS_TEXT.get(text, text), text_color=STATUS_COLOR.get(text, MUTED))
        elif kind == "user":
            self._append([("YOU   ", "user_who"), (text + "\n", "text")])
        elif kind == "veda":
            self._append([("VEDA  ", "veda_who"), (text + "\n\n", "text")])
        elif kind == "error":
            self._append([("!  " + text + "\n\n", "error")])
        elif kind == "tool":
            self._append_line("tool", "   > " + text)
        elif kind == "heard":
            self._append_line("heard", "   " + text)
        elif kind == "confirm":
            self.confirm_label.configure(text=text)
            self.confirm_bar.pack(fill="x", padx=24, pady=(0, 8), before=self.input_row)
        elif kind == "confirm_done":
            self.confirm_bar.pack_forget()
        elif kind == "listening":
            on = text == "on"
            self.mic_btn.configure(text="Stop listening" if on else "Start listening",
                                   fg_color=ACCENT if on else PANEL2, text_color="#04141c" if on else ACCENT)
        elif kind == "lab":
            self.lab_result.configure(text=text, text_color=OK)
        elif kind == "lab_error":
            self.lab_result.configure(text=text, text_color=ERR)

    def _poll(self):
        try:
            while True:
                kind, text = self.events.get_nowait()
                self._handle_event(kind, text)
        except queue.Empty:
            pass
        self.after(50, self._poll)

    def _animate(self):
        c = self.orb
        c.delete("all")
        t = time.time()
        cx = cy = 120
        base = {"idle": _blend(ACCENT, BG, 0.45), "loading": WARN, "listening": ACCENT, "thinking": ACCENT2,
                "speaking": OK, "waiting": WARN}.get(self.status, ACCENT)

        level = self.assistant.voice.level
        if self.status == "listening":
            pulse = 1 + level * 0.55 + 0.03 * math.sin(t * 2)
        elif self.status == "speaking":
            pulse = 1 + 0.12 * abs(math.sin(t * 6))
        elif self.status == "thinking":
            pulse = 1 + 0.05 * math.sin(t * 3)
        else:
            pulse = 1 + 0.03 * math.sin(t * 1.5)

        r = 44 * pulse
        for add, width, fade in ((48, 1, 0.18), (32, 2, 0.30), (16, 2, 0.45)):
            rr = r + add * (1 + 0.04 * math.sin(t * 2 + add))
            c.create_oval(cx - rr, cy - rr, cx + rr, cy + rr, outline=_blend(base, BG, fade), width=width)
        c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=_blend(base, BG, 0.5), outline=base, width=2)
        h = r * 0.45
        c.create_oval(cx - h, cy - h * 1.2, cx + h * 0.2, cy - h * 0.1, fill=_blend("#ffffff", base, 0.25), outline="")
        if self.status in ("thinking", "loading"):
            for k in range(3):
                c.create_arc(cx - 104, cy - 104, cx + 104, cy + 104, start=(t * 150 + k * 120) % 360, extent=48,
                             style="arc", outline=base, width=3)
        self.after(33, self._animate)

    def _on_close(self):
        self.assistant.shutdown()
        self.destroy()


def main():
    VedaApp().mainloop()
