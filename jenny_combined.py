from flask import Flask, Response, jsonify
import cv2
import numpy as np
import socket
import time
import threading
import os

# === CONFIGURATION ===
IP_WEBCAM_URL = "http://192.168.43.48:8080/video"
PICO_IP = "192.168.43.105"
PICO_PORT = 1234
BRIGHTNESS_THRESHOLD = 40
OBSTACLE_AREA_THRESHOLD = 3000
FRAME_WIDTH_BLOCK_RATIO = 0.4
COMMAND_DELAY = 0.03  # 10ms between each command

# === CONNECT TO PICO OVER TCP ===
def connect_to_pico():
    try:
        s = socket.socket()
        s.connect((PICO_IP, PICO_PORT))
        print(f"✅ Connected to Pico at {PICO_IP}:{PICO_PORT}")
        return s
    except Exception as e:
        print(f"❌ Could not connect to Pico: {e}")
        return None

pico_socket = connect_to_pico()

# === VIDEO STREAM ===
class VideoStream:
    def __init__(self, src):
        self.cap = cv2.VideoCapture(src)
        self.lock = threading.Lock()
        self.frame = None
        self.grabbed = False
        self.stopped = False
        t = threading.Thread(target=self.update, daemon=True)
        t.start()

    def update(self):
        while not self.stopped:
            grabbed, frame = self.cap.read()
            with self.lock:
                self.grabbed, self.frame = grabbed, frame

    def read(self):
        with self.lock:
            if self.frame is not None:
                return self.frame.copy(), self.grabbed
            return None, False

    def stop(self):
        self.stopped = True
        self.cap.release()

# === FLASK APP ===
app = Flask(__name__)
vs = VideoStream(IP_WEBCAM_URL)

@app.route('/')
def index():
    return "🤖 Smart Robot Server Running"

@app.route('/video')
def video():
    def gen_frames():
        while True:
            frame, ok = vs.read()
            if not ok or frame is None:
                continue
            _, buffer = cv2.imencode('.jpg', frame)
            yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + buffer.tobytes() + b'\r\n')
    return Response(gen_frames(), mimetype='multipart/x-mixed-replace; boundary=frame')

import os
import time
from flask import jsonify

@app.route('/take_pic', methods=['GET'])
def take_pic():
    try:
        print("📸 /take_pic API called")
        img_url = IP_WEBCAM_URL  # use your config directly
        cap = cv2.VideoCapture(img_url)

        if not cap.isOpened():
            return jsonify({'status': 'fail', 'message': 'Could not open webcam. Is the IP camera running?'})

        time.sleep(1)
        for _ in range(5):  # warm-up
            ret, frame = cap.read()

        if not ret or frame is None:
            return jsonify({'status': 'fail', 'message': 'Failed to capture image from webcam.'})

        os.makedirs("static", exist_ok=True)
        filename = f"captured_{int(time.time())}.jpg"
        filepath = os.path.join("static", filename)
        success = cv2.imwrite(filepath, frame)
        cap.release()

        if success:
            host_ip = socket.gethostbyname(socket.gethostname())
            image_url = f"http://{host_ip}:5000/static/{filename}"
            print(f"✅ Image saved at {filepath} and served at {image_url}")
            return jsonify({'status': 'success', 'image_url': image_url})
        else:
            return jsonify({'status': 'fail', 'message': 'Failed to save image'})
    except Exception as e:
        return jsonify({'status': 'fail', 'message': str(e)})
    
@app.route('/close_cam', methods=['GET'])
def close_cam():
    try:
        vs.stop()
        return jsonify({'status': 'success', 'message': 'Camera closed successfully'})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)})

# === SEND COMMAND TO PICO ===
def send_to_pico(cmd):
    global pico_socket
    if pico_socket:
        try:
            pico_socket.send(cmd.encode())
            time.sleep(COMMAND_DELAY)
        except Exception as e:
            print(f"⚠ Error sending to Pico: {e}")
            pico_socket.close()
            pico_socket = None  # 🚫 Don't reconnect automatically

#jenny

import os
import google.generativeai as genai
import pyttsx3
import speech_recognition as sr
import requests
import json
import time
from datetime import datetime, timedelta
import threading
import pygame
import cv2
import subprocess
import re
import collections
import smtplib 
import ssl 
import pywhatkit as kit 
import pandas as pd
from email.message import EmailMessage
import webbrowser
import dateparser # Keep dateparser for more complex date parsing in AddTask
from dotenv import load_dotenv # Import for python-dotenv

# Load environment variables from .env file (if using python-dotenv)
# Make sure you have a .env file in the same directory as this script
# and it contains: GEMINI_API_KEY="YOUR_ACTUAL_GEMINI_API_KEY_HERE"
load_dotenv()

# --- Global Configurations and Data ---
ASSISTANT_NAME = "jenny"
DEFAULT_LOCATION = "Andhra Pradesh, India" # Your desired default location

# --- API Tokens ---
LOCATIONIQ_TOKEN = "pk.6001f741ed729bbffea17ecbe4564ad8" # Your LocationIQ Token

# IMPORTANT: Retrieve Gemini API Key from environment variable
GEMINI_API_KEY = "AIzaSyDfRwjgVOZe8r7tCy8P0n46rpPNr0E7wO4"

if not GEMINI_API_KEY:
    print("Error: GEMINI_API_KEY environment variable not set.")
    print("Please set it before running the script. (e.g., export GEMINI_API_KEY='YOUR_KEY' on Linux/macOS, or set GEMINI_API_KEY='YOUR_KEY' on Windows CMD/PowerShell)")
    exit() # Exit if the key is not found

genai.configure(api_key=GEMINI_API_KEY)

tasks_schedule = collections.deque()
reminders_active = {}
whatsapp_reminders_sent = set() # To track if a WhatsApp reminder has been sent for a task

task_id_counter = 0
user_profile = {}
USER_PROFILE_FILE = "user_profile.json"
TASKS_EXCEL_FILE = "jenny_tasks.xlsx" # Excel file for tasks

# --- Pygame Mixer Initialization for Alerts ---
try:
    pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
except pygame.error as e:
    print(f"Error initializing Pygame mixer: {e}")

# --- Engine and Voice Configuration ---
engine = pyttsx3.init()

# Try to set a female voice
try:
    voices = engine.getProperty('voices')
    # On Windows, index 0 is usually male, 1 is female. On Linux/macOS, it might vary.
    # You might need to experiment with `voices[i].id` to find the desired voice.
    # You can print them to see: `for voice in voices: print(voice.id, voice.name)`
    engine.setProperty('voice', voices[1].id) # Attempt to set female voice
except IndexError:
    print("Female voice not found at index 1, using default voice.")
except Exception as e:
    print(f"Error setting voice: {e}, using default.")

