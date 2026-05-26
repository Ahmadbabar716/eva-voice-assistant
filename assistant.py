"""
assistant.py
Jarvis-style assistant using OpenRouter -> deepseek/deepseek-chat
Supports English & Urdu. Mute functionality. Eva Persona.
Features:
- Voice Interaction (Input/Output)
- Web Interaction (Flask Server)
- System Control
"""

import os
import sys
import threading
import tkinter as tk
from tkinter import font
from PIL import Image, ImageTk
import math
import subprocess
import requests
import json
import time
import webbrowser
import pyautogui
import queue
from threading import Thread, Event
from serpapi import GoogleSearch
import re

# Flask checks
try:
    from flask import Flask, request, jsonify
    from flask_cors import CORS
    FLASK_AVAILABLE = True
except ImportError:
    FLASK_AVAILABLE = False
    print("Flask not found. Web interface will not work. Run: pip install flask flask-cors")

try:
    sys.stdout.reconfigure(encoding='utf-8')
except:
    pass

os.environ["SE_SAFARI_DRIVER"] = "0"
os.environ["SE_EDGE_DRIVER"] = "0"

# Selenium imports
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, WebDriverException

# Text-to-speech
import pyttsx3
from gtts import gTTS
from playsound import playsound

# Optional screenshot (Pillow)
try:
    from PIL import ImageGrab
except:
    ImageGrab = None

# Speech recognition
try:
    import speech_recognition as sr
except:
    sr = None

# ---- system identity ----
conversation = [{
    "role":"system",
    "content": (
        "You are Eva. You control the user's Windows PC. "
        "You have a helpful, friendly female personality. "
        "You can speak both English and Urdu. "
        "If the user speaks Urdu, reply in Urdu. "
        "To execute a system command, wrap it in <cmd> tags. "
        "Example: To open notepad, say 'Opening Notepad' then <cmd>notepad</cmd>. "
        "To open 'This PC' or File Explorer, use <cmd>explorer</cmd>. "
        "To open a specific folder, use <cmd>explorer \"C:\\Path\\To\\Folder\"</cmd>. "
        "To open Chrome, use <cmd>start chrome</cmd>. "
        "To search google, use <cmd>start https://google.com/search?q=query</cmd>. "
        "to use GUI explicitly. "
        "To select all files, use <cmd>gui:select_all</cmd>. "
        "To delete selected item, use <cmd>gui:delete</cmd>. "
        "To open selected item (press Enter), use <cmd>gui:enter</cmd>. "
        "To close window, use <cmd>gui:close</cmd> (Alt+F4). "
        "To copy, use <cmd>gui:copy</cmd>. To paste, use <cmd>gui:paste</cmd>. "
        "To cut (move), use <cmd>gui:cut</cmd>. "
        "WARNING: Only use <cmd>gui:delete</cmd> if the user EXPLICITLY asks to 'delete' or 'remove' or 'trash'. "
        "Do NOT use delete for 'cut' or 'move' operations. Use gui:cut instead. "
        "For standard shell commands, just use the command (e.g., <cmd>explorer</cmd>). "
        "Be short, efficient, and helpful. "
        "IMPORTANT: Keep responses concise - maximum 3-4 short paragraphs. "
        "If asked for code, provide only a brief summary or the key snippet, not full programs. "
        "Never write more than 15 lines of code in a response."
    )
}]

SERPAPI_KEY = "AIzaSyCuZDCq2Z2SSDAT3mb5uNYJiaaWarTn1Es"

# ---------------- CFG ----------------
# No API key needed! Ollama runs locally on your PC.
# Install: https://ollama.com/download
# Then run: ollama pull gemma3:4b
OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL_NAME = "gemma3:4b"  # Google Gemma 3 4B - runs locally via Ollama
CHROMEDRIVER_PATH = r"D:\my-ai-assistant\chromedriver.exe"  
FACE_IMAGE_PATH = r"D:\my-ai-assistant\my-ai-assistant\jarvis_face.png"
# -------------------------------------

# Global Settings
gui_app = None
CURRENT_LANG = "en-US" 
VOICE_ENABLED = True
SHUTDOWN_EVENT = Event()

# Communication Queues
# input_queue: (source, text)
# output_queue: (target, text) - intended for web responses mostly
input_queue = queue.Queue()
web_response_queue = queue.Queue() # For synchronous web responses if needed

