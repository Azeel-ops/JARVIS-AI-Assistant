
import tkinter as tk
from tkinter.scrolledtext import ScrolledText
import threading
import queue
import re
import time

import speech_recognition as sr
import pyttsx3

from google import genai
from config import GEMINI_API_KEY
from web_search import search_web


# -----------------------------
# GEMINI SETUP
# -----------------------------

client = genai.Client(api_key=GEMINI_API_KEY)
MODEL_NAME = "gemini-3.5-flash-lite"


# -----------------------------
# GLOBAL VARIABLES
# -----------------------------

chat_history = []

audio_queue = queue.Queue()
ui_queue = queue.Queue()

stop_event = threading.Event()
stop_event.set()

stop_listening = None
speech_engine = None

session_id = 0

engine_lock = threading.Lock()


# -----------------------------
# CLEAN TEXT FOR VOICE
# -----------------------------

def clean_text(text):
    """
    Removes formatting and symbols that should not be spoken.
    The original answer remains unchanged in the chat window.
    """

    text = re.sub(r"https?://\S+", "", text)

    # Markdown links: [Google](https://google.com)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)

    # Remove code blocks
    text = re.sub(r"```[\s\S]*?```", "", text)

    # Remove inline code markers
    text = text.replace("`", "")

    # Remove Markdown headings and bullets
    text = re.sub(r"^\s*#{1,6}\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*[-*+]\s+", "", text, flags=re.MULTILINE)

    # Remove bold and italic formatting
    text = text.replace("**", "")
    text = text.replace("__", "")
    text = text.replace("*", "")
    text = text.replace("_", "")

    # Remove common decorative symbols
    text = re.sub(r"[#@|~^=<>]", " ", text)

    # Remove repeated punctuation
    text = re.sub(r"[•▪◦◆■►]", " ", text)

    # Clean spaces and blank lines
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n+", ". ", text)

    return text.strip()


# -----------------------------
# GUI MESSAGE FUNCTIONS
# -----------------------------

def update_conversation(message):
    ui_queue.put(("chat", message))


def update_status(message):
    ui_queue.put(("status", message))


def process_ui_queue():
    try:
        while True:
            item = ui_queue.get_nowait()

            message_type = item[0]
            message = item[1]

            if message_type == "chat":
                chat_box.config(state="normal")
                chat_box.insert(tk.END, message + "\n\n")
                chat_box.see(tk.END)
                chat_box.config(state="disabled")

            elif message_type == "status":
                status_label.config(text=message)

    except queue.Empty:
        pass

    root.after(100, process_ui_queue)


# -----------------------------
# STOP JARVIS
# -----------------------------

def stop_jarvis():
    global stop_listening, speech_engine, session_id

    # Invalidate the current session
    session_id += 1

    # Stop all current processing
    stop_event.set()

    # Stop microphone listener
    if stop_listening:
        try:
            stop_listening(wait_for_stop=False)
        except Exception:
            pass

        stop_listening = None

    # Stop current voice
    engine = speech_engine

    if engine:
        try:
            engine.stop()
        except Exception:
            pass

    # Clear pending audio
    while not audio_queue.empty():
        try:
            audio_queue.get_nowait()
        except queue.Empty:
            break

    update_status("Stopped")

    return session_id


# -----------------------------
# SPEAK ANSWER
# -----------------------------

def speak(text, token):
    global speech_engine

    # Do not speak if stopped
    if stop_event.is_set() or token != session_id:
        return

    # Clean only the voice version
    voice_text = clean_text(text)

    if not voice_text:
        return

    engine = None

    try:
        engine = pyttsx3.init()

        speech_engine = engine

        # Check again before speaking
        if stop_event.is_set() or token != session_id:
            engine.stop()
            return

        engine.setProperty("rate", 175)
        engine.setProperty("volume", 1.0)

        engine.say(voice_text)
        engine.runAndWait()

    except Exception as error:
        update_conversation("Voice error: " + str(error))

    finally:
        if engine:
            try:
                engine.stop()
            except Exception:
                pass

        if speech_engine is engine:
            speech_engine = None


# -----------------------------
# DETECT WEB SEARCH QUESTIONS
# -----------------------------

def needs_web_search(question):

    keywords = [
        "today",
        "yesterday",
        "tomorrow",
        "latest",
        "current",
        "currently",
        "recent",
        "now",
        "news",
        "weather",
        "price",
        "score",
        "result",
        "live",
        "2026",
        "2027",
        "2028",
        "who is",
        "what happened",
        "statistics",
        "updates",
        "schedule",
        "time",
        "date",
        "match",
        "election",
        "trending",
        "available",
    ]

    question_lower = question.lower()

    return any(word in question_lower for word in keywords)