# --- LLM Instruction and Model Setup ---
instruction2llm = f'''
You are {ASSISTANT_NAME}, a helpful and knowledgeable AI assistant.
Your primary goal is to assist the user by either executing specific functions or by answering general knowledge questions.

*IF* the user's request clearly and unambiguously maps to one of the following predefined functions, generate a JSON object in the specified format.
*OTHERWISE (for all other general questions, conversational input, or when a function is not clearly requested), provide a direct, natural language answer based on your knowledge.* Do NOT use JSON for general answers.

JSON Format for Functions:
{{"module": "function_name", "parameters": {{"param1": "value1", "param2": "value2"}}, "parameter_count": N, "success": true, "description": "brief description of action"}}
If a function requires parameters not provided, or if the function request is unclear, respond in natural language asking for clarification or stating the limitation.

Available Modules (and their expected JSON parameters):
1. "weather": For fetching weather information. Parameters: {{"location": "city_name"}}.
2. "time_location": For getting the current time. Parameters: {{"location": "city_name"}} (optional, defaults to "{DEFAULT_LOCATION}").
3. "Jokes": For telling a joke. Parameters: {{}}.
4. "Timer": For setting a countdown timer. Parameters: {{"duration": "e.g., 5 minutes", "unit": "minutes/seconds"}}.
5. "TakePicture": For taking a picture using the webcam. Parameters: {{}}.
6. "VoiceControl": For opening or closing applications. Parameters: {{"action": "open/close", "device_name": "chrome/calculator/notepad"}}.
7. "AddTask": For adding a new task to your schedule. Parameters: {{"task": "task description", "time": "time for reminder, e.g., 5 PM, tomorrow 9 AM, in 30 minutes"}}.
8. "ListTasks": For listing current scheduled tasks. Parameters: {{}}.
9. "CancelTask": For canceling a scheduled task. Parameters: {{"task_id": "ID of the task to cancel"}}.
10. "CurrentLocation": For telling your default configured location or fetching precise location. Parameters: {{}}.
11. "SendTasksToEmail": For sending the current task list to the user's registered email. Parameters: {{}}.
12. "SendTasksToWhatsApp": For sending the current task list to the user's registered WhatsApp number. Parameters: {{}}.
13. "SendSMS": For sending an SMS message. Parameters: {{"number": "phone_number", "message": "text_message"}} (NOTE: Requires integration with a third-party SMS API like Twilio/Vonage).
14. "OpenCamera": For opening the camera feed. Parameters: {{}}.
15. "CloseCamera": For Closing the camera feed. Parameters: {{}}.

Examples for JSON responses for functions:
- User: "What's the weather in London?" -> {{"module": "weather", "parameters": {{"location": "London"}}, "parameter_count": 1, "success": true, "description": "Fetching weather for London."}}
- User: "Set a timer for 10 minutes." -> {{"module": "Timer", "parameters": {{"duration": "10 minutes", "unit": "minutes"}}, "parameter_count": 2, "success": true, "description": "Setting a timer for 10 minutes."}}
- User: "Send my tasks to email." -> {{"module": "SendTasksToEmail", "parameters": {{}}, "parameter_count": 0, "success": true, "description": "Preparing to send tasks to email."}}
- User: "Send a text to 1234567890 saying hello." -> {{"module": "SendSMS", "parameters": {{"number": "1234567890", "message": "hello"}}, "parameter_count": 2, "success": true, "description": "Preparing to send SMS."}}

Examples for natural language responses (NO JSON):
- User: "Who is the Prime Minister of India?" -> "The current Prime Minister of India is Narendra Modi."
- User: "What is the capital of France?" -> "The capital of France is Paris."
- User: "Tell me about yourself." -> "I am {ASSISTANT_NAME}, a large language model, trained by Google."
- User: "What can you do for me?" -> "I can help you with a variety of tasks, such as setting reminders, telling jokes, providing weather updates, and answering general knowledge questions. Just tell me what you need!"
- User: "Hello Jarvis." -> "Hello! How can I help you today?"
- User: "What is the date today?" -> "Today's date is...."
- User: "What was the date yesterday?" -> "Yesterday's date was...."
- User: "What will be the date tomorrow?" -> "Tomorrow's date will be..."
'''


generation_config = {
    "temperature": 0.7,
    "top_p": 0.95,
    "max_output_tokens": 8192,
    "response_mime_type": "text/plain",
}

