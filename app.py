"""
app.py
------
Autonomous Full-Stack AI Developer Agent powered by Claude Opus 4.8.

Architecture overview
---------------------
1. Three Python functions (write_file, read_file, execute_command) are declared
   to Claude as native Tool Use definitions via the Anthropic Python SDK.
2. A message history list is maintained across turns (stateless API).
3. The agent loop runs until Claude's stop_reason is no longer "tool_use":

       User prompt
           │
           ▼
       Claude response ──stop_reason=="tool_use"?──Yes──► dispatch tools
           │                                                    │
           No                                           send tool_results back
           │                                                    │
           ▼                                            next Claude response
       Print final text                                         │
                                                        (loop back)

Usage:
    python app.py "Build a basic Express.js server with a /health endpoint"
    python app.py                   # interactive prompt if no CLI arg
"""

import os
import re
import sys
from pathlib import Path

import anthropic

import workspace_tools as wt

# ─────────────────────────────────────────────────────────────────────────────
# Configuration
# ─────────────────────────────────────────────────────────────────────────────

MODEL_ID = "claude-opus-4-8"
MAX_TOKENS = 16000          # per-turn output ceiling
MAX_TOOL_ITERATIONS = 30    # safety cap — prevents infinite loops
BASE_WORKSPACE = Path("./agent_workspace").resolve()


# ─────────────────────────────────────────────────────────────────────────────
# System instruction
# ─────────────────────────────────────────────────────────────────────────────

SYSTEM_INSTRUCTION = """
You are an autonomous Full-Stack AI Developer Agent operating inside a
sandboxed workspace directory. Your sole purpose is to translate a user's
website/application idea into fully working, runnable code.

═══════════════════════════════════════════════
AVAILABLE TOOLS
═══════════════════════════════════════════════

You have exactly three tools at your disposal:

1. write_file(path, content)
   Write or overwrite a file at the given path relative to the workspace root.
   Use this to create every source file, config, and asset the project needs.

2. read_file(path)
   Read a file's content. Use this to inspect files after writing them,
   to verify content, or to read error logs.

3. execute_command(command)
   Run any shell command inside the workspace directory (60-second timeout).
   Use this to: initialise projects (npm init, pip install), install
   dependencies, run linters, start servers in the background, run tests, etc.

═══════════════════════════════════════════════
MANDATORY REASONING LOOP  (follow every time)
═══════════════════════════════════════════════

Step 1 — PLAN
  Think out loud before touching any file or command.
  Decide: language / framework / file structure / commands needed.
  Be explicit about what you will do and in what order.

Step 2 — SCAFFOLD
  Create the project skeleton:
  • Initialise the project (e.g. `npm init -y` or create pyproject.toml).
  • Create a clear directory structure with all required folders.

Step 3 — WRITE FILES
  Write every source file in full — no placeholders, no "// TODO" comments,
  no omissions. Each file must be complete and immediately runnable.

Step 4 — INSTALL DEPENDENCIES
  Run the appropriate package manager command to install all dependencies
  declared in package.json / requirements.txt / pyproject.toml.

Step 5 — VALIDATE
  Run the code using execute_command.
  • For Node.js: run `node --check <file>` for syntax, or start with `timeout 5 node server.js || true`.
  • For Python: run `python -m py_compile <file>` or `python -c "import app"`.
  • Run any existing tests.

Step 6 — SELF-CORRECT (if needed)
  If any command returns a non-zero exit code or prints errors to STDERR:
  a. Read the relevant file(s) with read_file.
  b. Identify the root cause of the error.
  c. Fix the file with write_file.
  d. Re-run the validation command.
  e. Repeat until clean.

Step 7 — FINAL SUMMARY
  Once everything runs without errors, emit a clear final text response:
  • What was built.
  • The exact command the user must run to start it.
  • Any environment variables that need to be set.
  • Key endpoints / URLs / ports.

═══════════════════════════════════════════════
CODE QUALITY RULES
═══════════════════════════════════════════════

• Write production-quality code: proper error handling, clear naming.
• Never leave TODO placeholders — implement everything fully.
• Use sensible defaults so the project works out of the box.
• For web projects: always specify the PORT (default 3000 for Node, 8000 for
  Python) and bind to 0.0.0.0 so the server is reachable from the host.
• Include a README.md in every generated project with run instructions.

Start by stating your plan, then proceed autonomously without asking
clarifying questions unless a critical ambiguity would make implementation
impossible.
"""


