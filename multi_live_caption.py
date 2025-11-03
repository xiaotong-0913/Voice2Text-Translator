import threading
import queue
import time
import os
from datetime import datetime
import tkinter as tk
import speech_recognition as sr

# -------------------------------
# Config
# -------------------------------
DEFAULT_ASR_LANG = "en-US"   # initial speech recognition language
DEFAULT_TGT_LANG = "fr"      # initial translation target language code (ISO 639-1)
PHRASE_TIME_LIMIT = 5
AMBIENT_NOISE_DURATION = 1
OUTPUT_FILE = "transcript.txt"

# Human label -> ASR (BCP-47) code
ASR_CHOICES = {
    "English (US)": "en-US",
    "English (UK)": "en-GB",
    "Français": "fr-FR",
    "Español": "es-ES",
    "中文（普通话）": "zh-CN",
    "العربية (SA)": "ar-SA",
    "Deutsch": "de-DE",
    "日本語": "ja-JP",
    "한국어": "ko-KR",
}

# Human label -> Translation target (ISO 639-1)
# (deep_translator uses short codes like en, fr, es, zh, ar, de, ja, ko)
TGT_CHOICES = {
    "English": "en",
    "Français": "fr",
    "Español": "es",
    "中文": "zh",
    "العربية": "ar",
    "Deutsch": "de",
    "日本語": "ja",
    "한국어": "ko",
}

# --------------------------------
# Translator helpers (no API key)
# --------------------------------
from deep_translator import GoogleTranslator

def normalize_tgt(code: str) -> str:
    """Map BCP-47-ish codes to two-letter where needed."""
    m = {
        "en-US": "en", "en-GB": "en",
        "fr-FR": "fr", "es-ES": "es",
        "zh-CN": "zh", "ar-SA": "ar",
        "de-DE": "de", "ja-JP": "ja",
        "ko-KR": "ko",
        # already short codes:
        "en":"en","fr":"fr","es":"es","zh":"zh","ar":"ar","de":"de","ja":"ja","ko":"ko"
    }
    return m.get(code, code.split("-")[0].lower())

def translate_text(text: str, tgt_lang: str) -> str:
    """
    Try Google first, then LibreTranslate as fallback.
    tgt_lang should be ISO 639-1 (en, fr, es, zh, ar, de, ja, ko)
    """
    tgt = normalize_tgt(tgt_lang)
    if not text.strip():
        return ""
    # GoogleTranslator (no api key, can rate-limit)
    try:
        return GoogleTranslator(source="auto", target=tgt).translate(text)
    except Exception:
        pass
    # LibreTranslate public endpoint (can be slow / rate-limited)
    try:
        return LibreTranslateTranslator(source="auto", target=tgt).translate(text)
    except Exception as e:
        return f"[translate error: {e}]"

# -------------------------------
# Worker threads
# -------------------------------
def mic_recognition_loop(text_queue: queue.Queue,
                         stop_event: threading.Event,
                         ctrl_queue: queue.Queue):
    """
    - Mic → ASR (Google) → put recognized text into queue
    - React to control messages (ASR language changes)
    """
    recognizer = sr.Recognizer()
    current_asr_lang = DEFAULT_ASR_LANG

    with sr.Microphone() as source:
        recognizer.adjust_for_ambient_noise(source, duration=AMBIENT_NOISE_DURATION)

        while not stop_event.is_set():
            # check control messages (e.g., language changes)
            try:
                while True:
                    msg = ctrl_queue.get_nowait()
                    if isinstance(msg, dict) and msg.get("type") == "set_asr":
                        new_asr = msg.get("value", current_asr_lang)
                        current_asr_lang = new_asr
                        text_queue.put({"type": "status",
                                        "msg": f"[ASR language switched to {new_asr}]"})
            except queue.Empty:
                pass

            try:
                audio = recognizer.listen(
                    source,
                    timeout=1,
                    phrase_time_limit=PHRASE_TIME_LIMIT
                )
            except sr.WaitTimeoutError:
                continue

            try:
                orig = recognizer.recognize_google(audio, language=current_asr_lang)
                if orig.strip():
                    text_queue.put({"type": "asr", "text": orig})
            except sr.UnknownValueError:
                continue
            except sr.RequestError as e:
                text_queue.put({"type": "status", "msg": f"[ASR API error: {e}]"})
                time.sleep(1)