safety_settings = [
    {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_MEDIUM_AND_ABOVE"},
]

model = genai.GenerativeModel(
    model_name="gemini-1.5-flash-latest",
    safety_settings=safety_settings,
    generation_config=generation_config,
)
speak_lock = threading.Lock()

# --- Text-to-Speech Helper ---
def speak(text):
    with speak_lock:
        try:
            print(f"Jenny (speaking): {text}")
            engine.say(text)
            engine.runAndWait()
        except RuntimeError as e:
            print("⚠️ Speak error:", e)


# --- Speech Recognition Function (Online - Google Web Speech API) ---
def recognize_speech():
    """Listens for user's speech input and converts it to text using Google Web Speech API."""
    recognizer = sr.Recognizer()
    mic = sr.Microphone()
    with mic as source:
        recognizer.adjust_for_ambient_noise(source)
        try:
            print("Listening for command...")
            audio = recognizer.listen(source, timeout=5, phrase_time_limit=10)
        except sr.WaitTimeoutError:
            return ""

    try:
        print("Recognizing speech...")
        text = recognizer.recognize_google(audio)
        print(f"You said: {text}")
        return text
    except sr.UnknownValueError:
        return ""
    except sr.RequestError as e:
        print(f"Speech recognition service unavailable: {e}")
        return ""
def handle_robot_voice_command():
    speak("Robot control mode started. Say a command like forward, backward, left, right, or stop. Say 'exit' to leave robot control.")

    while True:
        command = recognize_speech().lower()

        if not command:
            speak("I didn't catch that. Please say the robot command again.")
            continue

        if "forward" in command:
            send_to_pico('F')
            speak("Moving forward")
        elif "back" in command or "backward" in command:
            send_to_pico('B')
            speak("Moving backward")
        elif "left" in command:
            send_to_pico('L')
            speak("Turning left")
        elif "right" in command:
            send_to_pico('R')
            speak("Turning right")
        elif "stop" in command:
            send_to_pico('S')
            speak("Stopping")
        elif "exit" in command or "quit" in command:
            speak("Exiting robot control mode.")
            send_to_pico('S')
            break
        else:
            speak("That command is not recognized for robot control.")

# --- Helper Function for Timer Completion ---
def play_time_up_message():
    """Plays an audio message when the timer finishes."""
    speak("Time's up!")
    print("Timer finished!")

# --- Reminder and Task Functions ---
def parse_time_from_natural_language(time_str):
    """
    Parses a natural language time string into a datetime object.
    Uses dateparser for robustness, with specific handling for "today/tomorrow/yesterday"
    and relative times.
    """
    now = datetime.now()
    time_str_lower = time_str.lower()

    # Prioritize specific "today", "tomorrow", "yesterday" if time is relative
    # For tasks, we want future dates. dateparser handles this well with settings.
    settings = {'PREFER_DATES_FROM': 'future', 'RELATIVE_BASE': now}
    
    # dateparser is quite robust, let it handle most cases
    parsed_time = dateparser.parse(time_str, settings=settings)
    
    # If dateparser fails, or returns something in the distant past/future not intended
    if parsed_time is None:
        print(f"DEBUG: dateparser could not parse: '{time_str}'. Trying basic relative/absolute patterns.")

        # Manual handling for "in X minutes/hours"
        match_relative = re.search(r"in (\d+)\s*(minute|hour)s?", time_str_lower)
        if match_relative:
            value = int(match_relative.group(1))
            unit = match_relative.group(2)
            if "minute" in unit: 
                return now + timedelta(minutes=value)
            elif "hour" in unit: 
                return now + timedelta(hours=value)

        # Simple "tomorrow", "today", "tonight" with implied time
        if "tomorrow" in time_str_lower:
            return now.replace(hour=9, minute=0, second=0, microsecond=0) + timedelta(days=1) # Default to 9 AM tomorrow
        elif "today" in time_str_lower:
            # If "today" is mentioned, and time is in past, still return today for parsing clarity,
            # then the AddTask module will handle past time logic.
            return now.replace(hour=now.hour, minute=now.minute, second=0, microsecond=0)
        elif "tonight" in time_str_lower:
            # Assume 8 PM if not specified and currently earlier than 8 PM
            if now.hour < 20:
                return now.replace(hour=20, minute=0, second=0, microsecond=0)
            else: # If already past 8 PM, assume tomorrow night
                return now.replace(hour=20, minute=0, second=0, microsecond=0) + timedelta(days=1)


    # If dateparser succeeded, but the time is in the past for "today" (e.g. "set reminder for 9 AM" at 10 AM)
    # dateparser with PREFER_DATES_FROM: 'future' should largely handle this, but an extra check for safety.
    if parsed_time and parsed_time <= now and ("tomorrow" not in time_str_lower) and ("next" not in time_str_lower):
        # If it's a specific time that's already passed *today*, assume next day
        if parsed_time.date() == now.date() and parsed_time.time() <= now.time():
            parsed_time += timedelta(days=1)
            print(f"DEBUG: Adjusted parsed time for next day due to past time today: {parsed_time}")
            
    print(f"DEBUG: Final parsed time by dateparser/logic: {parsed_time}")
    return parsed_time


def set_reminder(task_id, task_description, reminder_time):
    """Sets a reminder using threading.Timer."""
    time_to_wait = (reminder_time - datetime.now()).total_seconds()
    if time_to_wait <= 0:
        speak(f"The time for '{task_description}' is already in the past or now. I cannot set a reminder for a past time.")
        return

    speak(f"Okay, I've scheduled a reminder for '{task_description}' at {reminder_time.strftime('%I:%M %p on %Y-%m-%d')}.")
    timer = threading.Timer(time_to_wait, lambda: remind_user(task_id, task_description))
    timer.daemon = True # Allow main program to exit even if timer is running
    timer.start()
    reminders_active[task_id] = timer # Store the timer object

def remind_user(task_id, task_description):
    """Function called when a reminder timer goes off."""
    speak(f"Reminder: It's time to {task_description}.")
    if task_id in reminders_active:
        del reminders_active[task_id] # Remove the completed reminder

# --- Webcam Picture Function ---
def take_picture():
    """Captures an image from the webcam and saves it."""
    try:
        img_url="http://192.168.43.48:8080/video"
        cap = cv2.VideoCapture(img_url)
        if not cap.isOpened():
            return {"error": "Could not open webcam. Make sure it's connected and not in use.", "success": False}

        ret, frame = cap.read() # Read a frame from the camera
        if not ret:
            return {"error": "Failed to capture image from webcam.", "success": False}

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"picture_{timestamp}.jpg"
        cv2.imwrite(filename, frame) # Save the frame as a JPG

        cap.release() # Release the webcam

        try:
            os.startfile(filename) # For Windows
        except AttributeError:
            subprocess.Popen(['xdg-open', filename]) # For Linux
        except Exception as e:
            print(f"Could not open the picture automatically: {e}")

        return {"success": True, "filename": filename, "description": f"Picture saved as {filename} and opened."}
    except Exception as e:
        return {"error": f"An error occurred while taking picture: {e}", "success": False}

import threading
# Global control flag
camera_running = False
camera_thread = None

def camera_thread_func():
    """Function that handles camera feed."""
    global camera_running
    img_url="http://192.168.43.48:8080/video"
    cap = cv2.VideoCapture(img_url)

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1200)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 600)
    if not cap.isOpened():
        print("Error: Could not open webcam.")
        camera_running = False
        return

    while camera_running:
        ret, frame = cap.read()
        if not ret:
            print("Error: Failed to read frame from webcam.")
            break
        cv2.imshow("Camera Feed (Press 'q' to Quit)", frame)

        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    cap.release()
    cv2.destroyAllWindows()
    camera_running = False
    
def open_camera():
    """Starts the camera feed in a separate thread."""
    global camera_running, camera_thread
    try:
        if camera_running:
            return {"success": True, "description": "Camera already running."}

        camera_running = True
        camera_thread = threading.Thread(target=camera_thread_func, daemon=True)
        camera_thread.start()
        return {"success": True, "description": "Camera feed started. Press 'q' or say 'Close Camera' to stop it."}
    except Exception as e:
        return {"error": f"An error occurred while opening camera: {e}", "success": False}
def close_camera():
    """Stops the camera feed thread."""
    global camera_running
    try:
        if not camera_running:
            return {"error": "Camera is not running."}

        camera_running = False  # This will signal the thread to stop
        return {"success": True, "message": "Camera closing signal sent."}
    except Exception as e:
        return {"error": str(e)}

# --- Excel Task Management ---
def save_tasks_to_excel():
    global tasks_schedule
    data = []
    for task in tasks_schedule:
        # Convert datetime objects to string for Excel compatibility
        data.append([task['id'], task['task'], task['time'].strftime("%Y-%m-%d %H:%M:%S")])
    
    df = pd.DataFrame(data, columns=['ID', 'Task', 'Time'])
    try:
        df.to_excel(TASKS_EXCEL_FILE, index=False)
        print(f"Tasks saved to {TASKS_EXCEL_FILE}")
    except Exception as e:
        print(f"Error saving tasks to Excel: {e}")