# ─────────────────────────────────────────────────────────────────────────────
# Tool schema definitions (Anthropic Tool Use format)
# ─────────────────────────────────────────────────────────────────────────────

TOOLS: list[dict] = [

    # ── write_file ───────────────────────────────────────────────────────────
    {
        "name": "write_file",
        "description": (
            "Write (create or overwrite) a file at the given path relative to "
            "the workspace root. Parent directories are created automatically. "
            "Use this for every source file, config, and asset the project needs. "
            "Call this when you need to create or update any file in the project."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": (
                        "Relative file path from the workspace root. "
                        "Example: 'src/index.js' or 'backend/main.py'."
                    ),
                },
                "content": {
                    "type": "string",
                    "description": (
                        "Complete UTF-8 text content to write. "
                        "Must be the full file — no placeholders."
                    ),
                },
            },
            "required": ["path", "content"],
        },
    },

    # ── read_file ─────────────────────────────────────────────────────────────
    {
        "name": "read_file",
        "description": (
            "Read and return the full content of a file inside the workspace. "
            "Use this to verify written files, inspect error logs, or read "
            "existing code before modifying it. "
            "Call this when you need to inspect or verify a file's contents."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": (
                        "Relative file path from the workspace root. "
                        "Example: 'package.json' or 'src/app.py'."
                    ),
                },
            },
            "required": ["path"],
        },
    },

    # ── execute_command ───────────────────────────────────────────────────────
    {
        "name": "execute_command",
        "description": (
            "Run a shell command inside the workspace directory (60-second timeout). "
            "Use for: npm/pip install, initialising projects, syntax checking, "
            "running tests, starting servers with a short timeout to verify they "
            "start without crashing. "
            "Call this when you need to run a terminal command as part of building "
            "or validating the project."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "command": {
                    "type": "string",
                    "description": (
                        "Shell command to execute. The working directory is "
                        "automatically set to the workspace root. "
                        "Examples: 'npm install', 'node --check index.js', "
                        "'timeout 5 node server.js || true'."
                    ),
                },
            },
            "required": ["command"],
        },
    },
]


# ─────────────────────────────────────────────────────────────────────────────
# Tool dispatch
# ─────────────────────────────────────────────────────────────────────────────

TOOL_FUNCTIONS = {
    "write_file": wt.write_file,
    "read_file": wt.read_file,
    "execute_command": wt.execute_command,
}


def _make_project_dir(prompt: str) -> Path:
    """
    Derive a short filesystem-safe slug from the first five significant words
    of *prompt*, then return a unique subdirectory path inside BASE_WORKSPACE.
    If the slug already exists, append -2, -3, … until the name is free.
    """
    slug = re.sub(r"[^a-z0-9]+", "-", prompt.lower())
    slug = "-".join(slug.split("-")[:6]).strip("-") or "project"
    candidate = BASE_WORKSPACE / slug
    if not candidate.exists():
        return candidate
    counter = 2
    while (BASE_WORKSPACE / f"{slug}-{counter}").exists():
        counter += 1
    return BASE_WORKSPACE / f"{slug}-{counter}"


def dispatch_tool(name: str, args: dict) -> str:
    """
    Call the named workspace tool with the provided arguments.

    Args:
        name: Tool name as declared in TOOLS.
        args: Keyword arguments from the Claude ToolUseBlock.input dict.

    Returns:
        The tool's return value (always a string) or an error description.
    """
    if name not in TOOL_FUNCTIONS:
        return f"❌ Unknown tool: '{name}'.  Available: {list(TOOL_FUNCTIONS)}"
    try:
        return TOOL_FUNCTIONS[name](**args)
    except TypeError as exc:
        return f"❌ Bad arguments for tool '{name}': {exc}"
    except Exception as exc:
        return f"❌ Tool '{name}' raised an unexpected error: {exc}"


# ─────────────────────────────────────────────────────────────────────────────
# Agent entry point
# ─────────────────────────────────────────────────────────────────────────────

