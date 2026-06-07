# Full-Stack AI Developer Agent

An autonomous coding agent powered by **Claude Opus 4.8** (Anthropic) that accepts a website or application idea, generates all the code, installs dependencies, validates the result, and self-corrects any errors — all without human intervention.

---

## How It Works

```
User prompt  →  Claude Opus 4.8  →  Plan
                    │
                    ▼
              write_file / execute_command / read_file  (tool loop)
                    │
              self-correct on errors
                    │
                    ▼
              Final text summary  +  ready-to-run project in ./agent_workspace/
```

The agent follows a strict **Plan → Scaffold → Write → Install → Validate → Self-Correct → Summarise** loop driven by Claude's native Tool Use API.

---

## Prerequisites

| Requirement | Version |
|-------------|---------|
| Python | 3.9 or later |
| pip | any recent version |
| Node.js *(optional)* | 18+ if the agent builds Node/Express projects |
| An Anthropic API key | [console.anthropic.com](https://console.anthropic.com) |

---

## Setup

### 1. Clone or copy the project

```bash
cd full-stack-agent
```

### 2. Create and activate a virtual environment

```bash
python -m venv .venv

# Linux / macOS
source .venv/bin/activate

# Windows (PowerShell)
.venv\Scripts\Activate.ps1
```

### 3. Install Python dependencies

```bash
pip install -r requirements.txt
```

### 4. Set the Anthropic API key

Get your key from **[console.anthropic.com](https://console.anthropic.com)**.

```bash
# Linux / macOS
export ANTHROPIC_API_KEY="your-api-key-here"

# Windows PowerShell
$env:ANTHROPIC_API_KEY = "your-api-key-here"

# Windows CMD
set ANTHROPIC_API_KEY=your-api-key-here
```

> **Tip:** Add the export line to your `~/.bashrc` / `~/.zshrc` to make it permanent.

---

## Running the Agent

### Option A – Pass the prompt as a CLI argument (recommended)

```bash
python app.py "Build a basic Express.js REST API with GET /health and GET /users endpoints, running on port 3000"
```

### Option B – Interactive mode

```bash
python app.py
# You will be prompted: "What would you like me to build?"
```

---

## Example Prompts

```bash
# Minimal Express.js server
python app.py "Scaffold a basic Express Node.js server with a /health endpoint that returns JSON status"

# Full CRUD API
python app.py "Build a Node.js Express REST API for a todo list with GET, POST, PUT, DELETE endpoints and in-memory storage"

# Python FastAPI backend
python app.py "Create a FastAPI Python backend with a /items endpoint supporting GET and POST, running on port 8000"

# Static HTML landing page
python app.py "Build a responsive HTML/CSS/JS landing page for a SaaS product called CloudNotes with a hero section, features, and pricing"

# React + Vite frontend
python app.py "Scaffold a React app using Vite with a counter component, styled with plain CSS, and a header navbar"
```

---

## Project Structure

```
full-stack-agent/
├── app.py                  ← Agent entry point & Claude tool-use loop
├── workspace_tools.py      ← Sandboxed file I/O and shell execution tools
├── requirements.txt        ← Python dependencies
├── README.md               ← This file
└── agent_workspace/        ← Created at runtime; all generated code lives here
    └── <your project>/
```

> The `agent_workspace/` directory is created automatically on first run. Every file the agent writes is confined to this directory — it cannot read or write outside it.

---

## Configuration

Edit the constants at the top of `app.py` if needed:

| Constant | Default | Description |
|----------|---------|-------------|
| `MODEL_ID` | `claude-opus-4-8` | Claude model to use |
| `MAX_TOKENS` | `16000` | Maximum output tokens per response |
| `MAX_TOOL_ITERATIONS` | `30` | Safety cap on tool-call rounds |

---

## Security Notes

- **Sandbox:** All file operations are restricted to `./agent_workspace/` via `safe_path()` in `workspace_tools.py`. Path traversal attempts raise a `ValueError` before touching the OS.
- **Shell access:** `execute_command` runs arbitrary shell commands as the current user. Run the agent inside a Docker container or VM for production use.
- **API key:** Never commit your `ANTHROPIC_API_KEY` to source control. Use environment variables or a secrets manager.

---

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| `ANTHROPIC_API_KEY environment variable is not set` | Run `export ANTHROPIC_API_KEY="..."` before executing the script |
| `ModuleNotFoundError: No module named 'anthropic'` | Run `pip install -r requirements.txt` inside your virtual environment |
| Agent loops without terminating | Reduce `MAX_TOOL_ITERATIONS` or simplify your prompt |
| Node.js commands fail | Ensure `node` and `npm` are installed and on your `PATH` |

---

## License

MIT — use freely, hack openly.