# -----------------------------
# GET WEB INFORMATION
# -----------------------------

def get_web_information(question, token):

    if stop_event.is_set() or token != session_id:
        return ""

    try:
        results = search_web(question, max_results=8)

        if stop_event.is_set() or token != session_id:
            return ""

        if not results:
            return ""

        information = []

        for result in results:

            if isinstance(result, dict):

                title = result.get("title", "")
                description = result.get("description", "")
                date = result.get("date", "")
                link = result.get("link", "")

                source = f"""
Title: {title}
Description: {description}
Date: {date}
Link: {link}
"""

                information.append(source)

            else:
                information.append(str(result))

        return "\n\n".join(information)

    except Exception as error:
        return "Web search error: " + str(error)


# -----------------------------
# ASK JARVIS
# -----------------------------

def ask_jarvis(question, token):

    global chat_history

    if stop_event.is_set() or token != session_id:
        return

    update_status("Thinking...")

    web_information = ""

    # Search the web when necessary
    if needs_web_search(question):

        update_status("Searching the internet...")

        web_information = get_web_information(question, token)

    if stop_event.is_set() or token != session_id:
        return

    current_date = time.strftime("%d %B %Y")

    prompt = f"""
You are JARVIS, a private personal AI assistant.

Today's date is {current_date}.

Instructions:
1. Answer the user's question directly.
2. Use simple and natural language.
3. Give accurate answers.
4. Do not invent facts.
5. If web information is provided, use it for current information.
6. If you do not know something, clearly say so.
7. Do not claim that you accessed something if you did not.
8. Avoid unnecessary symbols and decorative formatting.
9. Keep answers conversational.
10. If sources are provided, include useful source links in your answer.

Previous conversation:
{chat_history}

Web search information:
{web_information}

User question:
{question}

JARVIS answer:
"""

    try:

        response = client.models.generate_content(
            model=MODEL_NAME,
            contents=prompt
        )

        if stop_event.is_set() or token != session_id:
            return

        answer = response.text

        if not answer:
            answer = "I could not generate an answer."

        # Store conversation
        chat_history.append(
            {
                "user": question,
                "assistant": answer
            }
        )

        # Keep recent history only
        chat_history = chat_history[-10:]

        # Show original answer in chat
        update_conversation("JARVIS: " + answer)

        # Speak the same answer, without formatting symbols
        if not stop_event.is_set() and token == session_id:
            speak(answer, token)

    except Exception as error:

        if not stop_event.is_set() and token == session_id:

            error_message = "I encountered an error: " + str(error)

            update_conversation("JARVIS: " + error_message)
            speak(error_message, token)

    finally:

        if token == session_id and not stop_event.is_set():
            update_status("Listening...")


# -----------------------------
# MICROPHONE WORKER
# -----------------------------

def listening_worker(token):

    recognizer = sr.Recognizer()

    while not stop_event.is_set() and token == session_id:

        try:

            audio = audio_queue.get(timeout=0.5)

        except queue.Empty:
            continue

        if stop_event.is_set() or token != session_id:
            break

        try:

            update_status("Recognizing your voice...")

            question = recognizer.recognize_google(audio)

            if not question.strip():
                continue

            if stop_event.is_set() or token != session_id:
                break

            update_conversation("You: " + question)

            ask_jarvis(question, token)

        except sr.UnknownValueError:

            if not stop_event.is_set() and token == session_id:
                update_status("I couldn't understand. Please speak again.")

        except sr.RequestError:

            if not stop_event.is_set() and token == session_id:
                update_status("Speech recognition connection error.")

        except Exception as error:

            if not stop_event.is_set() and token == session_id:
                update_conversation("Error: " + str(error))


# -----------------------------
# MICROPHONE CALLBACK
# -----------------------------

def microphone_callback(recognizer, audio):

    if not stop_event.is_set():
        audio_queue.put(audio)


# -----------------------------
# START JARVIS
# -----------------------------

