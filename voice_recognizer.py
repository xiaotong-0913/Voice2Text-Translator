import speech_recognition as sr

def main():
    # 创建识别器对象
    r = sr.Recognizer()

    # 使用默认麦克风作为音频源
    with sr.Microphone() as source:
        print("Please speak now...")

        # 可选：调整环境噪音，以提高识别准确度
        r.adjust_for_ambient_noise(source, duration=1)

        # 监听语音
        audio_data = r.listen(source)
        print("Recognizing...")

    try:
        # 使用 Google 语音识别服务识别语音
        text = r.recognize_google(audio_data, language="en-US")

        # 输出识别结果
        print("You said:", text)

    except sr.UnknownValueError:
        print("Sorry, I could not understand the audio.")
    except sr.RequestError as e:
        print(f"Could not request results from Google Speech Recognition service; {e}")

if __name__ == "__main__":
    main()