def load_tasks_from_excel():
    global tasks_schedule, task_id_counter
    tasks_schedule.clear()
    task_id_counter = 0 # Reset counter on load
    if os.path.exists(TASKS_EXCEL_FILE):
        try:
            df = pd.read_excel(TASKS_EXCEL_FILE)
            if not df.empty:
                for index, row in df.iterrows():
                    # Ensure column names match and types are handled
                    task_id = int(row['ID'])
                    task_desc = str(row['Task'])
                    # Convert string back to datetime object
                    task_time = datetime.strptime(str(row['Time']), "%Y-%m-%d %H:%M:%S")
                    
                    if task_time > datetime.now(): # Only load future tasks
                        tasks_schedule.append({"id": task_id, "task": task_desc, "time": task_time})
                        if task_id > task_id_counter:
                            task_id_counter = task_id # Update counter to max existing ID
            print(f"Tasks loaded from {TASKS_EXCEL_FILE}")
            # Re-schedule in-memory Python reminders for loaded tasks
            for task in tasks_schedule:
                set_reminder(task['id'], task['task'], task['time'])

        except Exception as e:
            print(f"Error loading tasks from Excel: {e}")
    else:
        print(f"No {TASKS_EXCEL_FILE} found. Starting with empty task list.")

# --- Conceptual SMS Sending Function ---
def send_sms(number, message):
    """
    Conceptual function to send SMS.
    NOTE: This requires integration with a third-party SMS API (e.g., Twilio, Vonage, Nexmo).
    You would need to sign up for one of these services, get an API key, and write
    the actual API call logic here.
    """
    print(f"DEBUG: Attempting to send SMS to {number}: '{message}'")
    
    # --- EXAMPLE (Conceptual Twilio API Call) ---
    # from twilio.rest import Client
    # account_sid = os.environ.get("TWILIO_ACCOUNT_SID")
    # auth_token = os.environ.get("TWILIO_AUTH_TOKEN")
    # twilio_phone_number = os.environ.get("TWILIO_PHONE_NUMBER") # Your Twilio number
    #
    # if not all([account_sid, auth_token, twilio_phone_number]):
    #     return {"error": "SMS service not configured (Twilio credentials missing).", "success": False}
    #
    # try:
    #     client = Client(account_sid, auth_token)
    #     message_sent = client.messages.create(
    #         to=number,
    #         from_=twilio_phone_number,
    #         body=message
    #     )
    #     return {"description": f"SMS sent to {number}. Message SID: {message_sent.sid}", "success": True}
    # except Exception as e:
    #     return {"error": f"Failed to send SMS via Twilio: {e}", "success": False}
    # --- END EXAMPLE ---

    return {"error": "SMS sending is not configured. Please integrate with a service like Twilio or Vonage.", "success": False}