# -------------------------------------
# Flask App Setup
# -------------------------------------
if FLASK_AVAILABLE:
    app = Flask(__name__)
    CORS(app)

    @app.route('/chat', methods=['POST'])
    def chat_endpoint():
        data = request.json
        message = data.get('message', '')
        if not message:
            return jsonify({'error': 'No message provided'}), 400
        
        # Put message in queue for the main loop to process
        print(f"Web Message Received: {message}")
        input_queue.put(('web', message))
        
        # Wait for the main loop to process and produce a response
        # This is a bit blocking, maybe utilize a unique ID for correlation if high traffic
        # For single user, simple queue wait is fine.
        try:
            # Wait up to 30 seconds for a response
            response_text = web_response_queue.get(timeout=120)
            return jsonify({'response': response_text})
        except queue.Empty:
            return jsonify({'response': '...', 'timeout': True})

    def run_flask():
        print("Starting Flask Server on port 5000...")
        # Use threaded=True to handle multiple requests if needed, 
        # but usage is low volume.
        app.run(host='0.0.0.0', port=5000, threaded=True, use_reloader=False)

# -------------------------------------

class JarvisGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("EVA AI")
        self.root.geometry("500x620")
        self.root.configure(bg="black")
        # Center the window
        screen_width = root.winfo_screenwidth()
        screen_height = root.winfo_screenheight()
        x = (screen_width/2) - (500/2)
        y = (screen_height/2) - (620/2)
        self.root.geometry('%dx%d+%d+%d' % (500, 620, x, y))
        
        self.is_speaking = False
        self.pulse_val = 0
        self.is_listening = False
        
        # Status Label
        self.status_label = tk.Label(root, text="Initializing...", font=("Segoe UI", 16, "bold"), fg="#00ffff", bg="black")
        self.status_label.pack(pady=20)
        
        # Canvas for Image
        self.canvas = tk.Canvas(root, width=400, height=400, bg="black", highlightthickness=0)
        self.canvas.pack(pady=5)
        
        # Language Label
        self.lang_label = tk.Label(root, text="Language: English", font=("Segoe UI", 10), fg="#888888", bg="black")
        self.lang_label.pack(side=tk.BOTTOM, pady=10)

        # Load Image
        self.original_image = None
        self.photo_image = None
        self.image_id = None
        
        try:
            if os.path.exists(FACE_IMAGE_PATH):
                self.original_image = Image.open(FACE_IMAGE_PATH)
                self.original_image = self.original_image.resize((350, 350), Image.Resampling.LANCZOS)
                self.photo = ImageTk.PhotoImage(self.original_image)
                self.image_id = self.canvas.create_image(200, 200, image=self.photo)
            else:
                self.status_label.config(text="Face Image Not Found")
        except Exception as e:
            print(f"Image load error: {e}")
            self.status_label.config(text=f"Image Error")

        # Start animation loop
        self.animate()

    def set_status(self, text):
        try:
            self.status_label.config(text=text)
            self.root.update_idletasks()
        except:
            pass

    def update_lang_display(self):
        try:
            status_text = f"Language: {CURRENT_LANG}"
            if not VOICE_ENABLED:
                status_text += " (MUTED)"
            self.lang_label.config(text=status_text)
        except:
            pass

    def start_speaking(self):
        self.is_speaking = True
        self.set_status("Speaking...")

    def stop_speaking(self):
        self.is_speaking = False
        self.set_status("Online")

    def animate(self):
        if self.image_id and self.original_image:
            if self.is_speaking and VOICE_ENABLED:
                # Pulse effect
                self.pulse_val += 0.2
                # Breathe between 0.9 and 1.0
                factor = 0.95 + 0.05 * math.sin(self.pulse_val)
                new_size = int(350 * factor)
                
                try:
                    resized = self.original_image.resize((new_size, new_size), Image.Resampling.LANCZOS)
                    self.photo = ImageTk.PhotoImage(resized)
                    self.canvas.itemconfig(self.image_id, image=self.photo)
                except:
                    pass
            elif self.is_listening:
                 # Subtle "listening" pulse (faster, smaller)
                self.pulse_val += 0.4
                factor = 0.98 + 0.02 * math.sin(self.pulse_val)
                new_size = int(350 * factor)
                try:
                    resized = self.original_image.resize((new_size, new_size), Image.Resampling.LANCZOS)
                    self.photo = ImageTk.PhotoImage(resized)
                    self.canvas.itemconfig(self.image_id, image=self.photo)
                except:
                    pass
            else:
                # Idle reset
                if abs(self.pulse_val) > 0.1:
                    self.pulse_val = 0
                    try:
                        self.photo = ImageTk.PhotoImage(self.original_image)
                        self.canvas.itemconfig(self.image_id, image=self.photo)
                    except:
                        pass
        
        self.root.after(50, self.animate)


