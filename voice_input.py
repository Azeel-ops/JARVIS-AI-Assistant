
import speech_recognition as sr


def listen():
    recognizer = sr.Recognizer()

    with sr.Microphone() as source:
        print("\nJARVIS: Listening...")

        recognizer.adjust_for_ambient_noise(source, duration=1)

        try:
            audio = recognizer.listen(source, timeout=5, phrase_time_limit=10)

            print("JARVIS: Processing your voice...")

            text = recognizer.recognize_google(audio)

            print("You said:", text)

            return text

        except sr.WaitTimeoutError:
            print("JARVIS: I didn't hear anything.")
            return ""

        except sr.UnknownValueError:
            print("JARVIS: Sorry, I couldn't understand.")
            return ""

        except sr.RequestError:
            print("JARVIS: Speech recognition service is unavailable.")
            return ""

        except Exception as error:
            print("Microphone error:", error)
            return ""


if __name__ == "__main__":
    while True:
        result = listen()

        if result:
            if result.lower() in ["exit", "stop listening"]:
                print("JARVIS: Voice input stopped.")
                break

            print("Recognized:", result)
