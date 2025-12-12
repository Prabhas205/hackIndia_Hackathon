import streamlit as st
import google.generativeai as genai
import requests
import edge_tts
import asyncio
import os
import json
import random
import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'):
    PIL.Image.ANTIALIAS = PIL.Image.LANCZOS
from moviepy.editor import ImageClip, AudioFileClip, concatenate_videoclips, TextClip, ColorClip

# --- CONFIGURATION ---
# 1. PASTE YOUR NEW API KEY BELOW
GEMINI_API_KEY = "AIzaSyA7dZzDroSBUSI3ZwpvMIKXJ34-C5CfNyY" 

# Configure Gemini
try:
    genai.configure(api_key=GEMINI_API_KEY)
except Exception as e:
    st.error(f"API Key Error: {e}")

# Ensure output directories exist to prevent FileNotFoundError
os.makedirs("temp_audio", exist_ok=True)
os.makedirs("temp_images", exist_ok=True)

# --- 1. THE BRAIN: GENERATE SCRIPT (Gemini) ---
def generate_script(topic):
    # FIXED: Changed from 'gemini-1.5-flash' to 'gemini-pro' to fix 404 error
    model = genai.GenerativeModel('gemini-2.5-flash')
    
    prompt = f"""
    You are a video producer. Create a script for a 3-scene video about: "{topic}".
    Return ONLY a raw JSON list (no markdown formatting) like this:
    [
        {{"narration": "Text for voiceover...", "image_prompt": "Visual description for AI image generator..."}},
        {{"narration": "Text for scene 2...", "image_prompt": "Visual description for scene 2..."}},
        {{"narration": "Text for scene 3...", "image_prompt": "Visual description for scene 3..."}}
    ]
    """
    
    try:
        response = model.generate_content(prompt)
        # Clean up potential markdown formatting (```json ... ```)
        text = response.text.replace("```json", "").replace("```", "").strip()
        return json.loads(text)
    except Exception as e:
        st.error(f"Error generating script: {e}")
        return []

# --- 2. THE VOICE: GENERATE AUDIO (Edge-TTS) ---
async def generate_audio_async(text, index):
    output_file = f"temp_audio/scene_{index}.mp3"
    # Randomize voice slightly for variety, or stick to one
    voice = "en-US-ChristopherNeural" 
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(output_file)
    return output_file

def get_audio(text, index):
    # Wrapper to run async function synchronously
    try:
        return asyncio.run(generate_audio_async(text, index))
    except Exception as e:
        # Fallback for loop issues in some environments
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        return loop.run_until_complete(generate_audio_async(text, index))

# --- 3. THE VISUALS: GENERATE IMAGES (Pollinations.ai) ---
def generate_image(prompt, index):
    # Pollinations.ai is free and URL-based
    clean_prompt = prompt.replace(" ", "%20")
    # Using 'flux' model for better realism
    url = f"https://image.pollinations.ai/prompt/{clean_prompt}?width=1280&height=720&model=flux&nologo=true"
    
    try:
        response = requests.get(url, timeout=15)
        image_path = f"temp_images/scene_{index}.jpg"
        
        if response.status_code == 200:
            with open(image_path, 'wb') as f:
                f.write(response.content)
            return image_path
        else:
            return None # Failed
    except:
        return None # Timeout or error

# --- 4. THE ASSEMBLY: BUILD VIDEO (MoviePy) ---
def create_video(scenes):
    clips = []
    
    # Progress bar setup
    progress_bar = st.progress(0)
    total_steps = len(scenes)
    
    for i, scene in enumerate(scenes):
        # Update progress
        progress_bar.progress((i) / total_steps)
        
        # 1. Generate Audio
        audio_path = get_audio(scene['narration'], i)
        
        # 2. Generate Image
        image_path = generate_image(scene['image_prompt'], i)
        
        if audio_path:
            audio_clip = AudioFileClip(audio_path)
            duration = audio_clip.duration + 0.5 # Small buffer
            
            if image_path:
                # Normal Case: Image found
                image_clip = ImageClip(image_path).set_duration(duration)
                # Zoom Effect (Ken Burns)
                image_clip = image_clip.set_position("center").resize(lambda t: 1 + 0.04*t)
            else:
                # Error Case: Image failed? Use Black Screen with Text
                image_clip = ColorClip(size=(1280, 720), color=(0,0,0), duration=duration)
            
            # Combine
            video_clip = image_clip.set_audio(audio_clip)
            clips.append(video_clip)
            
    # Final cleanup
    progress_bar.progress(1.0)
    
    if clips:
        final_video = concatenate_videoclips(clips, method="compose")
        output_path = "final_video.mp4"
        # Using 'fast' preset for hackathon speed
        final_video.write_videofile(output_path, fps=24, codec="libx264", audio_codec="aac", preset="ultrafast")
        return output_path
    else:
        return None

# --- FRONTEND (Streamlit) ---
st.set_page_config(page_title="AI Video Gen", page_icon="🎥", layout="centered")

st.title("🎥 AI Video Generator")
st.caption("Powered by Gemini (Script), Pollinations (Visuals), Edge-TTS (Audio)")

# Input Section
with st.form("video_form"):
    topic = st.text_input("Enter a video topic:", "The history of the internet")
    submitted = st.form_submit_button("🚀 Generate Video")

if submitted:
    if not GEMINI_API_KEY or "PASTE" in GEMINI_API_KEY:
        st.error("⚠️ Please edit app.py and insert your valid Google Gemini API Key.")
    else:
        with st.status("🏗️ Building your video...", expanded=True) as status:
            
            st.write("🧠 Dreaming up the story (Gemini)...")
            script_data = generate_script(topic)
            
            if script_data:
                st.write(f"📝 Script generated with {len(script_data)} scenes.")
                st.json(script_data) # Show the judges the raw script!
                
                st.write("🎨 Painting scenes & Recording voiceover...")
                video_file = create_video(script_data)
                
                if video_file:
                    status.update(label="✅ Video Ready!", state="complete", expanded=False)
                    st.success("Your video is ready!")
                    st.video(video_file)
                    
                    # Download Button
                    with open(video_file, "rb") as file:
                        btn = st.download_button