# --- API Request Handling Function ---
def handle_api_request(json_response):
    """Processes the JSON response from the LLM and executes corresponding actions."""
    global task_id_counter

    module = json_response.get("module")
    parameters = json_response.get("parameters", {})

    if module == "weather":
        location = parameters.get("location")
        if not location:
            return {"error": "Location not provided for weather request. Please specify a city.", "success": False}

        api_key = "c4d75ba85c3f7779f59eb2d94afa9950" # Your OpenWeatherMap API key (re-added for clarity)
        url = f"http://api.openweathermap.org/data/2.5/weather?q={location}&appid={api_key}&units=metric"
        try:
            response = requests.get(url).json()
            if response.get("cod") != 200:
                return {"error": response.get("message", "Error fetching weather data. Please check the city name."), "success": False}

            weather = response["weather"][0]["description"]
            temperature = response["main"]["temp"]
            humidity = response["main"]["humidity"]
            wind_speed = response["wind"]["speed"]

            weather_info = (
                f"Current weather in {location}: {weather}. "
                f"Temperature: {temperature}°C, "
                f"Humidity: {humidity}%, "
                f"Wind Speed: {wind_speed} meters per second."
            )
            return {"weather_info": weather_info, "success": True}
        except requests.exceptions.ConnectionError:
            return {"error": "I cannot connect to the weather service right now. Please check your internet connection.", "success": False}
        except Exception as e:
            return {"error": f"An unexpected error occurred while fetching weather: {e}", "success": False}

    elif module in ["time_location", "time_finder"]:
        location = parameters.get("location", DEFAULT_LOCATION)
        current_time = datetime.now().strftime("%I:%M %p")
        return {"time": f"The current time in {location} is {current_time}", "success": True}

    elif module == "Jokes":
        url = "https://v2.jokeapi.dev/joke/Any?blacklistFlags=nsfw,religious,political,racist,sexist,explicit"
        try:
            response = requests.get(url).json()
            if response.get("error"):
                return {"error": "I am having trouble fetching a joke at the moment. Please try again later.", "success": False}

            if response["type"] == "single":
                joke = response["joke"]
            else:
                joke = f"{response['setup']} ... {response['delivery']}"
            return {"joke": joke, "success": True}
        except requests.exceptions.ConnectionError:
            return {"error": "I cannot connect to the joke service right now. Please check your internet connection.", "success": False}
        except Exception as e:
            return {"error": f"An unexpected error occurred while fetching a joke: {e}", "success": False}

    elif module == "Timer":
        duration_str = parameters.get("duration")
        if not duration_str:
            return {"error": "Please provide the duration for the timer, like '5 minutes' or '30 seconds'.", "success": False}
        try:
            match = re.match(r'(\d+)\s*(minute|second)s?', duration_str, re.IGNORECASE)
            if not match:
                return {"error": "I could not understand the duration format. Please use 'X minutes' or 'X seconds'.", "success": False}

            value = int(match.group(1))
            unit = match_relative.group(2).lower() # Corrected from match_relative

            seconds = 0
            if unit.startswith("minute"):
                seconds = value * 60
            elif unit.startswith("second"):
                seconds = value
            else:
                return {"error": "Invalid duration unit. Please use 'minutes' or 'seconds'.", "success": False}

            if seconds <= 0:
                return {"error": "The timer duration must be a positive number.", "success": False}

            threading.Timer(seconds, play_time_up_message).start()

            minutes_display = ""
            if seconds >= 60:
                minutes_display = f"{seconds // 60} minutes and "
            seconds_display = f"{seconds % 60} seconds" if (seconds % 60) > 0 or seconds < 60 else ""
            if not seconds_display and minutes_display:
                 seconds_display = "0 seconds"

            return {"timer": seconds, "description": f"Timer set for {minutes_display}{seconds_display.strip()}.", "success": True}

        except (IndexError, ValueError):
            return {"error": "There was an issue processing the timer duration. Please try again.", "success": False}

    elif module == "TakePicture":
        speak("Certainly, I'll take a picture now. Please look at the camera.")
        response = take_picture()
        response["success"] = response.get("error") is None
        if not response["success"]:
            speak(f"I encountered an error taking the picture: {response['error']}")
        return response
    elif module == "OpenCamera":
        speak("Wait a moment! I will open the camera now...")
        response = open_camera()
        success_flag = "error" not in response
        response["success"] = success_flag
        if not success_flag:
            speak(f"I encountered an error opening the camera: {response.get('error', 'unknown error')}")
        return response
    elif module == "Register New User":
        speak("Wait a moment! I will open the camera now...")
        response = open_camera()
        success_flag = "error" not in response
        response["success"] = success_flag
        if not success_flag:
            speak(f"I encountered an error opening the camera: {response.get('error', 'unknown error')}")
        return response
    elif module == "CloseCamera":
        speak("Closing the camera now, please wait...")
        response = close_camera()
        success_flag = "error" not in response
        response["success"] = success_flag
        if not success_flag:
            speak(f"I encountered an error closing the camera: {response.get('error', 'unknown error')}")
        else:
            speak("Camera closed successfully.")
        return response

    elif module == "VoiceControl":
        device_name = parameters.get("device_name")
        action = parameters.get("action")
        response = {"module": "VoiceControl", "parameters": parameters, "parameter_count": len(parameters), "success": True}

        if action and action.lower() == "open":
            if not device_name:
                return {"error": "Please specify which application you wish to open.", "success": False}
            try:
                # Common applications have .exe, try to append if not present
                if not device_name.lower().endswith(".exe"):
                    device_name_with_ext = f"{device_name}.exe"
                else:
                    device_name_with_ext = device_name
                subprocess.Popen([device_name_with_ext])
                response["description"] = f"Opening {device_name.replace('.exe', '')}."
            except FileNotFoundError:
                response["error"] = f"I'm sorry, I cannot find an application named {device_name.replace('.exe', '')} to open."
                response["success"] = False
            except Exception as e:
                response["error"] = f"An unexpected error occurred while trying to open {device_name.replace('.exe', '')}: {e}"
                response["success"] = False
        elif action and action.lower() == "close":
            if not device_name:
                return {"error": "Please specify which application you wish to close.", "success": False}
            try:
                # Common applications have .exe, try to append if not present
                if not device_name.lower().endswith(".exe"):
                    device_name_with_ext = f"{device_name}.exe"
                else:
                    device_name_with_ext = device_name
                subprocess.Popen(["taskkill", "/IM", device_name_with_ext, "/F"])
                response["description"] = f"Closing {device_name.replace('.exe', '')}."
            except Exception:
                response["error"] = f"I'm sorry, I couldn't close {device_name.replace('.exe', '')}. It might not be running or the command failed."
                response["success"] = False
        else:
            return {"error": "I did not recognize the action. Please say 'open' or 'close'.", "success": False}

        return response

    elif module == "AddTask":
        task_description = parameters.get("task")
        time_str = parameters.get("time")
        if not task_description or not time_str:
            return {"error": "Please provide both the task description and a specific time for the reminder.", "success": False}

        reminder_time = parse_time_from_natural_language(time_str)
        if not reminder_time:
            return {"error": f"I couldn't understand the time you provided: '{time_str}'. Please try a more specific format, like '4 PM today', 'tomorrow at 9 AM', or 'in 30 minutes'.", "success": False}

        global task_id_counter
        task_id_counter += 1
        new_task = {"id": task_id_counter, "task": task_description, "time": reminder_time}
        tasks_schedule.append(new_task)
        save_tasks_to_excel() # Save to Excel after adding a task
        set_reminder(task_id_counter, task_description, reminder_time) # Set Python reminder
        return {"description": f"Task '{task_description}' added to your schedule for {reminder_time.strftime('%I:%M %p on %Y-%m-%d')}. Task ID: {task_id_counter}", "success": True}

    elif module == "ListTasks":
        if not tasks_schedule:
            return {"description": "You currently have no tasks scheduled.", "success": True}
        
        current_time = datetime.now()
        upcoming_tasks_list = [t for t in tasks_schedule if t["time"] > current_time]
        
        if not upcoming_tasks_list:
            return {"description": "You have no upcoming tasks.", "success": True}

        task_list_str = "Here are your upcoming tasks:\n"
        for i, task in enumerate(sorted(upcoming_tasks_list, key=lambda x: x['time'])):
            task_list_str += f"{i+1}. Task ID {task['id']}: {task['task']} at {task['time'].strftime('%I:%M %p on %Y-%m-%d')}.\n"
        return {"description": task_list_str, "success": True}

    elif module == "CancelTask":
        task_id = parameters.get("task_id")
        if task_id is None:
            return {"error": "Please provide the ID of the task you wish to cancel.", "success": False}
        
        try:
            task_id = int(task_id)
        except ValueError:
            return {"error": "The task ID must be a number.", "success": False}

        task_found = False
        new_tasks_schedule = collections.deque()
        removed_task_description = ""

        for task in tasks_schedule:
            if task["id"] == task_id:
                removed_task_description = task["task"]
                task_found = True
                if task_id in reminders_active:
                    reminders_active[task_id].cancel()
                    del reminders_active[task_id]
                # Also remove from WhatsApp sent tracking if it was scheduled for sending
                if task_id in whatsapp_reminders_sent:
                    whatsapp_reminders_sent.remove(task_id)
            else:
                new_tasks_schedule.append(task)
        
        tasks_schedule.clear()
        tasks_schedule.extend(new_tasks_schedule)
        save_tasks_to_excel() # Save to Excel after canceling a task

        if task_found:
            return {"description": f"Task '{removed_task_description}' (ID {task_id}) has been canceled.", "success": True}
        else:
            return {"error": f"I could not find a task with ID {task_id}.", "success": False}

    elif module == "CurrentLocation":
        # Using LocationIQ for precise location
        latitude = None
        longitude = None
        try:
            # Attempt to get IP-based location first (less precise but common fallback)
            ip_response = requests.get("http://ip-api.com/json/").json()
            latitude = ip_response.get("lat")
            longitude = ip_response.get("lon")
        except requests.exceptions.ConnectionError:
            speak("I am unable to get a precise location due to a network issue. Falling back to default.")
            return {"description": f"I am currently configured to operate from {DEFAULT_LOCATION}.", "success": True}
        except Exception as e:
            speak(f"An error occurred while trying to get IP location: {e}. Falling back to default.")
            return {"description": f"I am currently configured to operate from {DEFAULT_LOCATION}.", "success": True}

        if latitude and longitude and LOCATIONIQ_TOKEN:
            try:
                # LocationIQ reverse geocoding
                loc_url = f"https://us1.locationiq.com/v1/reverse.php?key={LOCATIONIQ_TOKEN}&lat={latitude}&lon={longitude}&format=json"
                loc_response = requests.get(loc_url).json()
                address = loc_response.get("address", {})
                
                # Construct a readable address
                display_address = []
                if "road" in address: display_address.append(address["road"])
                if "suburb" in address: display_address.append(address["suburb"])
                if "city" in address: display_address.append(address["city"])
                elif "town" in address: display_address.append(address["town"])
                elif "village" in address: display_address.append(address["village"])
                if "state" in address: display_address.append(address["state"])
                if "postcode" in address: display_address.append(address["postcode"])
                if "country" in address: display_address.append(address["country"])
                
                if display_address:
                    return {"description": f"Based on your IP address, your approximate location is: {', '.join(display_address)}.", "success": True}
                else:
                    return {"description": f"I found coordinates, but could not resolve a detailed address. Your approximate coordinates are Latitude: {latitude}, Longitude: {longitude}.", "success": True}
            except requests.exceptions.ConnectionError:
                return {"error": "I cannot connect to the location service right now. Please check your internet connection.", "success": False}
            except Exception as e:
                return {"error": f"An error occurred while fetching precise location: {e}", "success": False}
        else:
            return {"description": f"I am configured for {DEFAULT_LOCATION}. To get your precise location, ensure LocationIQ token is valid and internet is available.", "success": True}

    elif module == "SendTasksToEmail":
        if not user_profile.get("email"):
            return {"error": "I don't have your email address registered. Please provide it during signup.", "success": False}
        
        email_address = user_profile["email"]
    
        if not tasks_schedule:
            return {"description": f"You have no tasks to send to {email_address}.", "success": True}

        email_content = get_tasks_as_string()

        try:
            sender_email = "sagarkanulla27@gmail.com"
            sender_password = "xjwgqffcxmyrqmxa"  # App password (✅ no spaces)

            context = ssl.create_default_context()

            with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=context) as server:
                server.login(sender_email, sender_password)
                message = f"Subject: Your {ASSISTANT_NAME} Tasks Update\n\n{email_content}"
                server.sendmail(sender_email, email_address, message)

            return {"description": f"Your tasks have been sent to {email_address}.", "success": True}

        except smtplib.SMTPAuthenticationError:
            return {"error": "Failed to authenticate with email server. Please check your email credentials or App Password.", "success": False}
        except Exception as e:
            return {"error": f"An error occurred while sending email: {e}. Please ensure you have configured your sender email and password correctly.", "success": False}

    elif module == "SendTasksToWhatsApp":
        whatsapp_number = user_profile.get("whatsapp_number", "").replace(" ", "")
    
        if not whatsapp_number or not whatsapp_number.startswith("+"):
            speak("I don't have a valid WhatsApp number in your profile.")
            return {"error": "No WhatsApp number found in profile.", "success": False}

    # Example task message
        task_message = get_pending_tasks_text()
        if not task_message:
            task_message = "You have no tasks right now. Enjoy your day!"

        message_text = f"Hello {user_profile.get('name', 'friend')}! Here are your tasks:\n\n{task_message}"

        try:
            speak(f"Sending your tasks to WhatsApp number {whatsapp_number}. Opening browser...")
            kit.sendwhatmsg_instantly(
            phone_no=whatsapp_number,
            message=message_text,
            wait_time=20,
            tab_close=True,
            close_time=5
            )
            speak("Tasks have been sent to your WhatsApp.")
            return {"success": True}
        except Exception as e:
            error_msg = f"Failed to send WhatsApp message: {e}"
            speak(error_msg)
        return {"error": error_msg, "success": False}

    elif module == "SendSMS":
        number = parameters.get("number")
        message = parameters.get("message")
        if not number or not message:
            return {"error": "Please provide both the recipient number and the message for the SMS.", "success": False}
        
        # Call the conceptual send_sms function
        result = send_sms(number, message)
        if result["success"]:
            speak(result["description"])
        else:
            speak(result["error"])
        return result

    else:
        return {"error": "I am sorry, I am not capable of performing that specific request at this time.", "success": False}

