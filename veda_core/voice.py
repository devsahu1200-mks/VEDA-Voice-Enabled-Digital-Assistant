"""Microphone, speech-to-text (faster-whisper, offline) and text-to-speech (pyttsx3, offline)."""

import sys
import time

SAMPLE_RATE = 16000


class Voice:
    def __init__(self, settings):
        self.settings = settings  # shared object, so changes in the Settings page apply immediately
        self._whisper = None
        self._whisper_name = None
        self.noise_floor = 0.01
        self.level = 0.0  # live mic loudness 0..1, used to animate the orb

    def load_whisper(self):
        if self._whisper is None or self._whisper_name != self.settings.whisper_model:
            from faster_whisper import WhisperModel

            self._whisper = WhisperModel(self.settings.whisper_model, device="cpu", compute_type="int8")
            self._whisper_name = self.settings.whisper_model
        return self._whisper

    def calibrate(self):
        import numpy as np
        import sounddevice as sd

        audio = sd.rec(int(SAMPLE_RATE * 1.0), samplerate=SAMPLE_RATE, channels=1, dtype="float32")
        sd.wait()
        self.noise_floor = float(np.sqrt(np.mean(audio ** 2)))

    def record(self, should_stop, max_seconds=15, silence_seconds=1.0):
        """Record one spoken sentence. Returns audio, or None if should_stop() became true first."""
        import numpy as np
        import sounddevice as sd

        block = int(SAMPLE_RATE * 0.1)
        threshold = max(self.noise_floor * 3, 0.015)
        frames, started, silent_blocks = [], False, 0

        with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=block) as stream:
            while True:
                if should_stop():
                    self.level = 0.0
                    return None
                data, _ = stream.read(block)
                rms = float(np.sqrt(np.mean(data ** 2)))
                self.level = min(1.0, rms * 8)
                if not started:
                    if rms > threshold:
                        started = True
                        frames.append(data.copy())
                else:
                    frames.append(data.copy())
                    silent_blocks = silent_blocks + 1 if rms < threshold else 0
                    if silent_blocks >= int(silence_seconds / 0.1) or len(frames) * 0.1 > max_seconds:
                        break
        self.level = 0.0
        return np.concatenate(frames).flatten() if frames else None

    def transcribe(self, audio) -> str:
        if audio is None or len(audio) < SAMPLE_RATE * 0.3:
            return ""
        name = self.settings.wake_word.capitalize()
        segments, _ = self.load_whisper().transcribe(
            audio, language="en", vad_filter=True, beam_size=1,
            # Teaches the recognizer the spelling of the wake word.
            initial_prompt=f"{name}, open this PC. Hey {name}, what time is it? {name}, open the documents folder.",
        )
        return " ".join(s.text for s in segments).strip()

    def speak(self, text: str):
        try:
            if sys.platform == "win32":
                try:
                    import comtypes

                    comtypes.CoInitialize()
                except Exception:
                    pass
            import pyttsx3

            engine = pyttsx3.init()  # fresh engine each time avoids a known hang on repeated runAndWait
            engine.setProperty("rate", int(self.settings.speech_rate))
            engine.say(text)
            engine.runAndWait()
            engine.stop()
        except Exception as e:
            print(f"(TTS failed: {e})")
        time.sleep(0.4)  # let the room echo die down so Veda doesn't hear its own voice