def execute_system_command(cmd_text):
    """Executes a shell command or GUI action from the AI."""
    print(f"Executing: {cmd_text}")
    
    # Log to file for debugging
    try:
        with open("d:\\my-ai-assistant\\my-ai-assistant\\command_log.txt", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} - Executing: {cmd_text}\n")
    except:
        pass

    # Handle GUI Commands via PyAutoGUI
    if cmd_text.startswith("gui:"):
        action = cmd_text.split(":")[1].strip().lower()
        try:
            if action == "select_all":
                pyautogui.hotkey('ctrl', 'a')
            elif action == "delete":
                pyautogui.press('delete')
            elif action == "enter" or action == "open":
                pyautogui.press('enter')
            elif action == "close":
                pyautogui.hotkey('alt', 'f4')
            elif action == "copy":
                pyautogui.hotkey('ctrl', 'c')
            elif action == "cut":
                pyautogui.hotkey('ctrl', 'x')
            elif action == "paste":
                pyautogui.hotkey('ctrl', 'v')
            elif action == "back":
                pyautogui.hotkey('alt', 'left')
            else:
                print(f"Unknown GUI action: {action}")
        except Exception as e:
            print(f"GUI Error: {e}")
        return

    # Handle Standard Shell Commands
    try:
        subprocess.Popen(cmd_text, shell=True)
    except Exception as e:
        print(f"Command failed: {e}")
        try:
            with open("d:\\my-ai-assistant\\my-ai-assistant\\command_log.txt", "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} - ERROR: {e}\n")
        except:
            pass

def speak_worker(text, lang="en"):
    """
    Runs in a separate thread.
    Use gTTS for Urdu, pyttsx3 for English.
    """
    if lang == "ur":
        try:
            # Generate MP3
            tts = gTTS(text=text, lang='ur')
            filename = f"voice_{int(time.time())}.mp3"
            tts.save(filename)
            # Play
            playsound(filename)
            # Cleanup
            try:
                os.remove(filename)
            except:
                pass
        except Exception as e:
            print(f"Urdu TTS Error: {e}")
    else:
        # English SAPI5
        try:
            engine = pyttsx3.init()
            
            # ATTEMPT TO FIND FEMALE VOICE
            voices = engine.getProperty('voices')
            voice_found = False
            for v in voices:
                if "zira" in v.name.lower() or "eva" in v.name.lower():
                    engine.setProperty('voice', v.id)
                    voice_found = True
                    break
            
            # Fallback for female usually at index 1 in Windows
            if not voice_found and len(voices) > 1:
                 engine.setProperty('voice', voices[1].id)
            
            engine.setProperty("rate", 170)
            engine.setProperty("volume", 1.0)
            engine.say(text)
            engine.runAndWait()
        except Exception as e:
            print(f"TTS Worker Error: {e}")

def speak(text, force_urdu=False):
    print("Eva:", text)
    # Update GUI
    if gui_app:
        gui_app.start_speaking()
    
    # Check if muted
    # We still animate and show text, but skip audio if muted
    if VOICE_ENABLED:
        # Check language
        is_urdu = False
        if CURRENT_LANG == "ur-PK" or force_urdu:
            is_urdu = True
        
        has_urdu_chars = any('\u0600' <= c <= '\u06FF' for c in text)
        if has_urdu_chars:
            is_urdu = True

        clean_text = text
        if not is_urdu:
            clean_text = ''.join(c for c in text if c <= '\uFFFF')
        
        # Run TTS in a new thread but JOIN it so we wait for it to finish
        target_lang = "ur" if is_urdu else "en"
        
        t = Thread(target=speak_worker, args=(clean_text, target_lang))
        t.start()
        t.join()
    else:
        # If muted, maybe wait a bit to simulate reading time or just quick skip
        time.sleep(1)

    # Update GUI
    if gui_app:
        gui_app.stop_speaking()