def get_pending_tasks_text():
    """Returns a simple text list of upcoming tasks for WhatsApp message."""
    if not tasks_schedule:
        return "You currently have no tasks scheduled."

    current_time = datetime.now()
    upcoming_tasks = [t for t in tasks_schedule if t["time"] > current_time]

    if not upcoming_tasks:
        return "You have no upcoming tasks."

    message = ""
    for i, task in enumerate(sorted(upcoming_tasks, key=lambda x: x["time"])):
        message += f"{i+1}. {task['task']} at {task['time'].strftime('%I:%M %p on %Y-%m-%d')}\n"
    return message.strip()


def get_tasks_as_string(for_whatsapp=False):
    """Formats the task list for email or WhatsApp."""
    if not tasks_schedule:
        return "You currently have no tasks scheduled."
    
    current_time = datetime.now()
    upcoming_tasks_list = [t for t in tasks_schedule if t["time"] > current_time]
    
    if not upcoming_tasks_list:
        return "You have no upcoming tasks."

    task_list_str = "Your Upcoming Tasks:\n" if not for_whatsapp else "Your Upcoming Tasks:\n"
    for i, task in enumerate(sorted(upcoming_tasks_list, key=lambda x: x['time'])):
        task_list_str += f"{i+1}. {task['task']} at {task['time'].strftime('%I:%M %p on %Y-%m-%d')}.\n"
    return task_list_str.strip()


# --- User Profile Management ---
def load_user_profile():
    global user_profile
    if os.path.exists(USER_PROFILE_FILE):
        try:
            with open(USER_PROFILE_FILE, "r") as f:
                user_profile = json.load(f)
            print("User profile loaded successfully.")
            return True
        except json.JSONDecodeError:
            print(f"Error: Could not decode JSON from {USER_PROFILE_FILE}. File might be corrupted.")
            return False
    print("No user profile found.")
    return False
def is_valid_whatsapp_number(number: str) -> bool:
    """
    Validates WhatsApp number with country code. Must start with +.
    Accepts formats like: +91 9876543210 or +919876543210
    """
    pattern = r"^\+\d{1,3}\s?\d{7,15}$"
    return re.match(pattern, number.strip()) is not None


def save_user_profile():
    with open(USER_PROFILE_FILE, "w") as f:
        json.dump(user_profile, f, indent=4)
    print("User profile saved.")

def setup_user_profile():
    global user_profile
    speak("Hello there! It seems this is your first time setting me up.")
    speak("To personalize our interaction, I'd like to know a few details.")
    
    name = ""
    while not name:
        speak("What is your name?")
        name_input = recognize_speech()
        if not name_input:
            speak("I didn't catch that. Would you like to type your name instead? Say 'yes' or 'no'.")
            choice = recognize_speech().lower()
            if "yes" in choice:
                name = input("Please type your name: ").strip()
            else:
                speak("Okay, skipping name for now.")
                break # Exit loop if user doesn't want to provide via voice or type
        else:
            name = name_input.strip()
            speak(f"Got it. Your name is {name}.")
        
        if not name: # If after voice and manual, name is still empty
            speak("Name not provided. Moving on.")
            break

    email = ""
    while not email:
        speak("What is your email address? This will be used to send you tasks and other information.")
        email_input = recognize_speech()
        if not email_input or not ("@" in email_input and "." in email_input):
            speak("I didn't catch a valid email. Would you like to type your email instead? Say 'yes' or 'no'.")
            choice = recognize_speech().lower()
            if "yes" in choice:
                email = input("Please type your email address: ").strip().replace(" ", "")
                if not ("@" in email and "." in email): # Validate typed input
                    speak("That still doesn't seem like a valid email. Skipping for now.")
                    email = "" # Reset to empty if invalid
                    break
            else:
                speak("Okay, skipping email for now.")
                break
        else:
            email = email_input.strip().replace(" ", "") # Remove spaces from email
            speak(f"Thank you. Your email address is {email}.")
        
        if not email:
            speak("Email not provided. Moving on.")
            break


