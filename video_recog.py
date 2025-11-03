import speech_recognition as sr
from pydub import AudioSegment
from moviepy import VideoFileClip
import os

def extract_audio(input_file):
    """
    Convert any audio/video file to a temporary WAV file.
    Returns the path of the generated WAV file.
    """
    file_ext = os.path.splitext(input_file)[1].lower()

    if file_ext == ".wav":
        return input_file  # Already a WAV file

    temp_wav = "temp_audio.wav"

    if file_ext in [".mp3", ".m4a"]:
        # Convert MP3 or M4A to WAV using pydub
        sound = AudioSegment.from_file(input_file)
        sound.export(temp_wav, format="wav")
        return temp_wav

    elif file_ext == ".mp4":
        # Extract audio from MP4 using moviepy
        video = VideoFileClip(input_file)
        video.audio.write_audiofile(temp_wav, logger=None)
        video.close()
        return temp_wav

    else:
        raise ValueError("Unsupported file format. Please use .wav, .mp3, or .mp4")


def recognize_speech_from_file(audio_path):
    """
    Use SpeechRecognition to convert speech to text.
    """
    recognizer = sr.Recognizer()

    with sr.AudioFile(audio_path) as source:
        print("Processing audio...")
        audio = recognizer.record(source)

    try:
        # Recognize English speech using Google’s API
        text = recognizer.recognize_google(audio, language="en-US")
        print("\n✅ Recognized text:")
        print(text)
    except sr.UnknownValueError:
        print("❌ Could not understand the audio.")
    except sr.RequestError as e:
        print(f"❌ API error: {e}")


def main():
    print("=== English Speech Recognition from File ===")
    file_path = input("Enter the path of your audio/video file (.wav, .mp3, .mp4): ").strip()

    if not os.path.exists(file_path):
        print("File not found. Please check the path.")
        return

    wav_path = extract_audio(file_path)
    recognize_speech_from_file(wav_path)

    # Clean up temporary file
    if wav_path == "temp_audio.wav" and os.path.exists(wav_path):
        os.remove(wav_path)
        print("\nTemporary file removed.")


if __name__ == "__main__":
    main()
