<p align="center">
  <img src="docs/images/banner.svg" alt="Vani, an AI voice assistant for college admissions" width="100%">
</p>

<p align="center">
  <img alt="Python 3.14" src="https://img.shields.io/badge/python-3.14-17203A?style=flat-square">
  <img alt="FastAPI" src="https://img.shields.io/badge/backend-FastAPI-17203A?style=flat-square">
  <img alt="Gemini 3.5 Flash-Lite" src="https://img.shields.io/badge/brain-Gemini%203.5%20Flash--Lite-17203A?style=flat-square">
  <img alt="154 tests passing" src="https://img.shields.io/badge/tests-154%20passing-2E7D5B?style=flat-square">
  <img alt="Cost: zero" src="https://img.shields.io/badge/cost-%E2%82%B90-F5B400?style=flat-square">
</p>

<p align="center">
  You open a web page, press <b>Start call</b>, and talk.<br>
  Vani answers questions about the college, and takes callback and campus-visit requests.<br>
  The staff see everything on a private admin page.
</p>

<p align="center">
  <a href="https://vani-voice-agent.vercel.app"><img alt="Live demo: click to visit the website" src="https://img.shields.io/badge/Live%20demo-Click%20to%20visit%20the%20website-F5B400?style=for-the-badge&labelColor=17203A&logo=vercel&logoColor=white"></a>
</p>

<p align="center">
  <sub>Or open <a href="https://vani-voice-agent.vercel.app">vani-voice-agent.vercel.app</a>. It runs on free hosting: a call lasts up to about 4 minutes, the first visit can take a few seconds to wake up, and answers can be slow when the free AI service is busy. Please do not share real personal details.</sub>
</p>

<p align="center">
  <img src="docs/images/talk.png" alt="The talk page during a call with Vani" width="92%">
  <br>
  <sub>The talk page during a call. A staged conversation for this picture.</sub>
</p>

---

## Contents