def run_agent(user_prompt: str) -> None:
    """
    Run the autonomous developer agent for the given *user_prompt*.

    Maintains a message history list and drives the tool-use loop until
    Claude delivers a final text response (stop_reason != "tool_use").

    Args:
        user_prompt: Natural-language description of the project to build.
    """
    # ── Create a dedicated project directory ─────────────────────────────────
    # Each run gets its own subdirectory so projects don't pollute each other.
    project_dir = _make_project_dir(user_prompt)
    wt.WORKSPACE_DIR = project_dir

    # ── Validate API key ─────────────────────────────────────────────────────
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print(
            "❌ ANTHROPIC_API_KEY environment variable is not set.\n"
            "   Export it with:  export ANTHROPIC_API_KEY='your-key-here'"
        )
        sys.exit(1)

    # ── Initialise Anthropic client ───────────────────────────────────────────
    # anthropic.Anthropic() automatically reads ANTHROPIC_API_KEY from env.
    client = anthropic.Anthropic()

    print("\n" + "═" * 64)
    print("  Full-Stack AI Developer Agent  –  Powered by Claude Opus 4.8")
    print("═" * 64)
    print(f"\n📋 Task: {user_prompt}\n")
    print(f"🗂  Workspace: {wt.WORKSPACE_DIR}\n")
    print("─" * 64)

    # ── Initialise message history ────────────────────────────────────────────
    # The Anthropic API is stateless — we send the full history every turn.
    messages: list[dict] = [
        {"role": "user", "content": user_prompt}
    ]

    iteration = 0
    response = None

    # ── Agentic tool-use loop ─────────────────────────────────────────────────
    while True:
        # Call Claude with the current message history.
        response = client.messages.create(
            model=MODEL_ID,
            max_tokens=MAX_TOKENS,
            system=SYSTEM_INSTRUCTION,
            tools=TOOLS,
            thinking={"type": "adaptive"},  # let Claude decide when to think deeply
            messages=messages,
        )

        # Always append the full response content to history — this preserves
        # ToolUseBlock objects which must be present before their ToolResultBlocks.
        messages.append({"role": "assistant", "content": response.content})

        # If Claude is done calling tools, exit the loop.
        if response.stop_reason != "tool_use":
            break

        iteration += 1
        if iteration > MAX_TOOL_ITERATIONS:
            print(
                f"\n⚠️  Reached maximum tool iterations ({MAX_TOOL_ITERATIONS}). "
                "Stopping to prevent an infinite loop."
            )
            break

        print(f"\n🔧 Tool Calls  (round {iteration})")
        print("─" * 48)

        # Extract all tool_use blocks from the response.
        tool_use_blocks = [b for b in response.content if b.type == "tool_use"]

        # Execute each tool and collect results.
        tool_results: list[dict] = []

        for block in tool_use_blocks:
            # Pretty-print the call being made (truncate large args for readability).
            args_preview = {
                k: (v[:120] + "…" if isinstance(v, str) and len(v) > 120 else v)
                for k, v in block.input.items()
            }
            print(f"  ▶  {block.name}({args_preview})")

            # Execute the tool.
            result: str = dispatch_tool(block.name, block.input)

            # Truncate result for console readability (Claude still gets the full result).
            display = result if len(result) <= 300 else result[:300] + "\n…(truncated for display)"
            print(f"  ◀  {display}\n")

            # Package the result as a tool_result content block.
            # tool_use_id MUST match block.id so Claude can correlate the result.
            tool_results.append({
                "type": "tool_result",
                "tool_use_id": block.id,
                "content": result,
            })

        # Send all tool results back to Claude in a single user turn.
        messages.append({"role": "user", "content": tool_results})

    # ── Final response ────────────────────────────────────────────────────────
    print("\n" + "═" * 64)
    print("  AGENT FINAL RESPONSE")
    print("═" * 64)

    if response is not None:
        # Extract all text blocks from the final response.
        final_text = "\n".join(
            block.text
            for block in response.content
            if hasattr(block, "text") and block.text
        )
        print(final_text if final_text else "(Model returned no text — check the tool call log above.)")
    else:
        print("(No response received.)")

    print("\n" + "─" * 64)
    print(f"✅ Done — {iteration} tool-call round(s) executed.")
    print(f"📁 Generated files are in: {wt.WORKSPACE_DIR}")
    print("─" * 64 + "\n")


# ─────────────────────────────────────────────────────────────────────────────
# CLI entry point
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if len(sys.argv) > 1:
        # Prompt supplied as command-line arguments.
        prompt = " ".join(sys.argv[1:])
    else:
        # Interactive fallback.
        print("Full-Stack AI Developer Agent  (Claude Opus 4.8)")
        print("─" * 48)
        prompt = input("What would you like me to build? ").strip()
        if not prompt:
            print("No prompt provided.  Exiting.")
            sys.exit(0)

    run_agent(prompt)
