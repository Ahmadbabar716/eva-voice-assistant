import pyttsx3

engine = pyttsx3.init(driverName='sapi5')
engine.setProperty("rate", 170)
engine.say("Jarvis voice test. If you hear this, speech is working.")
engine.runAndWait()