[Why I made this](#why-i-made-this) ·
[What Vani can do](#what-vani-can-do) ·
[How a call works](#how-a-call-works) ·
[Run it on your computer](#run-it-on-your-computer) ·
[The admin page](#the-admin-page) ·
[Rules she follows](#rules-she-follows) ·
[Speed](#speed-and-where-the-time-goes) ·
[Project map](#project-map) ·
[Tests](#tests) ·
[Use it for another business](#use-it-for-another-business) ·
[Limits](#limits-and-honest-notes)

---

## Why I made this

A student who wants to ask about admission usually has to call during office hours, wait, and repeat the same few questions. The office staff answer the same questions all day.

I wanted to see if a voice assistant could do the first part of that job: answer the common questions, and write down who wants a callback or a campus visit, so a person only has to follow up.

The hard part was not making it talk. The hard part was making it **not lie**. A college assistant that makes up a fee or a last date is worse than no assistant. So most of the work in this project is about rules, checks and tests, not about the voice.

> [!NOTE]
> This is a student project. It is not an official product of Techno Main Salt Lake. The facts it uses come from the college's public website and are kept in two plain files you can read: [`data/college_data.json`](data/college_data.json) and [`data/faq.md`](data/faq.md).

## What Vani can do

| She can | How it works |
|---|---|
| Answer questions about courses, duration, location, facilities, contacts and placement | Only from the college files. If the file does not have the answer, she says so. |
| Take a callback request | Asks for your name and 10-digit number, **reads them back**, and saves only after you say yes. |
| Take a campus-visit request | Monday to Friday, 10 am to 4 pm only. Weekends are refused politely. |
| Hold a normal conversation | Understands "tomorrow at 12" or "day after tomorrow", and accepts a correction when she misheard you. |
| Tell the staff what happened | After each call, a short summary and the full transcript appear on the admin page. |

She **does not** guess fees, eligibility rules, deadlines, documents or placement numbers. Those are not in the college files yet, so she tells the caller that and offers a callback instead.

<table>
  <tr>
    <td width="68%"><img src="docs/images/dashboard.png" alt="Admin dashboard"></td>
    <td width="32%"><img src="docs/images/phone_menu.png" alt="The menu on a phone"></td>
  </tr>
  <tr>
    <td align="center"><sub>Admin dashboard (sample data)</sub></td>
    <td align="center"><sub>Works on a phone, with a menu button</sub></td>
  </tr>
</table>

## How a call works

Everything below happens in a few seconds, every time you finish a sentence.

```mermaid
flowchart TB
    A(["You speak"]) --> B["Browser microphone<br/>sends audio over a WebSocket"]
    B --> C["Voice detector (vad.py)<br/>finds the end of your sentence"]
    C --> D["Speech to text<br/>Gemini, with Whisper as backup"]
    D --> E["Find the facts (rag.py)<br/>ChromaDB searches faq.md"]
    E --> F["The brain (agent.py)<br/>Gemini 3.5 Flash-Lite with the facts,<br/>the rules and the tools"]
    F --> G{"Safety checks<br/>guard.py, confirm.py, tools.py"}
    G -->|"details confirmed"| H[("SQLite<br/>inquiries.db")]
    G -->|"the reply"| I["Her voice (edge-tts, Neerja)<br/>one mp3 per sentence"]
    I --> J(["You hear Vani"])
```

**Saving a callback.** This is the part I care about most. The AI is not allowed to save anything by itself. A small piece of code between the AI and the database refuses the save until the caller has heard the details read back and said yes.

```mermaid
sequenceDiagram
    participant S as Student
    participant V as Vani (the AI)
    participant T as Safety checks
    participant DB as Database

    S->>V: Can you arrange a callback?
    V->>S: May I have your full name?
    S->>V: My name and my number
    V->>T: save the callback
    T-->>V: Refused. Read both back first.
    V->>S: Your name is ... and your number is ... Is that correct?
    S->>V: Yes
    V->>T: save the callback
    T->>DB: write the row
    T-->>V: Saved
    V->>S: I have requested a callback for you.
```

**Booking a visit** goes through the same kind of check:

```mermaid
flowchart LR
    A["Student asks for a visit"] --> B{"Monday to Friday?"}
    B -->|"No"| X["Refused: the college is closed on Saturday and Sunday"]
    B -->|"Yes"| C{"Between 10:00 and 15:59?"}
    C -->|"No"| Y["Refused: outside visiting hours"]
    C -->|"Yes"| D["Saved as pending"]
    D --> E["Staff follow it up on the admin page"]
```

The rule lives in the code (`app/tools.py`), not only in the AI's instructions. So even if the AI makes a mistake, a Sunday visit cannot be saved.

## Run it on your computer

You do **not** need to be a programmer. You need a Windows computer, the Chrome browser, an internet connection, and about 15 minutes. The first start is slower because it downloads a few things once.

### Step 1. Install Python

1. Go to <https://www.python.org/downloads/> and download Python. I built this with **Python 3.14**.
2. Open the installer. On the first screen, **tick "Add python.exe to PATH"** at the bottom, then click *Install Now*.

### Step 2. Get the project

On this page, click the green **Code** button, then **Download ZIP**. Right-click the ZIP file, choose **Extract All**, and open the new folder.

*(If you know Git: `git clone https://github.com/YashThakur0421/college-voice-agent.git`)*

### Step 3. Open a terminal in the project folder

Inside the folder, click on an empty space, hold <kbd>Shift</kbd>, right-click, and choose **Open PowerShell window here** (on Windows 11: right-click and choose **Open in Terminal**).

<details>
<summary>I have never used a terminal. What is this?</summary>

A terminal is a window where you type a command and press <kbd>Enter</kbd>. The computer runs it and writes back what happened. You only have to copy the commands below exactly. A command that works usually ends with no red text.
</details>

### Step 4. Install the parts it needs

Copy these two lines one by one, and press <kbd>Enter</kbd> after each.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-local.txt
```

The first line makes a private box for this project. The second line fills the box. The second one takes **a few minutes** and prints a lot of text. That is normal.

### Step 5. Add your two secrets

Vani needs a key to use Google's Gemini AI, which is free, and a password for the admin page.

1. Go to <https://aistudio.google.com/apikey>, sign in with a Google account, and create an API key. Copy it.
2. In the terminal, run:

   ```powershell
   Copy-Item .env.example .env
   notepad .env
   ```
3. Notepad opens. Replace `paste_your_key_here` with your key, and replace `choose_a_long_password` with a password you choose. Save the file and close Notepad.

> [!WARNING]
> The `.env` file is private. It is already listed in `.gitignore`, so Git will not upload it. Never send it to anyone and never paste it in a chat or an issue.

### Step 6. Start Vani

```powershell
.venv\Scripts\python.exe -m uvicorn app.server:app
```

Wait until you see this line:

```text
INFO:     Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
```

The very first start can take a minute, because a small search model downloads once.

### Step 7. Talk to her

1. Open Chrome and go to **<http://127.0.0.1:8000>**.
2. Click **Start call** and press **Allow** when Chrome asks for the microphone.
3. Use headphones if you can. Without them, the microphone may hear her voice and answer itself.
4. Say, for example: *"I am interested in B.Tech in computer science."*

To stop, click **End call**, then go back to the terminal and press <kbd>Ctrl</kbd> + <kbd>C</kbd>.

### Next time

You only need Steps 3 and 6. Open the terminal in the folder and run the `uvicorn` command again.

<details>
<summary><b>Something went wrong?</b></summary>
<br>

| What you see | What to do |
|---|---|
| `python is not recognized` | Python is not installed, or "Add python.exe to PATH" was not ticked. Install it again and tick the box. Then close and reopen the terminal. |
| `No API key found. Check your .env file.` | The `.env` file is missing or has no key. Do Step 5 again. The file must be named exactly `.env`, not `.env.txt`. |
| The admin page says it is switched off | `ADMIN_PASSWORD` is missing in `.env`. Add it and start the server again. |
| `Address already in use` | Another copy is still running. Close the other terminal, or add `--port 8001` to the command and open `http://127.0.0.1:8001`. |
| Chrome does not ask for the microphone | Click the lock icon next to the address, set **Microphone** to *Allow*, and reload the page. |
| She says "Sorry, I am having a problem right now" | The AI could not be reached. Check your internet and your key. The free Gemini plan also has a daily limit. |
| You hear nothing | Check that **Speaker** on the page is not switched off, and that your computer volume is up. |
| `pip install` fails | Use Python 3.14, the version I tested. Other versions may not have the right packages yet. |

</details>

<details>
<summary><b>Optional: the offline backup voice</b></summary>
<br>

Her normal voice comes from the internet (the same free service the Edge browser uses to read pages aloud). If that fails, the code can fall back to a small voice that runs on your computer. Those voice files are large, so they are not in this repository. To get the one the code uses:

```powershell
.venv\Scripts\python.exe -m piper_tts.download_voices en_GB-alba-medium --data-dir voices
```

If you skip this, everything still works. You just do not get a backup voice.
</details>

## The admin page

Open **<http://127.0.0.1:8000/admin>**. It sends you to a sign-in page. The user name is `admin` and the password is the one you wrote in `.env`.

<p align="center">
  <img src="docs/images/login.png" alt="Admin sign-in page" width="48%">
  <img src="docs/images/callbacks.png" alt="Callbacks list" width="48%">
</p>
<p align="center"><sub>Sign-in page, and the callbacks list (sample data)</sub></p>

| Page | What the staff do there |
|---|---|
| **Dashboard** | See calls this week, new details saved, and what callers ask about. Hear a spoken summary of the day. |
| **Callbacks** | See who wants a call back, and mark each as done or cancelled. |
| **Campus visits** | See who wants to visit and when, and mark each as done or cancelled. |
| **Inquiries** | Everyone who gave their name and number. |
| **People** | The same person's inquiries, callbacks and visits in one place. |
| **Calls** | A short summary of each call, and the full transcript. |
| **Full history** | Everything, newest first. |

The bell shows a number only when something **new** has arrived since you last looked.

Sign-in is a normal login with a cookie. After five wrong passwords from one address, it locks that address for ten minutes. Changing `ADMIN_PASSWORD` signs everyone out.

## Rules she follows

I wrote these down because each one answers a real way a voice assistant can go wrong. Each rule is in code and has tests.

| Problem | The rule | Where |
|---|---|---|
| The AI invents a fee, a date or a phone number | It may only answer from the college files. A guard blocks any contact detail, such as a phone number, in a reply that is not in those files. | `app/guard.py`, `app/agent.py` |
| It saves a wrong or misheard phone number | It cannot save until the details are read back and you say yes. A number you never said out loud is refused. | `app/confirm.py`, `app/tools.py` |
| A visit is booked on a holiday | Monday to Friday, 10 am to 4 pm, checked in code. | `app/tools.py` |
| It cuts you off in the middle of a number | It waits longer after she asks for a phone number. | `app/dialogue.py` |
| Nobody is speaking | She asks "Are you still there?", and ends the call politely if there is still no answer. | `app/call.py` |
| Someone guesses the admin password | Five tries, then a ten-minute lock. The cookie is signed, so it cannot be forged. | `app/admin.py` |
| The call summary gets facts wrong | The summary is written from what was really saved, not from what the AI remembers. | `app/summary.py` |

## Speed, and where the time goes

From the end of your sentence to the moment you hear her, it usually takes **4 to 7 seconds**. I measured a normal call and printed the timing of each step (the server prints these lines while it runs):

| Step | Typical time |
|---|---|
| Speech to text | 1.5 to 3 seconds |
| Find the facts (search) | 0.2 to 0.5 seconds |
| The AI thinks (Gemini) | 1 to 2 seconds. A second time when she saves something. |
| Her voice, first piece | About 1.1 seconds |

What I already did to make it faster:

- She does not wait for the whole answer. A long first sentence is cut at the first comma, so she starts talking sooner.
- The connection to Gemini is kept open between calls and warmed up while the greeting plays.
- If Gemini does not answer in 8 seconds, it tries again at once. Before this, one stuck answer made the caller wait 38 seconds.

The next step would be to send your audio straight to the AI instead of turning it into text first. That could save about 2 seconds a turn. I have not done it, because the read-back check and the call notes need the exact words.

## Project map

```text
college-voice-agent/
├── app/                    the server and the brain
│   ├── server.py           starts the web server, serves the pages
│   ├── call.py             one live call: audio in, voice out, over a WebSocket
│   ├── vad.py              finds where your sentence starts and ends
│   ├── voice.py            speech to text, and her voice
│   ├── agent.py            the prompt, the Gemini call, the tool loop
│   ├── rag.py              searches faq.md for the right facts (ChromaDB)
│   ├── tools.py            save inquiry, request callback, book visit, end call
│   ├── guard.py            blocks contact details that are not in the files
│   ├── confirm.py          the read-back check before saving
│   ├── dialogue.py         how long to wait, goodbye lines
│   ├── summary.py          writes the call notes after hang-up
│   ├── admin.py            admin sign-in and the admin data
│   └── live.py             an older version that runs in the terminal only
├── web/                    the pages, plain HTML, CSS and JavaScript
│   ├── index.html          the talk page
│   ├── login.html          admin sign-in
│   ├── admin.html          the dashboard and lists
│   └── static/             styles, the avatar, sound code
├── data/
│   ├── college_data.json   the facts: courses, location, office, visit slots
│   └── faq.md              longer answers, one "## heading" per topic
├── tests/                  154 automatic tests
├── requirements.txt        the exact versions of everything used
└── .env.example            the two settings you must fill in
```

Files that are made while it runs, and are **not** uploaded to Git: `data/inquiries.db` (the people who called), `data/chroma/` (the search index), `.env` (your secrets).

### What it is built with

| Part | Choice | Why |
|---|---|---|
| The brain, and speech to text | Gemini 3.5 Flash-Lite | Free plan, fast, understands audio |
| Her voice | `edge-tts`, voice *Neerja* (Indian English) | Free, sounds natural |
| Search over the facts | ChromaDB | Runs on the computer, no account needed |
| Backups when the internet fails | faster-whisper (listening), Piper (talking) | They run on the computer |
| Server | FastAPI and Uvicorn | Small, and WebSockets are built in |
| Saved data | SQLite | One file, nothing to install |
| The pages | Plain HTML, CSS and JavaScript | No build step to explain |

## Tests

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests
```

It runs 154 tests in about 15 seconds and should end with `OK (expected failures=1)`. The tests do not call the real Gemini or the real voice. They use pretend versions, so they are fast and free. Some lines in the output such as `cloud voice failed` or `brain down` are tests that **pretend** a failure, to check that Vani recovers. They are not real errors.

## Use it for another business

Nothing in the code is specific to a college except the two files in `data/` and the prompt in `app/agent.py`. To make an assistant for something else, such as a gym or a clinic:

1. Replace `data/college_data.json` and `data/faq.md` with your own facts. Use one `## heading` per topic in the FAQ.
2. Change the greeting, the name and the instructions at the top of `app/agent.py`.
3. Change the opening hours in `app/tools.py`.

The search index is rebuilt every time the server starts, so there is nothing else to update.

## Limits and honest notes

- **English only** for now. Hindi and Bengali may come later.
- **Web only.** It runs in a browser. It does not answer a real phone number.
- **Not fast enough to feel like a person.** 4 to 7 seconds is slow for a conversation. See [Speed](#speed-and-where-the-time-goes).
- **Some answers are missing.** Fees, eligibility, deadlines and the highest placement package are not in the college files yet, so she cannot answer them.
- **Privacy.** What you say goes to Google (to turn it into text and to answer) and the words she says go to Microsoft's voice service. The names and numbers that people give are saved in a small database: a file on your computer when you run it yourself, and a free online Postgres database (Neon) for the live demo. On a free Google plan, Google may use the data to improve its products, so read the terms before testing with real students.
- **The free voice service is unofficial.** `edge-tts` uses the same service as the Edge browser. It can change or stop without warning.
- **Two ways to run it.** On your own computer, or online. The live demo runs on free Vercel hosting, which gives it HTTPS (browsers need that for the microphone). Online, a call ends after about 4 minutes.
- I tested it on Windows with Chrome. I have not tested macOS or Linux.

---

<p align="center">
  Built by <a href="https://github.com/YashThakur0421">Yash Thakur</a>, M.Tech CSE, Techno India Salt Lake.
</p>
