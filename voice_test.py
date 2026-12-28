
import pyttsx3

engine = pyttsx3.init()

engine.setProperty("rate", 150)
engine.setProperty("volume", 1.0)

print("Starting voice test...")

engine.say("Hello Azeel. This is the first voice test.")
engine.runAndWait()

print("First sentence completed.")

engine.say("This is the second voice test. Can you hear me?")
engine.runAndWait()

print("Second sentence completed.")

engine.say("Voice system test completed successfully.")
engine.runAndWait()

print("Test finished.")
