
import pyttsx3
import speech_recognition as sr
import re
import msvcrt
import time
from datetime import datetime

from google import genai
from config import GEMINI_API_KEY
from web_search import search_web


client = genai.Client(api_key=GEMINI_API_KEY)
chat_history = []


def clean_text(text):
    text = re.sub(r'(?m)^\s*#{1,6}\s*', '', text)
    text = re.sub(r'\*\*(.*?)\*\*', r'\1', text)
    text = re.sub(r'__(.*?)__', r'\1', text)
    text = re.sub(r'`([^`]*)`', r'\1', text)
    text = re.sub(r'(?m)^\s*[-*]\s+', '', text)
    text = re.sub(r'(?m)^\s*\d+[.)]\s+', '', text)
    text = re.sub(r'[_~#]+', '', text)
    return text.strip()


def speak(text):
    cleaned_text = clean_text(text)

    print("\nJARVIS:", cleaned_text)
    print("Press ESC to stop speaking.")

    engine = pyttsx3.init()
    engine.setProperty("rate", 150)
    engine.setProperty("volume", 1.0)

    try:
        engine.startLoop(False)
        engine.say(cleaned_text)

        while engine.isBusy():
            engine.iterate()

            if msvcrt.kbhit():
                key = msvcrt.getwch()

                if key == "\x1b":
                    engine.stop()
                    print("\nJARVIS: Speech stopped.")
                    break

            time.sleep(0.01)

    finally:
        engine.stop()
        try:
            engine.endLoop()
        except Exception:
            pass


def listen():
    recognizer = sr.Recognizer()

    try:
        with sr.Microphone() as source:
            print("\nJARVIS: Listening...")
            recognizer.adjust_for_ambient_noise(source, duration=1)

            audio = recognizer.listen(
                source,
                timeout=10,
                phrase_time_limit=15
            )

        text = recognizer.recognize_google(audio)
        print("\nYou:", text)
        return text

    except sr.WaitTimeoutError:
        print("JARVIS: No voice detected.")
        return ""

    except sr.UnknownValueError:
        print("JARVIS: I could not understand.")
        return ""

    except sr.RequestError:
        return "Speech recognition service is unavailable."


def needs_web_search(question):

    keywords = [
        "today", "yesterday", "tomorrow", "latest",
        "current", "currently", "recent", "now",
        "news", "weather", "price", "score",
        "result", "live", "updated", "this year",
        "this month", "this week", "upcoming",
        "schedule", "match", "cricket",
        "century", "centuries", "statistics",
        "record", "ranking", "who won",
        "how many", "stock", "gold",
        "president", "prime minister"
    ]

    question = question.lower()

    return any(word in question for word in keywords)


def get_web_information(question):

    try:
        print("\nJARVIS: Searching the internet...")

        results = search_web(question, max_results=8)

        if not results:
            return ""

        information = ""

        for index, result in enumerate(results, start=1):

            information += f"""
SOURCE {index}
Title: {result.get('title', '')}
Description: {result.get('description', '')}
Date: {result.get('date', 'Not provided')}
Link: {result.get('link', '')}

"""

        print("JARVIS: Search results received.")

        return information

    except Exception as error:
        print("Search error:", error)
        return ""


def ask_jarvis(question):

    global chat_history

    try:

        web_information = ""

        if needs_web_search(question):
            web_information = get_web_information(question)

        previous_conversation = ""

        for message in chat_history:
            previous_conversation += (
                f"{message['role']}: {message['text']}\n"
            )

        current_date = datetime.now().strftime("%d %B %Y")

        prompt = f"""
You are JARVIS, a personal AI assistant.

Today's date is {current_date}.

IMPORTANT RULES:

1. Answer in simple English.
2. Understand follow-up questions using conversation history.
3. Use internet search information for current facts.
4. Do not pretend old information is current.
5. Never invent statistics, dates or records.
6. If search information is insufficient, clearly say so.
7. Compare conflicting sources before answering.
8. Include source links when using search information.
9. Avoid Markdown symbols and hashtags because your answer
   will be spoken aloud.

PREVIOUS CONVERSATION:
{previous_conversation}

INTERNET SEARCH RESULTS:
{web_information if web_information else "No internet search results available."}

USER QUESTION:
{question}

Answer the user now.
"""

        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt
        )

        answer = response.text or "I could not generate an answer."

        chat_history.append({
            "role": "User",
            "text": question
        })

        chat_history.append({
            "role": "JARVIS",
            "text": answer
        })

        chat_history = chat_history[-20:]

        return answer

    except Exception as error:
        print("Gemini error:", error)
        return "Sorry, I am having trouble generating an answer."


def start_jarvis():

    speak("Hello! I am JARVIS. How can I help you?")

    while True:

        command = listen()

        if not command:
            continue

        if command.lower().strip() in [
            "exit", "stop", "goodbye"
        ]:
            speak("Goodbye! JARVIS shutting down.")
            break

        answer = ask_jarvis(command)
        speak(answer)


if __name__ == "__main__":
    start_jarvis()
