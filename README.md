# Matoo Voice Studio (CLI + Web App)

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/sumadsglobal/matoo-voice-studio)

Multi-voice ElevenLabs script generator with **1.2x pitch-preserved speedup**, **zero pauses**, and **click-free FFmpeg + NumPy silence removal**.

---

## Option 1: Web App (Local or Anywhere in the World)

### Run Locally in 1 Click
Double-click **`START_WEB.bat`** (or run `.\.venv\Scripts\python.exe -m uvicorn web_app:app --port 8000`) and open **http://localhost:8000**.

Features:
- **Bring-Your-Own ElevenLabs API Key** — stored only in the visitor's browser (`localStorage`), never saved on the server.
- **Voice Browser** — click **Voices** in the top bar to preview, copy, or insert Voice IDs from your account.
- **Drag & Drop `.txt` Upload** + live check before spending credits: under the script you see which real voice each speaker gets (for example `adam → Adam - Compelling`) and how it was chosen.
- **No silent voice swaps** — a voice that isn't in your account stops the run *before* any credits are spent, and a speaker that matches no voice needs your OK first.
- **Any ElevenLabs model** — the model list comes from your account (Eleven v4, v3, Multilingual v2, Flash...).
- **Exact Same DSP Quality** — runs the exact Python + NumPy + FFmpeg silence cutter on the server, with parallel line generation and live progress.
- **Interactive Waveform Player** + **Download Combined MP3 (192k)**, **Combined WAV (Lossless)**, **All Separate Clips (.zip)**, or play/download each individual line clip separately.

### Deploy Online (Free or Always-On) in ~2 Minutes

1. Push this folder to a **GitHub** repo (`.env`, `.venv/`, `.cache/`, and `output/` are already in `.gitignore` so your private API key is never pushed).
2. Choose either host:
   - **Render (Free tier — \$0/mo, ~30s cold start when idle):**
     1. Go to [render.com](https://render.com) &rarr; **New +** &rarr; **Blueprint** (or **Web Service**).
     2. Connect your GitHub repo — `render.yaml` and `Dockerfile` are detected automatically.
     3. Click **Deploy** &rarr; you'll get a live public `https://...onrender.com` URL!
   - **Railway (Always-On — ~\$5/mo, zero cold starts):**
     1. Go to [railway.app](https://railway.app) &rarr; **New Project** &rarr; **Deploy from GitHub repo**.
     2. Select your repo (`railway.json` + `Dockerfile` are detected automatically).
     3. Go to **Settings &rarr; Networking &rarr; Generate Domain** for your live public HTTPS URL!
   - **Docker / Any VPS / Fly.io / Cloud Run:**
     ```bash
     docker build -t matoo-voice-studio .
     docker run -p 8000:8000 matoo-voice-studio
     ```

---

## Getting the same sound as the ElevenLabs website

1. **Use the API key of the account you make your voiceovers with.** Each voice in the script must be in that account's **My Voices** (Voice Library → *Add to My Voices*). The app checks this before generating and names any speaker whose voice is missing.
2. **Pick the same model** you use on the website (web app: **Model**; CLI: `--model`, see `--list-models`). The default is **Eleven v4**. The website makes Eleven v4 audio with its *Dialogue* feature, one line at a time, at stability 0.5 and similarity 1.0, and the tool makes it the same way. (The website also makes a second take on an experimental v4 model that the API doesn't offer.)
3. **Keep "Speed-up method" on *After generation*** (CLI default `--speed-mode after`). ElevenLabs then reads at normal speed, exactly like the website (other models use each voice's own saved settings), and the speed-up happens afterwards without changing pitch. *ElevenLabs speed setting* (`--speed-mode native`) makes ElevenLabs read faster itself (max 1.2x, Multilingual v2 / Flash v2.5 / Turbo v2.5 only), which changes the delivery.

---

## Option 2: Local CLI / Double-Click Script

1. Edit `script.txt`:
   ```text
   hey, whos the ugliest person in your house - adam VOICE ID: QAmlwgbPtjxpk7u98Qs9
   its definitely my sister, shes so ugly - jack john VOICE ID: 7EzWGsX10sAS4c9m9cPf
   ```
   *(Once a speaker's `VOICE ID` appears anywhere in the script, their other lines can just end with `- adam`. A name with no `VOICE ID` is matched to a voice of that name in your account; the CLI prints which voice each speaker got. A line can also end with just `VOICE ID: <id>` and no name: that voice is used for that line only, and lines with no tag use the default voice.)*
2. Double-click **`RUN.bat`** (or drag & drop any `.txt` file onto `RUN.bat`).
3. Output is saved to `output/<script_name>_final.mp3`.

### Useful CLI Commands
```powershell
# List all Voice IDs on your ElevenLabs account (or double-click LIST_VOICES.bat)
.\.venv\Scripts\python.exe generate_voiceover.py --list-voices

# List the models on your account, then use the one you pick on the website
.\.venv\Scripts\python.exe generate_voiceover.py --list-models
.\.venv\Scripts\python.exe generate_voiceover.py script.txt --model eleven_v3

# Use ElevenLabs' own speed setting instead of speeding up after generation
.\.venv\Scripts\python.exe generate_voiceover.py script.txt --speed-mode native

# Don't ask before using auto-picked voices for speakers that match no voice
.\.venv\Scripts\python.exe generate_voiceover.py script.txt --yes

# Custom speed + lossless WAV + individual clips
.\.venv\Scripts\python.exe generate_voiceover.py script.txt --speed 1.2 --wav --save-clips

# Force fresh ElevenLabs takes (ignore local cache)
.\.venv\Scripts\python.exe generate_voiceover.py script.txt --no-cache
```

> **Note on ElevenLabs Free Tier:** ElevenLabs only allows `premade` voices over the API on the Free plan; Voice Library / `professional` voices require a paid ElevenLabs subscription. Voices you added on one ElevenLabs account can't be used with another account's API key.
