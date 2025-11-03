import threading
import queue
import time
import sys
import os
from datetime import datetime
import tkinter as tk
import speech_recognition as sr

# -------------------------------
# Configuration
# -------------------------------
LANGUAGE = "en-US"          # Recognize English (US). Use "en-GB" for British English.
# to recognize other languages, for example:
# "zh-CN" → Chinese (Mandarin)
# "fr-FR" → French
# "es-ES" → Spanish
PHRASE_TIME_LIMIT = 5       # Seconds of audio per chunk; smaller = more frequent updates
AMBIENT_NOISE_DURATION = 1  # Seconds to calibrate for background noise at start
OUTPUT_FILE = "transcript.txt"


def mic_recognition_loop(text_queue: queue.Queue, stop_event: threading.Event):
    """
    Background thread:
    - Listens to the microphone in short chunks
    - Recognizes speech (Google online)
    - Pushes recognized text to a thread-safe queue for the GUI
    """
    recognizer = sr.Recognizer()

    # Open default system microphone
    with sr.Microphone() as source:
        # Calibrate for ambient noise
        recognizer.adjust_for_ambient_noise(source, duration=AMBIENT_NOISE_DURATION)

        while not stop_event.is_set():
            try:
                # Listen in short chunks to get frequent updates
                audio = recognizer.listen(
                    source,
                    timeout=1,                # Wait up to 1s for speech; continue if none
                    phrase_time_limit=PHRASE_TIME_LIMIT
                )
            except sr.WaitTimeoutError:
                # No speech detected within timeout; loop again
                continue

            # Try to recognize the chunk
            try:
                text = recognizer.recognize_google(audio, language=LANGUAGE)
                if text.strip():
                    # Put recognized text into the queue for the GUI
                    text_queue.put(text.strip())
            except sr.UnknownValueError:
                # Speech could not be understood; ignore
                continue
            except sr.RequestError as e:
                # Network/API error; show once in the GUI and keep trying
                text_queue.put(f"[API error: {e}]")
                time.sleep(1)


def enter_key_watcher(stop_event: threading.Event):
    """
    Background thread:
    - Waits for a single Enter key press in the console
    - Signals stop_event when pressed
    """
    try:
        input("\nPress Enter to stop, save transcript, and exit...\n")
    except EOFError:
        # If input is not available (some IDEs), fall back to time-based or other stop
        pass
    stop_event.set()


class LiveCaptionApp:
    """
    Tkinter GUI app that:
    - Displays live captions in large font
    - Collects lines for saving to TXT on stop
    """
    def __init__(self, root, text_queue: queue.Queue, stop_event: threading.Event):
        self.root = root
        self.root.title("Live English Captions (Press Enter in console to stop)")
        self.root.geometry("1000x600")

        # Text widget for captions
        self.text = tk.Text(
            root,
            wrap="word",
            font=("Arial", 18),
            padx=16,
            pady=16
        )
        self.text.config(state="disabled")
        self.text.pack(fill="both", expand=True)

        # Status bar
        self.status = tk.Label(root, text="Listening...", anchor="w")
        self.status.pack(fill="x")

        self.text_queue = text_queue
        self.stop_event = stop_event
        self.transcript_lines = []   # Collected recognized lines

        # Start polling the queue for new captions
        self.root.after(100, self.poll_queue)

    def poll_queue(self):
        """
        Periodically called to:
        - Fetch recognized text from the queue
        - Append to the text widget and transcript buffer
        - Check for stop event to save & exit
        """
        # Pull all items currently in the queue
        while True:
            try:
                line = self.text_queue.get_nowait()
            except queue.Empty:
                break
            else:
                timestamp = datetime.now().strftime("%H:%M:%S")
                caption = f"[{timestamp}] {line}"
                self.append_text(caption + "\n")
                self.transcript_lines.append(caption)

        # If stop requested, save and exit
        if self.stop_event.is_set():
            self.save_transcript()
            self.root.destroy()
            return

        # Keep polling
        self.root.after(100, self.poll_queue)

    def append_text(self, msg: str):
        """Append text to the caption window."""
        self.text.config(state="normal")
        self.text.insert("end", msg)
        self.text.see("end")  # Auto-scroll to bottom
        self.text.config(state="disabled")

    def save_transcript(self):
        """Save collected captions to a TXT file with a header."""
        header = [
            "==== Live English Captions ====",
            f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"Language: {LANGUAGE}",
            "================================",
            ""
        ]
        try:
            with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
                f.write("\n".join(header + self.transcript_lines) + "\n")
            print(f"\nSaved transcript to: {os.path.abspath(OUTPUT_FILE)}")
        except Exception as e:
            print(f"Failed to save transcript: {e}")


def main():
    # Shared queue and stop flag
    text_queue = queue.Queue()
    stop_event = threading.Event()

    # Start recognition thread
    rec_thread = threading.Thread(
        target=mic_recognition_loop,
        args=(text_queue, stop_event),
        daemon=True
    )
    rec_thread.start()

    # Start Enter-key watcher thread
    enter_thread = threading.Thread(
        target=enter_key_watcher,
        args=(stop_event,),
        daemon=True
    )
    enter_thread.start()

    # Start Tkinter GUI in main thread
    root = tk.Tk()
    app = LiveCaptionApp(root, text_queue, stop_event)
    try:
        root.mainloop()
    finally:
        # Ensure we stop threads and save on exit (if not already)
        stop_event.set()
        # Give recognition thread a moment to finish
        time.sleep(0.5)


if __name__ == "__main__":
    print("Starting Live English Captions...")
    main()