# --- Inside setup_user_profile() ---
    whatsapp_number = ""

    while not whatsapp_number:
        speak("What is your WhatsApp number, including the country code? For example, say plus 91 9876543210.")
        whatsapp_input = recognize_speech()

        if whatsapp_input:
            whatsapp_input = whatsapp_input.strip()
            if is_valid_whatsapp_number(whatsapp_input):
                whatsapp_number = whatsapp_input
                speak(f"Okay, your WhatsApp number is {whatsapp_number}.")
                break
            else:
                speak("That doesn't look like a valid WhatsApp number with country code. Would you like to type it instead? Say 'yes' or 'no'.")
                choice = recognize_speech().lower()
                if "yes" in choice:
                    typed_input = input("Please type your WhatsApp number (e.g., +91 9876543210): ").strip()
                    if is_valid_whatsapp_number(typed_input):
                        whatsapp_number = typed_input
                        speak(f"Okay, your WhatsApp number is {whatsapp_number}.")
                    else:
                        speak("That still doesn't look like a valid WhatsApp number. Skipping for now.")
                    break
                else:
                    speak("Okay, skipping WhatsApp number for now.")
                break
        else:
            speak("I didn’t catch that. Skipping WhatsApp number for now.")
        break

    user_profile["name"] = name
    user_profile["email"] = email
    user_profile["whatsapp_number"] = whatsapp_number
    save_user_profile()
    speak(f"Thank you, {user_profile.get('name', 'user')}. Your profile has been saved. We can now begin!")

# --- WhatsApp Automatic Reminder Logic ---
def send_whatsapp_reminder(task_id, task_description, whatsapp_number):
    message = f"REMINDER (2 mins away): It's almost time to {task_description}!"
    try:
        current_hour = datetime.now().hour
        current_minute = datetime.now().minute + 1 # Send immediately (or next minute)
        if current_minute >= 60:
            current_hour = (current_hour + 1) % 24 # Handle midnight rollover
            current_minute -= 60
        
        # Ensure the number starts with '+' for pywhatkit (it should from signup)
        if not whatsapp_number.startswith('+'):
            print(f"Warning: WhatsApp number {whatsapp_number} does not start with '+'. Attempting to fix.")
            whatsapp_number = "+" + whatsapp_number # Attempt to fix if somehow not prefixed

        print(f"Scheduling WhatsApp message via pywhatkit for {whatsapp_number} at {current_hour}:{current_minute:02d} for task ID {task_id}")
        kit.sendwhatmsg(whatsapp_number, message, current_hour, current_minute, wait_time=20, tab_close=True, close_time=3)
        print(f"WhatsApp reminder sent for task ID {task_id}.")
        whatsapp_reminders_sent.add(task_id) # Mark as sent
    except Exception as e:
        print(f"Failed to send WhatsApp reminder for task ID {task_id}: {e}")

def whatsapp_monitor_thread_function():
    global tasks_schedule, whatsapp_reminders_sent, user_profile
    while True:
        # Only proceed if a WhatsApp number is set in the profile
        if user_profile.get("whatsapp_number"):
            current_time = datetime.now()
            # Iterate through a copy to avoid modification issues during iteration
            for task in list(tasks_schedule): 
                # Check if task is within 2 minutes and hasn't been sent yet
                time_difference = (task["time"] - current_time).total_seconds()
                if 0 < time_difference <= 120 and task["id"] not in whatsapp_reminders_sent: # 120 seconds = 2 minutes
                    print(f"Task {task['id']} is {time_difference:.0f} seconds away. Preparing WhatsApp reminder.")
                    # Schedule the actual send with a Timer to be precise, as sendwhatmsg takes time
                    # We pass parameters to lambda to ensure they are captured at the time of scheduling
                    threading.Timer(time_difference, lambda t_id=task['id'], t_desc=task['task'], w_num=user_profile['whatsapp_number']: 
                                    send_whatsapp_reminder(t_id, t_desc, w_num)).start()
                    # Add to sent set immediately to prevent duplicate scheduling in this loop cycle
                    whatsapp_reminders_sent.add(task['id']) 
        
        # Clean up whatsapp_reminders_sent for tasks that are past their time (or cancelled)
        # Retain tasks in 'sent' for a grace period (e.g., 1 hour = 3600 seconds) after their scheduled time
        # to avoid re-sending if the script restarts soon after a reminder.
        tasks_to_keep_in_sent = set()
        for task_id in whatsapp_reminders_sent:
            found_task = False
            for task in tasks_schedule:
                if task['id'] == task_id:
                    found_task = True
                    if (task['time'] - current_time).total_seconds() > -3600: # Keep if not older than 1 hour past due
                        tasks_to_keep_in_sent.add(task_id)
                    break
            # If a task is no longer in tasks_schedule (e.g., cancelled or very old and removed by load_tasks_from_excel),
            # it will automatically be removed from whatsapp_reminders_sent next iteration due to intersection_update.
        whatsapp_reminders_sent.intersection_update(tasks_to_keep_in_sent)

        time.sleep(30) # Check every 30 seconds