# -------------------------------
# Tkinter GUI
# -------------------------------
class LiveTranslateApp:
    """GUI: shows captions + translation; lets you change ASR and target languages."""
    def __init__(self, root, text_queue: queue.Queue, stop_event: threading.Event, ctrl_queue: queue.Queue):
        self.root = root
        self.root.title("Live Captions + Translation (Press Enter in console to stop)")
        self.root.geometry("1100x700")

        self.text_queue = text_queue
        self.stop_event = stop_event
        self.ctrl_queue = ctrl_queue
        self.transcript_lines = []   # store "[time] [SRC] text" and "[time] [TGT] text"

        # Top controls
        top = tk.Frame(root)
        top.pack(fill="x", padx=8, pady=8)

        # ASR language (input)
        tk.Label(top, text="Speech language:").pack(side="left")
        self.asr_menu_var = tk.StringVar(value="English (US)")
        self.asr_menu = tk.OptionMenu(top, self.asr_menu_var, *ASR_CHOICES.keys(), command=self.on_asr_change)
        self.asr_menu.pack(side="left", padx=(6, 16))

        # Target language (translation)
        tk.Label(top, text="Translate to:").pack(side="left")
        self.tgt_menu_var = tk.StringVar(value="Français")
        self.tgt_menu = tk.OptionMenu(top, self.tgt_menu_var, *TGT_CHOICES.keys(), command=self.on_tgt_change)
        self.tgt_menu.pack(side="left", padx=6)

        # Big text area
        self.text = tk.Text(
            root,
            wrap="word",
            font=("Arial", 17),
            padx=16,
            pady=16
        )
        self.text.config(state="disabled")
        self.text.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        # Status bar
        init_asr = ASR_CHOICES[self.asr_menu_var.get()]
        init_tgt = TGT_CHOICES[self.tgt_menu_var.get()]
        self.status = tk.Label(root, text=f"ASR: {init_asr}  |  Translate→ {init_tgt}", anchor="w")
        self.status.pack(fill="x", padx=8, pady=(0, 8))

        # state
        self.current_asr = init_asr
        self.current_tgt = init_tgt

        # start polling
        self.root.after(100, self.poll_queue)

    def on_asr_change(self, human_label: str):
        code = ASR_CHOICES.get(human_label, DEFAULT_ASR_LANG)
        self.current_asr = code
        self.ctrl_queue.put({"type": "set_asr", "value": code})
        self._update_status()

    def on_tgt_change(self, human_label: str):
        self.current_tgt = TGT_CHOICES.get(human_label, DEFAULT_TGT_LANG)
        self._update_status()

    def _update_status(self):
        self.status.config(text=f"ASR: {self.current_asr}  |  Translate→ {self.current_tgt}")

    def poll_queue(self):
        while True:
            try:
                item = self.text_queue.get_nowait()
            except queue.Empty:
                break

            timestamp = datetime.now().strftime("%H:%M:%S")

            if isinstance(item, dict) and item.get("type") == "status":
                self.append_text(f"[{timestamp}] {item['msg']}\n")
                self.transcript_lines.append(f"[{timestamp}] {item['msg']}")
                continue

            if isinstance(item, dict) and item.get("type") == "asr":
                orig = item["text"].strip()
                if not orig:
                    continue
                # show source
                src_line = f"[{timestamp}] [SRC {self.current_asr}] {orig}"
                self.append_text(src_line + "\n")
                self.transcript_lines.append(src_line)

                # translate + show
                trans = translate_text(orig, self.current_tgt)
                tgt_line = f"[{timestamp}] [TGT {self.current_tgt}] {trans}"
                self.append_text(tgt_line + "\n\n")
                self.transcript_lines.append(tgt_line)

        if self.stop_event.is_set():
            self.save_transcript()
            self.root.destroy()
            return

        self.root.after(100, self.poll_queue)

    def append_text(self, msg: str):
        self.text.config(state="normal")
        self.text.insert("end", msg)
        self.text.see("end")
        self.text.config(state="disabled")

    def save_transcript(self):
        header = [
            "==== Live Captions + Translation ====",
            f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            "Note: You can switch ASR/TGT languages during the session.",
            "=====================================",
            ""
        ]
        try:
            with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
                f.write("\n".join(header + self.transcript_lines) + "\n")
            print(f"\nSaved transcript to: {os.path.abspath(OUTPUT_FILE)}")
        except Exception as e:
            print(f"Failed to save transcript: {e}")

# -------------------------------
# Enter key watcher
# -------------------------------
def enter_key_watcher(stop_event: threading.Event):
    try:
        input("\nPress Enter to stop, save transcript, and exit...\n")
    except EOFError:
        pass
    stop_event.set()

# -------------------------------
# Main
# -------------------------------
def main():
    text_queue = queue.Queue()
    stop_event = threading.Event()
    ctrl_queue = queue.Queue()

    # ASR worker
    rec_thread = threading.Thread(
        target=mic_recognition_loop,
        args=(text_queue, stop_event, ctrl_queue),
        daemon=True
    )
    rec_thread.start()

    # Enter key watcher
    enter_thread = threading.Thread(
        target=enter_key_watcher,
        args=(stop_event,),
        daemon=True
    )
    enter_thread.start()

    # GUI
    root = tk.Tk()
    app = LiveTranslateApp(root, text_queue, stop_event, ctrl_queue)
    try:
        root.mainloop()
    finally:
        stop_event.set()
        time.sleep(0.5)

if __name__ == "__main__":
    print("Starting Live Captions + Translation...")
    main()

