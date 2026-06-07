"""
workspace_tools.py
------------------
Safe, sandboxed filesystem and shell utilities for the AI Developer Agent.

All file I/O is strictly confined to WORKSPACE_DIR. Any attempt by the model
to escape the sandbox via path traversal (e.g. "../../../etc/passwd") is caught
and rejected before it ever reaches the OS.

These three functions are exposed directly to Gemini as callable tools:
    - write_file      : create or overwrite a file inside the workspace
    - read_file       : read a file's content
    - execute_command : run a shell command inside the workspace directory
"""

import os
import subprocess
from pathlib import Path

# ---------------------------------------------------------------------------
# Workspace root – the agent is forbidden from touching anything outside here.
# ---------------------------------------------------------------------------
WORKSPACE_DIR: Path = Path("./agent_workspace").resolve()


# ---------------------------------------------------------------------------
# Safety gate
# ---------------------------------------------------------------------------

def safe_path(relative_path: str) -> Path:
    """
    Resolve *relative_path* against WORKSPACE_DIR and verify the result still
    sits inside the workspace.  Raises ValueError on directory-traversal.

    Args:
        relative_path: A path string that may include sub-directories but must
                       not escape the workspace root (no ".." shenanigans).

    Returns:
        An absolute Path guaranteed to be inside WORKSPACE_DIR.

    Raises:
        ValueError: If the resolved path escapes WORKSPACE_DIR.
    """
    # Strip leading path separators so the input is always treated as relative.
    cleaned: str = relative_path.lstrip("/").lstrip("\\")
    resolved: Path = (WORKSPACE_DIR / cleaned).resolve()

    # Path.is_relative_to() is available from Python 3.9+.
    # It raises ValueError when resolved is outside WORKSPACE_DIR.
    try:
        resolved.relative_to(WORKSPACE_DIR)
    except ValueError:
        raise ValueError(
            f"⛔  Path traversal detected: '{relative_path}' resolves to "
            f"'{resolved}', which is outside the workspace '{WORKSPACE_DIR}'."
        )

    return resolved


# ---------------------------------------------------------------------------
# Tool 1 – write_file
# ---------------------------------------------------------------------------

def write_file(path: str, content: str) -> str:
    """
    Write *content* to *path* inside the workspace, creating any missing
    intermediate directories automatically.

    Args:
        path:    Relative file path from WORKSPACE_DIR (e.g. "src/index.js").
        content: Full UTF-8 text content to write.  Overwrites if the file
                 already exists.

    Returns:
        A human-readable success message including the resolved absolute path,
        or an error message if the operation fails.
    """
    try:
        abs_path: Path = safe_path(path)
        abs_path.parent.mkdir(parents=True, exist_ok=True)
        abs_path.write_text(content, encoding="utf-8")
        return f"✅ File written: {abs_path}  ({len(content)} bytes)"
    except ValueError as exc:
        # Re-raised from safe_path – sandbox violation.
        return f"❌ Security error – {exc}"
    except OSError as exc:
        return f"❌ OS error writing '{path}': {exc}"


# ---------------------------------------------------------------------------
# Tool 2 – read_file
# ---------------------------------------------------------------------------

def read_file(path: str) -> str:
    """
    Read and return the UTF-8 content of a file inside the workspace.

    Args:
        path: Relative file path from WORKSPACE_DIR.

    Returns:
        The file's text content on success, or a descriptive error string if
        the file does not exist, is a directory, or cannot be read.
    """
    try:
        abs_path: Path = safe_path(path)
    except ValueError as exc:
        return f"❌ Security error – {exc}"

    if not abs_path.exists():
        return f"❌ File not found: {abs_path}"
    if not abs_path.is_file():
        return f"❌ Path is not a regular file: {abs_path}"

    try:
        text = abs_path.read_text(encoding="utf-8")
        return text if text else "(file is empty)"
    except OSError as exc:
        return f"❌ OS error reading '{path}': {exc}"


# ---------------------------------------------------------------------------
# Tool 3 – execute_command
# ---------------------------------------------------------------------------

def execute_command(command: str) -> str:
    """
    Run a shell command inside WORKSPACE_DIR with a 60-second timeout.

    The subprocess's working directory is set to WORKSPACE_DIR, so commands
    like ``npm install`` or ``node server.js`` resolve against the workspace
    without the model needing to prefix anything.

    Both stdout and stderr are captured and returned together so the model can
    read error messages and self-correct.

    Args:
        command: A shell command string.
                 Examples: "npm install", "node index.js", "python -m pytest"

    Returns:
        A string containing labelled STDOUT, STDERR, and the process return
        code.  Returns a descriptive error string on timeout or OS failure.

    Security note:
        This executes arbitrary shell commands with the privileges of the
        Python process.  It is intentionally unrestricted so the agent can
        install packages, run servers, etc.  Deploy only in isolated
        environments (Docker, VMs, sandboxes).
    """
    # Guarantee the workspace root exists before we set it as cwd.
    WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)

    try:
        result = subprocess.run(
            command,
            shell=True,
            cwd=str(WORKSPACE_DIR),
            capture_output=True,
            text=True,
            timeout=60,
        )

        sections: list[str] = []

        if result.stdout.strip():
            sections.append(f"STDOUT:\n{result.stdout.rstrip()}")

        if result.stderr.strip():
            sections.append(f"STDERR:\n{result.stderr.rstrip()}")

        sections.append(f"Return code: {result.returncode}")

        return "\n\n".join(sections) if sections else "(command produced no output)"

    except subprocess.TimeoutExpired:
        return "❌ Command timed out after 60 seconds."
    except FileNotFoundError as exc:
        # The shell binary itself wasn't found – very unusual.
        return f"❌ Shell not found: {exc}"
    except OSError as exc:
        return f"❌ OS error executing command: {exc}"