# --- Main Assistant Loop ---
def main():
    global user_profile

    # --- Setup User Profile on first run ---
    if not load_user_profile():
        setup_user_profile()
    
    # Load tasks from Excel on startup
    load_tasks_from_excel()

    # Start WhatsApp reminder monitor thread
    whatsapp_monitor = threading.Thread(target=whatsapp_monitor_thread_function, daemon=True)
    whatsapp_monitor.start()
    print("WhatsApp reminder monitor started.")
    
    personal_greeting = ""
    if user_profile.get("name"):
        personal_greeting = f", {user_profile['name']}" # Removed period as speak adds it
    
    speak(f"Hello{personal_greeting}. I am {ASSISTANT_NAME}. How can I assist you today?")

    listening_mode = True # True means actively listening for commands, False means waiting for wake-up phrase

    try:
        while True:
            if not listening_mode:
                print(f"Sleeping... Say 'Hey {ASSISTANT_NAME}' to wake me up.")
                recognizer = sr.Recognizer()
                with sr.Microphone() as source:
                    recognizer.adjust_for_ambient_noise(source, duration=0.5)
                    try:
                        audio = recognizer.listen(source, timeout=3, phrase_time_limit=3)
                        wake_phrase_text = recognizer.recognize_google(audio).lower()
                        print(f"Detected (sleep mode): {wake_phrase_text}")
                        # Use a more flexible wake word check
                        if ASSISTANT_NAME.lower() in wake_phrase_text or any(kw in wake_phrase_text for kw in ["hey", "hi", "hello", "oyee","nee amma","bangaram","bujji","baby"]):
                            speak("Yes, how may I help you?")
                            listening_mode = True
                        else:
                            time.sleep(0.5) # Prevent busy-waiting
                            continue
                    except sr.WaitTimeoutError:
                        time.sleep(0.5)
                        continue
                    except sr.UnknownValueError:
                        time.sleep(0.5)
                        continue
                    except sr.RequestError as e:
                        print(f"Speech recognition service unavailable (sleep mode): {e}")
                        time.sleep(2) # Long wait on error
                        continue

            # If in listening mode, proceed with command processing
            if listening_mode:
                user_input = recognize_speech() # This function already has timeouts and prints messages

                if not user_input:
                    # If nothing was said or understood, go back to sleep mode
                    speak(f"No command received. I'll go back to sleep now. Say 'Hey {ASSISTANT_NAME}' to wake me up.")
                    listening_mode = False
                    continue

                lowered_input = user_input.lower()

                if "robot" in lowered_input or "move" in lowered_input:
                    handle_robot_voice_command()
                    listening_mode = True
                    continue


                # --- Hardcoded Simple Commands ---
                if "thank you" in lowered_input or "thanks" in lowered_input:
                    speak("You're welcome! Always here to assist.")
                    listening_mode = True # Go to sleep after completing a command
                    continue
                if "signup new user" in lowered_input or "register new user" in lowered_input or "signup" in lowered_input or "register" in lowered_input:
                    setup_user_profile()
                    listening_mode = True # Go to sleep after completing a command
                    continue

                if "how are you" in lowered_input:
                    speak("I am functioning perfectly, thank you for asking! How may I be of service?")
                    continue # Stay awake for conversational follow-up

                if "what is your name" in lowered_input or "your name" in lowered_input:
                    speak(f"My name is {ASSISTANT_NAME}.")
                    continue # Stay awake

                if "what is the time" in lowered_input or "current time" in lowered_input:
                    now = datetime.now().strftime("%I:%M %p")
                    speak(f"The current time is {now} in {DEFAULT_LOCATION}.")
                    listening_mode = True # Go to sleep after specific info
                    continue
                

                if any(kw in lowered_input for kw in [
                    "what is the date", "today's date", "date today", 
                    "date tomorrow", "tomorrow's date", 
                    "yesterday's date", "date yesterday", "yesterday date"
                ]):
                    now = datetime.now()
                    if "tomorrow" in lowered_input:
                        target_date = now + timedelta(days=1)
                        speak(f"Tomorrow's date is {target_date.strftime('%A, %d %B %Y')}.")
                    elif "yesterday" in lowered_input:
                        target_date = now - timedelta(days=1)
                        speak(f"Yesterday's date was {target_date.strftime('%A, %d %B %Y')}.")
                    else:
                        speak(f"Today's date is {now.strftime('%A, %d %B %Y')}.")
                    continue



                
                # Modified to use LocationIQ if possible
                if "what is my location" in lowered_input or "where am i" in lowered_input or "my exact location" in lowered_input:
                    loc_result = handle_api_request({"module": "CurrentLocation", "parameters": {}})
                    speak(loc_result.get("description", loc_result.get("error", "I couldn't determine your location.")))
                    listening_mode = False # Go to sleep
                    continue

                if "exit" in lowered_input or "quit" in lowered_input or "goodbye" in lowered_input:
                    speak("Goodbye! I look forward to our next interaction.")
                    break # Exit the loop

                # --- LLM Processing for complex commands and general questions ---
                try:
                    llm_prompt = instruction2llm + f"\nUser query for {ASSISTANT_NAME}: {user_input}"
                    response_from_llm = model.generate_content(llm_prompt)
                    llm_raw_text = response_from_llm.text

                    print("LLM Raw Response:", llm_raw_text)

                    json_response = None
                    
                    # Attempt to extract and parse JSON, looking for { and }
                    json_match = re.search(r'\{.*\}', llm_raw_text, re.DOTALL)
                    if json_match:
                        extracted_json_string = json_match.group(0)
                        try:
                            # Replace single quotes with double quotes for valid JSON parsing
                            extracted_json_string = extracted_json_string.replace("'", "\"") 
                            json_response = json.loads(extracted_json_string)
                            print("Parsed JSON:", json_response)
                        except json.JSONDecodeError as e:
                            print(f"DEBUG: Failed to decode extracted JSON: {e}. String: {extracted_json_string}")
                            json_response = None # Treat as non-JSON if parsing fails
                    
                    # Decision point: Was a valid JSON module command identified?
                    if json_response and json_response.get("module") is not None and \
                       not (json_response.get("error") == "Sorry, I can't understand." and json_response.get("module") is None):
                        
                        # It's a structured command for a module
                        api_result = handle_api_request(json_response)
                        print("API Action Result:", api_result)

                        if "error" in api_result:
                            speak(api_result["error"])
                        elif "description" in api_result:
                            speak(api_result["description"])
                        elif "weather_info" in api_result:
                            speak(api_result["weather_info"])
                        elif "joke" in api_result:
                            speak(api_result["joke"])
                        elif "time" in api_result:
                            speak(api_result["time"])
                        elif api_result.get("success", False):
                            # Default success message, but often a description is already spoken by module
                            if not (api_result.get("description") or api_result.get("weather_info") or api_result.get("joke") or api_result.get("time")):
                                speak("Command executed successfully.")
                        else:
                            speak("I encountered an unexpected result from that command.")
                        
                        # Go to sleep after a module command (unless it's conversational like "how are you")
                        if json_response.get("module") not in ["how_are_you", "what is your name", "what is the time", "current time", "what is the date", "date today", "date tomorrow", "date yesterday"]: 
                            listening_mode = True# Go to sleep
                        else:
                            listening_mode = True # Stay awake for conversational flow if the command implies it

                    else:
                        # It's a general question, conversational input, or an LLM-generated error message.
                        if llm_raw_text and llm_raw_text.strip():
                            final_spoken_response = llm_raw_text.replace('json', '', 1).strip()
                            speak(final_spoken_response)
                            listening_mode = True # After a general response, stay awake for follow-up
                        else:
                            speak("I am sorry, I couldn't process that request at this moment. Could you please try again?")
                            listening_mode = False # Go to sleep on error

                except Exception as e:
                    print(f"An error occurred during LLM interaction: {e}")
                    speak("I seem to be experiencing a momentary technical difficulty. Please give me a moment.")
                    listening_mode = False # Go to sleep on error

    except KeyboardInterrupt:
        print(f"\nExiting {ASSISTANT_NAME}.")
        speak("Goodbye for now!")
    except Exception as e:
        print(f"A critical error occurred: {e}")
        speak(f"I am shutting down due to a critical system error, sir.")

# === START SERVER + ROBOT LOOP ===
if __name__ == '__main__':

    # Start Flask server in background
    server_thread = threading.Thread(target=lambda: app.run(host='0.0.0.0', port=5000, debug=False), daemon=True)
    server_thread.start()

    # Show MIT App connection info
    ip = socket.gethostbyname(socket.gethostname())
    print(f"📡 Use this IP in your MIT App: http://{ip}:5000")

    time.sleep(2)  # Optional delay to ensure everything else is running

    # Start Jenny Assistant in main thread
    main()

