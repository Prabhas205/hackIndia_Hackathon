import streamlit as st
import google.generativeai as genai
import requests
import edge_tts
import asyncio
import os
import json
import textwrap
from PIL import Image, ImageDraw, ImageFont
import PIL.Image

# --- MONKEY PATCH FOR PIL/MOVIEPY COMPATIBILITY ---
if not hasattr(PIL.Image, 'ANTIALIAS'):
    PIL.Image.ANTIALIAS = PIL.Image.LANCZOS

from moviepy.editor import ImageClip, AudioFileClip, concatenate_videoclips, CompositeAudioClip, ColorClip

# --- CONFIGURATION ---
# 🚨 PASTE YOUR NEW API KEY HERE
GEMINI_API_KEY = "AIzaSyA7dZzDroSBUSI3ZwpvMIKXJ34-C5CfNyY"

try:
    genai.configure(api_key=GEMINI_API_KEY)
except Exception as e:
    st.error(f"API Key Error: {e}")

os.makedirs("temp_audio", exist_ok=True)
os.makedirs("temp_images", exist_ok=True)

# --- 0. HELPER: TEXT ON IMAGE (SUBTITLES) ---
def add_text_to_image(image_path, text):
    """Burns subtitles onto the image using PIL to avoid ImageMagick errors."""
    try:
        img = Image.open(image_path)
        draw = ImageDraw.Draw(img)
        
        # dynamic font size based on image width
        fontsize = int(img.width / 25)
        try:
            # Try to load a standard font
            font = ImageFont.truetype("arial.ttf", fontsize)
        except:
            # Fallback to default if arial not found
            font = ImageFont.load_default()

        # Wrap text
        margin = 40
        offset = img.height - (img.height // 4) # Position at bottom 25%
        
        avg_char_width = fontsize * 0.6
        max_chars = int((img.width - (2 * margin)) / avg_char_width)
        wrapped_text = textwrap.fill(text, width=max_chars)

        # Draw text with shadow for readability
        for line in wrapped_text.split('\n'):
            # Shadow
            draw.text((margin + 2, offset + 2), line, font=font, fill="black")
            # Main Text
            draw.text((margin, offset), line, font=font, fill="yellow")
            offset += fontsize + 10
            
        img.save(image_path)
        return True
    except Exception as e:
        print(f"Error adding text: {e}")
        return False

# --- 1. THE BRAIN: GENERATE SCRIPT ---
def generate_script(topic, style):
    # Using 'gemini-2.0-flash' or 'gemini-1.5-flash' depending on availability
    # If 2.5 fails, fallback to 1.5 in your mind
    model = genai.GenerativeModel('gemini-2.5-flash') 
    
    prompt = f"""
    You are a professional video producer. Create a script for a 3-scene video about: "{topic}".
    The visual style must be: "{style}".
    
    Return ONLY a raw JSON list (no markdown) like this:
    [
        {{"narration": "Voiceover text (max 2 sentences)...", "image_prompt": "Detailed {style} description..."}},
        {{"narration": "Scene 2 text...", "image_prompt": "Detailed {style} description..."}},
        {{"narration": "Scene 3 text...", "image_prompt": "Detailed {style} description..."}}
    ]
    """
    try:
        response = model.generate_content(prompt)
        text = response.text.replace("```json", "").replace("```", "").strip()
        return json.loads(text)
    except Exception as e:
        st.error(f"Script Error: {e}")
        return []

# --- 2. THE VOICE: GENERATE AUDIO ---
async def generate_audio_async(text, index, voice_voice):
    output_file = f"temp_audio/scene_{index}.mp3"
    communicate = edge_tts.Communicate(text, voice_voice)
    await communicate.save(output_file)
    return output_file

def get_audio(text, index, voice_style):
    try:
        return asyncio.run(generate_audio_async(text, index, voice_style))
    except:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        return loop.run_until_complete(generate_audio_async(text, index, voice_style))

# --- 3. THE VISUALS: GENERATE IMAGES ---
def generate_image(prompt, index):
    clean_prompt = prompt.replace(" ", "%20")
    # Adding nologo=true and private=true to clean up result
    url = f"https://image.pollinations.ai/prompt/{clean_prompt}?width=1280&height=720&model=flux&nologo=true"
    
    try:
        response = requests.get(url, timeout=20)
        image_path = f"temp_images/scene_{index}.jpg"
        if response.status_code == 200:
            with open(image_path, 'wb') as f:
                f.write(response.content)
            return image_path
        return None
    except:
        return None

# --- 4. THE ASSEMBLY: BUILD VIDEO ---
def create_video(scenes, voice_style):
    clips = []
    progress_bar = st.progress(0)
    
    for i, scene in enumerate(scenes):
        progress_bar.progress((i) / len(scenes))
        
        # 1. Assets
        audio_path = get_audio(scene['narration'], i, voice_style)
        image_path = generate_image(scene['image_prompt'], i)
        
        if audio_path and image_path:
            # 2. Add Subtitles to Image
            add_text_to_image(image_path, scene['narration'])
            
            # 3. Create Clips
            audio_clip = AudioFileClip(audio_path)
            duration = audio_clip.duration + 0.5
            
            image_clip = ImageClip(image_path).set_duration(duration)
            # Smoother Zoom Effect
            image_clip = image_clip.set_position("center").resize(lambda t: 1 + 0.02*t)
            
            video_clip = image_clip.set_audio(audio_clip)
            clips.append(video_clip)
            
    progress_bar.progress(0.9)
    
    if clips:
        # Concatenate
        final_video = concatenate_videoclips(clips, method="compose")
        
        # 4. Add Background Music (If exists)
        if os.path.exists("music.mp3"):
            try:
                music = AudioFileClip("music.mp3")
                # Loop music to fit video length
                if music.duration < final_video.duration:
                    music = music.loop(duration=final_video.duration)
                else:
                    music = music.subclip(0, final_video.duration)
                
                # Lower music volume (Ducking)
                music = music.volumex(0.15) 
                
                # Combine Voice + Music
                final_audio = CompositeAudioClip([final_video.audio, music])
                final_video = final_video.set_audio(final_audio)
            except Exception as e:
                print(f"Music Error: {e}")

        # Export
        output_path = "final_video.mp4"
        final_video.write_videofile(output_path, fps=24, codec="libx264", audio_codec="aac", preset="ultrafast")
        progress_bar.progress(1.0)
        return output_path
    return None

# --- FRONTEND ---
st.set_page_config(page_title="AI Video Pro", page_icon="🎬", layout="wide")

st.title("🎬 HackIndia Video Generator Pro")

col1, col2 = st.columns([1, 2])

with col1:
    st.header("⚙️ Settings")
    topic = st.text_area("Video Topic", "The future of Artificial Intelligence in 2050")
    
    style = st.selectbox("Visual Style", [
        "Cyberpunk City (Neon, Future)", 
        "Realistic Documentary (4k, Photo)", 
        "Anime Style (Studio Ghibli)", 
        "Watercolor Painting"
    ])
    
    voice = st.selectbox("Narrator Voice", [
        "en-US-ChristopherNeural (Male)", 
        "en-US-AriaNeural (Female)",
        "en-UK-RyanNeural (British)"
    ])
    
    # Extract just the ID from the voice selection
    voice_id = voice.split(" ")[0]
    
    generate_btn = st.button("🚀 Generate Movie", type="primary")

with col2:
    if generate_btn:
        if "AIza" in GEMINI_API_KEY: # Basic check
             # Clear old files
            import shutil
            shutil.rmtree("temp_audio", ignore_errors=True)
            shutil.rmtree("temp_images", ignore_errors=True)
            os.makedirs("temp_audio", exist_ok=True)
            os.makedirs("temp_images", exist_ok=True)

            with st.status("🎬 Production in progress...", expanded=True):
                st.write("1️⃣ AI Writing Script...")
                script = generate_script(topic, style)
                st.write(f"✅ Script Ready ({len(script)} scenes)")
                
                st.write("2️⃣ Generative Video Pipeline (Images + Audio + Subs)...")
                video_path = create_video(script, voice_id)
                
            if video_path:
                st.success("✨ Video Generated!")
                st.video(video_path)
                with open(video_path, "rb") as f:
                    st.download_button("📥 Download MP4", f, "my_ai_video.mp4")
        else:
            st.error("Please insert a valid API Key in the code.")