def listen(timeout=7, phrase_time_limit=10):
    global CURRENT_LANG
    
    if gui_app: 
        status = f"Listening ({CURRENT_LANG})"
        if not VOICE_ENABLED: status += " [MUTED]"
        gui_app.set_status(status)
        gui_app.update_lang_display()
        gui_app.is_listening = True
    
    if sr is None:
        return None
    r = sr.Recognizer()
    try:
        mic = sr.Microphone()
    except:
        return None
    with mic as source:
        try:
            r.adjust_for_ambient_noise(source, duration=0.7)
            # print(f"Listening ({CURRENT_LANG})...") 
            # Non-blocking listen is hard with SR, but we set a short timeout
            # If nothing heard, it throws WaitTimeoutError
            audio = r.listen(source, timeout=2, phrase_time_limit=phrase_time_limit)
            
            # If we got audio
            if gui_app: 
                gui_app.set_status("Processing...")
                gui_app.is_listening = False
                
            # Recognize based on current language
            text = r.recognize_google(audio, language=CURRENT_LANG)
            print("You said:", text)
            return text
        except sr.WaitTimeoutError:
            if gui_app: gui_app.is_listening = False
            return None # Nothing heard
        except Exception:
            if gui_app: gui_app.is_listening = False
            return ""

def ollama_chat(messages, timeout=120):
    """Chat with local Ollama server. No API key needed! Auto-retries on failure."""
    
    MAX_RETRIES = 3
    
    # Truncate context to keep things fast
    if len(messages) > 7:
        truncated_list = [messages[0]] + messages[-6:]
    else:
        truncated_list = messages

    print(f"DEBUG: Sending {len(truncated_list)} messages to Ollama (Total history was {len(messages)})")

    payload = {
        "model": MODEL_NAME,
        "messages": truncated_list,
        "stream": False
    }
    
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            print(f"Ollama attempt {attempt}/{MAX_RETRIES}...")
            resp = requests.post(OLLAMA_URL, json=payload, timeout=timeout)
            data = resp.json()
            if "error" in data:
                print(f"Ollama Error: {data['error']}")
                return "Error: " + str(data['error'])
            content = data.get("message", {}).get("content", "I'm confused.")
            if "<think>" in content:
                content = content.split("</think>")[-1].strip()
            return content
        except requests.exceptions.ConnectionError:
            print(f"Connection failed (attempt {attempt}/{MAX_RETRIES}). Retrying in 2s...")
            if attempt == MAX_RETRIES:
                return "Cannot connect to Ollama. Please make sure Ollama is running."
            time.sleep(2)
        except requests.exceptions.ReadTimeout:
            print(f"Timeout (attempt {attempt}/{MAX_RETRIES}). Retrying...")
            if attempt == MAX_RETRIES:
                return "Response took too long. Please try a shorter question."
            time.sleep(2)
        except Exception as e:
            print(f"Ollama error (attempt {attempt}/{MAX_RETRIES}): {e}")
            if attempt == MAX_RETRIES:
                return "Connection Error. Retries exhausted."
            time.sleep(2)

def _chrome_options():
    opt = Options()
    opt.add_argument("--start-maximized")
    return opt

def play_on_youtube(query):
    try:
        service = Service(CHROMEDRIVER_PATH)
        driver = webdriver.Chrome(service=service, options=_chrome_options())
        driver.get("https://www.youtube.com/results?search_query=" + requests.utils.quote(query))
        wait = WebDriverWait(driver, 12)
        item = wait.until(EC.element_to_be_clickable((By.ID, "video-title")))
        item.click()
    except Exception as e:
        speak("Failed to play YouTube")

def web_search(query):
    try:
        params = {
            "engine": "google",
            "q": query,
            "api_key": SERPAPI_KEY,
            "num": 3
        }
        search = GoogleSearch(params)
        results = search.get_dict()
        answer = ""
        if "answer_box" in results and "answer" in results["answer_box"]:
            answer = results["answer_box"]["answer"]
        if not answer and "organic_results" in results:
            answer = results["organic_results"][0].get("snippet","")
        if answer:
            return answer
        return "No result found"
    except:
        return "Search failed"

