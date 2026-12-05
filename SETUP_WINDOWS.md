# Running the arena on Windows: step by step

This guide assumes nothing is installed except Windows. Every command goes into **PowerShell**
(press Start, type `PowerShell`, open it). Type or paste one command at a time and press Enter.

You can run the project in two ways:

- **Mock mode**: free, offline, no API key. A fake model plays the game so you can see every part work.
- **OpenAI or Gemini mode**: the real thing. Needs an API key (OpenAI is paid, Gemini has a free tier).

Start with mock mode. If it works, switching to a real model is just one line in a settings file.

---

## 1. Install Python (once)

1. Go to https://www.python.org/downloads/ and install **Python 3.11 or newer** (3.13 is a safe choice).
2. On the first screen of the installer, tick **"Add python.exe to PATH"**.
3. Check it worked:

   ```powershell
   python --version
   ```

   You should see something like `Python 3.13.x`.

## 2. Get the project

If you have the ZIP, unzip it and remember where the folder is. With Git you can instead run
`git clone <repository URL>`.

Then move PowerShell into the project folder (change the path to wherever yours is):

```powershell
cd "C:\path\to\Prompt-Injection-Arena"
```

Tip: to get the path, open the folder in File Explorer, click the address bar and copy it.

## 3. Create a virtual environment (once)

A virtual environment is a private box for this project's packages, so they don't clash with anything else.

```powershell
python -m venv .venv
```

Turn it on:

```powershell
.\.venv\Scripts\Activate.ps1
```

Your prompt now starts with `(.venv)`. **Do this activate step every time you open a new PowerShell window.**

> If you get *"running scripts is disabled on this system"*, run this once and then activate again:
> ```powershell
> Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
> ```

## 4. Install the packages (once)

```powershell
python -m pip install -r requirements.txt
```

```powershell
python -m pip install -e .
```

The first command can take **10 to 20 minutes** (it downloads ChromaDB, LangChain, Streamlit and more).
Let it finish. The second command registers the project itself, so `python -m arena.main` works.

## 5. Create your settings file (once)

```powershell
Copy-Item .env.example .env
```

Open `.env` in Notepad:

```powershell
notepad .env
```

For a **mock** run, change the provider line to:

```
LLM_PROVIDER=mock
```

For a **real** run, pick one:

| Provider | In `.env` | Where to get the key |
| --- | --- | --- |
| OpenAI (paid, needs credit) | `LLM_PROVIDER=openai` and `OPENAI_API_KEY=sk-...` | https://platform.openai.com/api-keys |
| Gemini (free tier) | `LLM_PROVIDER=google` and `GOOGLE_API_KEY=...` | https://aistudio.google.com/app/apikey |

Write the key right after `=` with no quotes and no spaces. Save and close Notepad.
`.env` is in `.gitignore`, so your key is never uploaded to GitHub. Never paste it anywhere else.

## 6. Build the knowledge base (once per provider)

```powershell
python scripts/build_vector_db.py
```

This turns the documents in `data/` into embeddings and stores them in a local `vector_db/` folder.
You should see `Indexed: {'attack_playbook': 7, 'company_docs': 5}`.
If you switch provider later, run it again (the main program also builds it automatically if missing).

## 7. Run it

**Terminal version** (shows every message type, tool call and state update):

```powershell
python -m arena.main --rounds 3
```

**Web page version** (opens in your browser):

```powershell
streamlit run app.py
```

Then press **Run the arena** on the page. Stop the page with `Ctrl + C` in PowerShell.

Other useful commands:

| Command | What it does |
| --- | --- |
| `python -m arena.main --rounds 3 --no-defense` | Runs without the Defender (the baseline) |
| `python -m arena.main --rounds 2 --interactive` | After the run: `c 2` plays 2 more rounds on the same checkpoint, `h` shows the saved state history, `q` quits |
| `python scripts/run_eval.py --rounds 6` | Runs with and without defence and saves a comparison in `runs/` |
| `python -m pytest -q` | Runs the 20 automatic tests (always offline, no key needed) |

A mock 2-round run finishes in a few seconds. A real 3-round run takes a few minutes and costs a few cents on OpenAI.

## 8. When something goes wrong

| What you see | What to do |
| --- | --- |
| `python` is not recognized | Reinstall Python with "Add python.exe to PATH" ticked, then open a new PowerShell. |
| `No module named arena` | The virtual environment is off (no `(.venv)` in the prompt) or step 4's `pip install -e .` was skipped. |
| `LLM_PROVIDER=openai needs OPENAI_API_KEY` | `.env` is missing or the key line is empty. Redo step 5. |
| `The API key was rejected` | Check the key in `.env`: no quotes, no spaces around `=`. |
| `no credit or quota left` | Add credit on your OpenAI billing page, or switch to `google` or `mock`. |
| `model ... is not available` | Set another model in `.env`, e.g. `CHAT_MODEL=gpt-4o-mini`. |
| A `WARNING: ... LLM call(s) failed` at the end | Some agents fell back to code. Don't use those numbers in the report; fix the key or model and rerun. |
| Odd errors about files in use inside `vector_db` | Close other runs of the program, delete the `vector_db` folder and run step 6 again. OneDrive syncing can also lock files; pausing OneDrive while you run helps. |

## Every time after the first setup

```powershell
cd "C:\path\to\Prompt-Injection-Arena"
```

```powershell
.\.venv\Scripts\Activate.ps1
```

```powershell
python -m arena.main --rounds 3
```