def start_jarvis():

    global stop_listening, session_id

    if not stop_event.is_set():
        update_status("JARVIS is already running.")
        return

    # Start a fresh session
    session_id += 1
    token = session_id

    stop_event.clear()

    # Clear old audio
    while not audio_queue.empty():
        try:
            audio_queue.get_nowait()
        except queue.Empty:
            break

    update_status("Starting microphone...")

    update_conversation("JARVIS: Hello! I am ready. How can I help you?")

    def start_microphone():

        global stop_listening

        recognizer = sr.Recognizer()

        try:

            with sr.Microphone() as source:

                recognizer.adjust_for_ambient_noise(
                    source,
                    duration=0.8
                )

            if stop_event.is_set() or token != session_id:
                return

            stop_listening = recognizer.listen_in_background(
                sr.Microphone(),
                microphone_callback,
                phrase_time_limit=10
            )

            if stop_event.is_set() or token != session_id:
                if stop_listening:
                    stop_listening(wait_for_stop=False)
                    stop_listening = None
                return

            update_status("Listening...")

            worker = threading.Thread(
                target=listening_worker,
                args=(token,),
                daemon=True
            )

            worker.start()

        except Exception as error:

            update_status("Microphone error: " + str(error))

    threading.Thread(
        target=start_microphone,
        daemon=True
    ).start()


# -----------------------------
# SEND TEXT MESSAGE
# -----------------------------

def send_message():

    question = message_entry.get().strip()

    if not question:
        return

    if not stop_event.is_set():
        update_status("Stop JARVIS before starting a new session.")
        return

    # Start a new session for typed questions
    session_id_local = stop_jarvis()

    stop_event.clear()

    update_conversation("You: " + question)

    threading.Thread(
        target=ask_jarvis,
        args=(question, session_id_local),
        daemon=True
    ).start()

    message_entry.delete(0, tk.END)


# -----------------------------
# ESCAPE KEY
# -----------------------------

def on_escape(event=None):

    stop_jarvis()

    return "break"


# -----------------------------
# GUI DESIGN
# -----------------------------

root = tk.Tk()

root.title("JARVIS - Personal AI Assistant")
root.geometry("850x650")
root.minsize(650, 500)

root.configure(bg="#101820")


# Heading
heading = tk.Label(
    root,
    text="J.A.R.V.I.S",
    font=("Arial", 25, "bold"),
    bg="#101820",
    fg="#00D9FF"
)

heading.pack(pady=15)


# Status
status_label = tk.Label(
    root,
    text="Ready",
    font=("Arial", 11),
    bg="#101820",
    fg="#00FF99"
)

status_label.pack(pady=5)


# Conversation area
chat_box = ScrolledText(
    root,
    wrap=tk.WORD,
    font=("Arial", 11),
    bg="#182630",
    fg="white",
    insertbackground="white",
    padx=12,
    pady=12
)

chat_box.pack(
    fill=tk.BOTH,
    expand=True,
    padx=20,
    pady=10
)

chat_box.config(state="disabled")


# Button area
button_frame = tk.Frame(
    root,
    bg="#101820"
)

button_frame.pack(pady=10)


start_button = tk.Button(
    button_frame,
    text="START JARVIS",
    font=("Arial", 11, "bold"),
    bg="#00A86B",
    fg="white",
    width=16,
    command=start_jarvis
)

start_button.grid(row=0, column=0, padx=10)


stop_button = tk.Button(
    button_frame,
    text="STOP JARVIS",
    font=("Arial", 11, "bold"),
    bg="#D72638",
    fg="white",
    width=16,
    command=stop_jarvis
)

stop_button.grid(row=0, column=1, padx=10)


# Text message area
message_frame = tk.Frame(
    root,
    bg="#101820"
)

message_frame.pack(
    fill=tk.X,
    padx=20,
    pady=10
)


message_entry = tk.Entry(
    message_frame,
    font=("Arial", 12),
    bg="#182630",
    fg="white",
    insertbackground="white"
)

message_entry.pack(
    side=tk.LEFT,
    fill=tk.X,
    expand=True,
    ipady=8,
    padx=(0, 10)
)


send_button = tk.Button(
    message_frame,
    text="SEND",
    font=("Arial", 10, "bold"),
    bg="#0077B6",
    fg="white",
    width=12,
    command=send_message
)

send_button.pack(side=tk.RIGHT)


# Bind Enter key
message_entry.bind(
    "<Return>",
    lambda event: send_message()
)


# Bind ESC key
root.bind_all("<Escape>", on_escape)

root.focus_force()


# Process messages from background threads
root.after(100, process_ui_queue)


# Closing window
def close_window():

    stop_jarvis()
    root.destroy()


root.protocol("WM_DELETE_WINDOW", close_window)


# Start GUI
root.mainloop()
