<div align="center">

<img src="app/icon.png" width="88" alt="ORION orbital logo">

# ORION

**A Windows assistant for local AI, voice commands and everyday work.**

[Install](#install-on-windows) · [Screenshots](#screenshots) · [Models](#local-models) · [Voice](#voice-and-workflows) · [Android](#android-dashboard) · [Troubleshooting](#troubleshooting)

</div>

Type **“Add task Prepare the robotics demo”** on your laptop. Check the task from your phone. Back at your desk, say **“ORION, run workflow study”** to open Notepad and start a focus timer.

ORION has three interfaces. The Windows app handles chat and organization, the voice companion runs desktop workflows, and a private web dashboard gives a paired phone access to the same organizer. You can start with typed commands without an API key.

![ORION Desktop showing an organizer response and a newly saved task](docs/screenshots/chat.png)

## What you can do

| Area | Features | Where to start |
| --- | --- | --- |
| Local AI | Choose Auto, ORION Mini, Gemma or Nemotron. Ask follow-up questions and start a fresh conversation. | Desktop → Assistant |
| Organizer | Save tasks and notes, list open work, mark tasks complete and check the same records from your phone. | Desktop → Tasks or Notes |
| Laptop controls | Check battery and free space, open Notepad or Calculator, and save a task or note with a typed command. | Desktop → Auto |
| Voice | Wake word, spoken answers, follow-up listening, standby, a compact floating window and optional Windows startup. Voice interruption is experimental. | Voice companion → Options |
| Workflows | Chain app launches, searches and focus sessions. Save named workflows, manage routines and learn preferred focus hours. | Voice companion → Organizer |
| Productivity | Reminders, a daily overview, calendar-aware planning, recurring jobs, local drafts, folder inventories and optional web research. | Voice companion → Automatic tasks |
| Desktop assistance | Inspect a screen, work with supported app controls, find and manage files, check windows and control volume or playback. Some actions require approval or a cloud model. | Voice companion → Options |
| Mail | Search Gmail, read messages, review unread mail, summarize the day, save drafts, review replies, archive, star or trash messages. | Google → Gmail or Compose |
| Calendar | Browse upcoming events, create or update events, review meetings and deadlines extracted from mail, and optionally schedule them. | Google → Calendar |
| Alerts | Windows notifications, important-mail monitoring, an optional spoken 7 PM digest and optional WhatsApp alerts through Twilio. | Options → Notifications and WhatsApp |
| Phone | Pair using a one-time QR, view laptop status, chat locally and add tasks or notes over Tailscale. | Desktop → Phone connection |

## Screenshots

Captured from the Windows application with sample tasks, notes, clock and system readings. The voice companion is shown before its local model is connected.

| Assistant and model selector | Voice companion |
| --- | --- |
| ![Assistant home with example commands and model selector](docs/screenshots/desktop.png) | ![Voice companion with the listening orb, shortcuts and input field](docs/screenshots/voice.png) |
| **Open tasks** | **Notes** |
| ![Five sample tasks and a completion button](docs/screenshots/tasks.png) | ![Sample notes for a demo, robotics lab and launch checklist](docs/screenshots/notes.png) |

## Install on Windows

### 1. Prepare your computer

Use Windows 11 x64 and [Python 3.13 x64](https://www.python.org/downloads/windows/). Install the Python launcher if offered. You need an internet connection for setup. Local AI and voice downloads require additional disk space. A GPU is optional for the basic desktop app.

### 2. Get the project

On this repository page, select **Code → Download ZIP** and extract the entire archive. Alternatively, copy the HTTPS address from **Code** and clone it with [Git for Windows](https://git-scm.com/download/win). The public repository can be cloned without signing in.

Open the extracted folder containing `requirements.txt` in File Explorer. Right-click an empty area and choose **Open in Terminal**. Use PowerShell for all the following commands, starting in this folder.

### 3. Install the desktop dependencies

~~~powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
~~~

If the Python launcher is unavailable, use `python --version` to verify Python 3.13, then substitute `python` for `py -3.13`. No activation script is required.

### 4. Launch ORION

~~~powershell
.\.venv\Scripts\python.exe app\desktop.py
~~~

Leave **Auto** selected. Type **“Battery level”**, **“Add task Test ORION”**, then **“Show my tasks”**. Open **Tasks** to check the saved item. These commands work before installing a chat model. Press **Ctrl+L** to return to the input box.

For a desktop shortcut, use the full path to `.venv\Scripts\pythonw.exe` as the target and the full path to `app\desktop.py` as its quoted argument. Keep the project folder in place.

## Local models

| Component | Job | Included in Git |
| --- | --- | --- |
| [Intent classifier](app/intent.npz) | Routes common English and Hinglish requests on the CPU | Trained weights |
| [ORION Mini](app/mini/tuned.safetensors) | Recognizes common assistant questions and returns supported responses | Six fine-tuned transformer blocks |
| Gemma | General chat, local writing and supported screen tasks | Download separately |
| Nemotron | Coding questions and local drafting | Download separately |

### Enable general chat and coding

Install and start [Ollama for Windows](https://ollama.com/download/windows). Open a new PowerShell window and run the commands for the models you want.

~~~powershell
ollama pull gemma4:e2b-it-qat
ollama pull nemotron-3-nano:4b
ollama list
~~~

ORION contacts Ollama at `127.0.0.1:11434`. Select **Gemma** or **Nemotron** in the desktop app to test each one. Auto uses local rules and the classifier before falling back to a chat model. The phone dashboard supports Auto, Gemma and Nemotron.

### Enable ORION Mini

Mini needs the matching [SmolLM2-135M-Instruct base model](https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct/tree/12fd25f77366fa6b3b4b768ec3050bf629380bac). The trained blocks are already included. **You do not need to retrain Mini.**

1. Create its separate Python environment.

~~~powershell
py -3.13 -m venv app\mini\.venv
~~~

2. Install PyTorch. For CPU inference, run the command below. For NVIDIA acceleration, use the [PyTorch installation selector](https://pytorch.org/get-started/locally/) and run its package installation with the same Mini interpreter.

~~~powershell
.\app\mini\.venv\Scripts\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu
~~~

3. Install the remaining dependencies, download the pinned base model and run the benchmark.

~~~powershell
.\app\mini\.venv\Scripts\python.exe -m pip install -r app\mini\requirements.txt
.\app\mini\.venv\Scripts\python.exe app\mini\download.py
.\app\mini\.venv\Scripts\python.exe app\mini\infer.py --bench
~~~

4. Restart Desktop, choose **ORION Mini** and ask **“Who are you?”** The first load can take time. **Preload Mini** warms it up at launch. The worker unloads after 150 seconds of inactivity.

## Voice and workflows

1. From the repository root, cache the speech recognition model before starting voice mode.

~~~powershell
.\.venv\Scripts\python.exe -c "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8')"
~~~

2. Run `.\setup.bat`. It downloads Kokoro speech files and the English Vosk wake-word model, creates an **ORION** desktop shortcut and launches the voice companion. It can replace an existing shortcut of the same name.
3. Choose **Voice**, allow microphone access if desired and say **“ORION”** followed by a request. Use **“Standby”** to end follow-ups. The default follow-up window is 14 seconds.
4. Try these two commands in order.

> Save workflow study to open Notepad then start focus for 25 minutes

> Run workflow study

Use **Options** to configure listening, screen assistance, startup and the evening summary. Keep the companion open or minimized for scheduled work. The separate [background worker](orion_background.py) requires its own scheduler configuration. Review its mail and scheduling defaults before enabling it.

## Android dashboard

1. Install [Tailscale](https://tailscale.com/download) on Windows and Android. Connect both devices to the same private Tailscale network.
2. Enable [Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve) for private HTTPS. Leave port 8443 available. Do not enable public Funnel access.
3. Choose **Phone connection** in Desktop, or run the bridge directly.

~~~powershell
.\.venv\Scripts\python.exe app\connect.py
~~~

4. Scan the laptop QR with the Android camera within three minutes. Open the link in Chrome and check for **Connected**. Optionally use **Add to Home screen**.
5. Keep the laptop awake and the bridge running. The phone can use mobile data. Closing the bridge pauses access. The browser pairing survives restarts and renews during use, with a 180-day inactivity limit.

**New QR** revokes the previous pairing. **Disconnect phone** forgets the current browser. The dashboard can read and add organizer entries. It does not expose arbitrary desktop commands.

## Optional integrations

<details>
<summary><strong>Gmail and Google Calendar</strong></summary>

1. In your own Google Cloud project, enable the [Gmail API](https://console.cloud.google.com/apis/library/gmail.googleapis.com) and [Calendar API](https://console.cloud.google.com/apis/library/calendar-json.googleapis.com).
2. Configure OAuth consent and add your account as a test user if the project is in testing. Create a **Desktop app** OAuth client. Keep the downloaded JSON outside this repository.
3. In the voice companion, choose **Google → Connect Google**, select the JSON and review Google's permissions. The app requests Gmail modification and access to events on calendars you own.
4. Try **Unread** and **Today** first. Enable important-mail monitoring, automatic event creation or the spoken evening digest only if desired. Review extracted dates and times.

![Google connection panel before authorization](docs/screenshots/google.png)

</details>

<details>
<summary><strong>Cloud assistance and WhatsApp alerts</strong></summary>

The voice companion can use an OpenAI API key supplied through the `ORION_OPENAI_KEY` environment variable. Restart after configuration. Cloud requests can transmit prompts and relevant context and may incur charges.

For WhatsApp, open **Options → Notifications and WhatsApp**. Supply your own Twilio account credentials, sender, recipient and Content SID. Use an approved sender or an enrolled sandbox recipient. Check delivery and provider charges before enabling alerts.

</details>

## Privacy and operating limits

- Chats, tasks, settings and local drafts may contain private information. Keep the working folder and backups private. Local files are not all encrypted.
- The Windows profile can hold existing Google and WhatsApp connections. Use a separate Windows account for isolated testing.
- Verify recipients and review changes before approving sensitive actions. Screen assistance can see open windows. Keep private information off screen when using it.
- Local inference is available after setup. Websites, cloud services and external integrations require connectivity. Model output and extracted deadlines can be wrong.

## Troubleshooting

| Symptom | First check |
| --- | --- |
| Desktop opens but chat fails | Run `ollama list` and confirm the exact model tags. Try **Battery level** to check the local command path. |
| Mini is unavailable | Check `app\mini\.venv`, the downloaded `base` folder and the bundled checkpoint. Run the benchmark above. |
| Voice cannot start | Check the microphone, the Whisper cache and the files downloaded by setup. Use headphones if interruption is enabled. |
| Phone asks to pair again | Use the same Chrome profile, reconnect Tailscale and check that the bridge is running. Generate a new QR only if needed. |
| Google cannot connect | Check the desktop OAuth client, enabled APIs, test account and consent. Never paste credentials into chat or an issue. |

## Development and evaluation

The [desktop UI](app/desktop.py), [phone bridge](app/bridge.py) and [voice entry point](buddy.py) share the [organizer](core/organizer.py). The [intent classifier](app/train.py) and [Mini fine-tuning script](app/mini/tune.py) use curated examples. Retraining overwrites the corresponding bundled weights.

Run these checks from the repository root.

~~~powershell
.\.venv\Scripts\python.exe app\evaluate.py
.\.venv\Scripts\python.exe app\test_bridge.py
.\.venv\Scripts\python.exe app\test_desktop.py
.\.venv\Scripts\python.exe test_orion_media.py
~~~

Mini trained on 573 command and response pairs. It matched 37 of 41 expected replies exactly on a small evaluation set monitored during training. That result measures this particular phrase set. It does not establish general conversational accuracy.

<details>
<summary><strong>Checkpoint integrity · SHA-256</strong></summary>

~~~text
intent.npz          cb6734c3456663faa30624b19fcea1a4f25f4dda6f317699d4f732ab76caef8c
tuned.safetensors  8353f72fa2b5e5c99d9c48ab1de74c2da6ca38106342a8653f52453aa2bdf76e
base model         5af571cbf074e6d21a03528d2330792e532ca608f24ac70a143f6b369968ab8c
~~~

</details>