def process_user_input(user_text, source="voice"):
    """
    Common logic for processing text from Voice OR Web.
    source: 'voice' or 'web'
    Output logic: If source is 'web', we put the text response in web_response_queue
    but STILL speak it (unless muted).
    """
    global CURRENT_LANG, VOICE_ENABLED
    
    lu = user_text.lower().strip()

    # Mute Commands
    if lu == "mute":
        VOICE_ENABLED = False
        if gui_app: 
            gui_app.set_status("Muted")
            gui_app.update_lang_display()
        print("Eva: [Muted]")
        if source == "web": web_response_queue.put("[Muted]")
        return
        
    if lu == "unmute" or lu == "speak":
        VOICE_ENABLED = True
        msg = "Voice enabled."
        speak(msg)
        if gui_app: gui_app.update_lang_display()
        if source == "web": web_response_queue.put(msg)
        return

    # Switch Language Commands
    if "switch to urdu" in lu or "speak urdu" in lu:
        CURRENT_LANG = "ur-PK"
        msg = "Setting language to Urdu."
        speak(msg, force_urdu=True)
        if gui_app: gui_app.update_lang_display()
        if source == "web": web_response_queue.put(msg)
        return
        
    if "switch to english" in lu or "speak english" in lu:
        CURRENT_LANG = "en-US"
        msg = "Setting language to English."
        speak(msg)
        if gui_app: gui_app.update_lang_display()
        if source == "web": web_response_queue.put(msg)
        return

    # Exit commands
    if lu in ("stop", "exit", "quit", "bye", "allah hafiz"):
        speak("Goodbye")
        if source == "web": web_response_queue.put("Goodbye")
        if gui_app: 
            try:
                gui_app.root.quit()
            except:
                pass
        SHUTDOWN_EVENT.set()
        os._exit(0)
        return
        
    # ---------- ask model --------------
    conversation.append({"role":"user","content":user_text})
    if gui_app: gui_app.set_status("Thinking...")
    
    resp = ollama_chat(conversation)
    
    # Parse for <cmd>...</cmd> using Regex
    commands_to_run = []
    speech_text = resp
    
    try:
        pattern = r"<cmd>(.*?)</cmd>"
        matches = re.finditer(pattern, resp, re.DOTALL)
        for match in matches:
            cmd_str = match.group(1).strip()
            if cmd_str:
                commands_to_run.append(cmd_str)
        
        # Remove the command tags from speech
        speech_text = re.sub(pattern, "", resp, flags=re.DOTALL)
    except Exception as e:
        print(f"Parsing Error: {e}")
        # Fallback to simple find if regex fails
        cmd_start = resp.find("<cmd>")
        cmd_end = resp.find("</cmd>")
        if cmd_start != -1 and cmd_end != -1:
            commands_to_run.append(resp[cmd_start+5:cmd_end].strip())
            speech_text = resp[:cmd_start] + resp[cmd_end+6:]
    
    conversation.append({"role":"assistant","content":resp})
    
    # If source was web, send the text back IMMEDIATELY (before speaking)
    if source == "web":
        web_response_queue.put(speech_text.strip())

    # Speak the verbal part
    if speech_text.strip():
        speak(speech_text.strip())

    # Execute the commands
    for cmd in commands_to_run:
        if gui_app: gui_app.set_status(f"Running: {cmd}")
        # Inform web user we are running command? Maybe append to text?
        execute_system_command(cmd)
        time.sleep(0.5)
        
    if gui_app: gui_app.set_status("Online")


def assistant_loop():
    global CURRENT_LANG, VOICE_ENABLED
    
    # Initial greeting
    time.sleep(2) # Wait for GUI
    speak("Hello! I am Eva. Online and ready.")
    
    while not SHUTDOWN_EVENT.is_set():
        # 1. Check for Web Input (Non-blocking check)
        try:
            # Check if there is something in the queue
            source, text = input_queue.get_nowait()
            if text:
                process_user_input(text, source=source)
                continue # Skip voice listen if we just processed a command
        except queue.Empty:
            pass

        # 2. Check for Voice Input (Short timeout to allow loop to cycle)
        # We modified listen() to timeout quickly (2s)
        try:
            voice_text = listen()
            if voice_text:
                process_user_input(voice_text, source="voice")
        except Exception as e:
            # print(f"Loop error: {e}")
            pass
        
        # Short sleep to prevent CPU hogging if listen returns immediately
        time.sleep(0.1)

def run_assistant_thread():
    time.sleep(1)
    assistant_loop()

if __name__ == "__main__":
    # Start Flask if available
    if FLASK_AVAILABLE:
        flask_thread = Thread(target=run_flask, daemon=True)
        flask_thread.start()

    # Create main window
    root = tk.Tk()
    gui_app = JarvisGUI(root)
    
    # Run assistant logic in background thread
    t = Thread(target=run_assistant_thread, daemon=True)
    t.start()
    
    # Run logic mainloop
    try:
        root.mainloop()
    except KeyboardInterrupt:
        SHUTDOWN_EVENT.set()
        os._exit(0)
