import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from typing import Any, Dict, List, Optional
import msvcrt


def _repo_path(*parts: str) -> str:
    here = os.path.abspath(os.path.dirname(__file__))
    return os.path.join(here, *parts)


def _state_path() -> str:
    return _repo_path(".codex", "tts", "wrapper_state.json")


def _load_state() -> Dict[str, Any]:
    path = _state_path()
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_state(state: Dict[str, Any]) -> None:
    path = _state_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
    except Exception:
        pass


def _sessions_path() -> str:
    return _repo_path(".codex", "tts", "sessions.json")


def _load_sessions() -> Dict[str, Any]:
    path = _sessions_path()
    if not os.path.exists(path):
        return {"sessions": {}}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            if "sessions" not in data:
                data["sessions"] = {}
            return data
    except Exception:
        return {"sessions": {}}


def _save_sessions(data: Dict[str, Any]) -> None:
    path = _sessions_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception:
        pass


def _session_log_path(session_id: str) -> str:
    return _repo_path(".codex", "tts", "sessions", f"{session_id}.log")


def _select_session_interactive(items: List[str], current: Optional[str]) -> Optional[str]:
    if not items:
        return None
    display_items = ["<New session>"] + items
    idx = 0
    if current in items:
        idx = items.index(current) + 1
    while True:
        os.system("cls")
        print("Select session (Up/Down to choose, Enter to select, N for new):")
        for i, sid in enumerate(display_items):
            prefix = ">" if i == idx else " "
            if sid == "<New session>":
                print(f"{prefix} {sid}")
                continue
            marker = " *" if sid == current else ""
            print(f"{prefix} {sid}{marker}")
        key = msvcrt.getch()
        if key in (b"\r", b"\n"):
            if idx == 0:
                return None
            return display_items[idx]
        if key == b"\x1b":  # ESC keeps current
            return current
        if key == b"\xe0":  # arrow keys
            key2 = msvcrt.getch()
            if key2 == b"H":  # up
                idx = (idx - 1) % len(display_items)
            elif key2 == b"P":  # down
                idx = (idx + 1) % len(display_items)


def _print_recent_exchanges(repo_root: str, session_id: str, limit: int = 5) -> None:
    log_path = _session_log_path(session_id)
    if not os.path.exists(log_path):
        return
    try:
        lines = open(log_path, "r", encoding="utf-8").read().splitlines()
    except Exception:
        return

    exchanges: List[Dict[str, str]] = []
    current_prompt = None
    current_answer_lines: List[str] = []
    in_assistant = False

    def flush():
        nonlocal current_prompt, current_answer_lines
        if current_prompt and current_answer_lines:
            exchanges.append(
                {"prompt": current_prompt, "answer": "\n".join(current_answer_lines).strip()}
            )
        current_prompt = None
        current_answer_lines = []

    for line in lines:
        # Keep per-session log separators for readability.
        if line.startswith("PROMPT: "):
            flush()
            current_prompt = line.split("PROMPT: ", 1)[1].strip()
            in_assistant = False
            continue
        if line == "ASSISTANT:":
            in_assistant = True
            current_answer_lines = []
            continue
        if in_assistant:
            current_answer_lines.append(line)

    flush()

    if not exchanges:
        return

    print("Recent exchanges:")
    for ex in exchanges[-limit:]:
        print(f"You> {ex['prompt']}")
        print(f"Codex> {ex['answer']}")


def _speak(text: str) -> None:
    python = _repo_path(".venv", "Scripts", "python.exe")
    speak = _repo_path(".codex", "tts", "speak.py")
    if not os.path.exists(python) or not os.path.exists(speak):
        return
    payload = json.dumps({"last_assistant_message": text}, ensure_ascii=False)
    subprocess.run(
        [python, speak],
        input=payload.encode("utf-8"),
        text=False,
        check=False,
    )


def _extract_text_from_content(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: List[str] = []
        for item in content:
            if isinstance(item, dict):
                if "text" in item and isinstance(item["text"], str):
                    parts.append(item["text"])
                elif "output_text" in item and isinstance(item["output_text"], str):
                    parts.append(item["output_text"])
            elif isinstance(item, str):
                parts.append(item)
        return "".join(parts)
    if isinstance(content, dict):
        if "text" in content and isinstance(content["text"], str):
            return content["text"]
        if "output_text" in content and isinstance(content["output_text"], str):
            return content["output_text"]
    return ""


def _get_item_id(ev: Dict[str, Any]) -> Optional[str]:
    if "item_id" in ev:
        return str(ev["item_id"])
    item = ev.get("item")
    if isinstance(item, dict) and "id" in item:
        return str(item["id"])
    if "id" in ev:
        return str(ev["id"])
    return None


def _is_assistant_message_item(ev: Dict[str, Any]) -> bool:
    item = ev.get("item")
    if isinstance(item, dict):
        return item.get("type") == "message" and item.get("role") == "assistant"
    msg = ev.get("message")
    if isinstance(msg, dict):
        return msg.get("role") == "assistant"
    return False


def _get_item_text(ev: Dict[str, Any]) -> str:
    item = ev.get("item")
    if isinstance(item, dict):
        if "content" in item:
            return _extract_text_from_content(item["content"])
        if "output_text" in item:
            return _extract_text_from_content(item["output_text"])
    if "output_text" in ev:
        return _extract_text_from_content(ev["output_text"])
    if "text" in ev:
        return _extract_text_from_content(ev["text"])
    return ""


def _find_codex() -> Optional[str]:
    codex_cmd = os.environ.get("CODEX_CLI")
    if codex_cmd:
        return codex_cmd
    # Prefer .cmd on Windows to avoid PowerShell execution policy issues.
    codex_cmd = shutil.which("codex.cmd") or shutil.which("codex")
    if codex_cmd:
        return codex_cmd
    appdata = os.environ.get("APPDATA")
    if appdata:
        candidate = os.path.join(appdata, "npm", "codex.cmd")
        if os.path.exists(candidate):
            return candidate
    return None


def _run_exec_json(codex_cmd: str, prompt: str, pretty: bool, repo_root: str) -> int:
    args = [
        "exec",
        "--json",
        "--skip-git-repo-check",
        "--disable",
        "responses_websockets",
        "--disable",
        "responses_websockets_v2",
        "-C",
        repo_root,
        prompt,
    ]
    env = os.environ.copy()
    proc = subprocess.Popen(
        [codex_cmd, *args],
        stdin=None,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        env=env,
    )

    buffers: Dict[str, str] = {}
    printed_ids = set()

    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.rstrip("\n")
        if line and not pretty:
            print(line)
        try:
            ev = json.loads(line)
        except Exception:
            # Always show non-JSON lines (errors, warnings).
            if line:
                print(line)
            continue

        item_id = _get_item_id(ev)
        ev_type = ev.get("type", "")

        if "delta" in ev and isinstance(ev["delta"], dict):
            delta_text = ""
            if "content" in ev["delta"]:
                delta_text = _extract_text_from_content(ev["delta"]["content"])
            else:
                delta_text = _extract_text_from_content(ev["delta"])
            if delta_text and item_id:
                buffers[item_id] = buffers.get(item_id, "") + delta_text
                if pretty and _is_assistant_message_item(ev):
                    print(delta_text, end="", flush=True)
                    printed_ids.add(item_id)

        if ev_type.endswith("/completed") and _is_assistant_message_item(ev):
            text = _get_item_text(ev)
            if not text and item_id and item_id in buffers:
                text = buffers.pop(item_id)
            if text:
                if pretty:
                    if item_id in printed_ids:
                        print("", flush=True)
                    else:
                        print(f"Assistant> {text}")
                _speak(text)

    return proc.wait()


def _run_exec_file(codex_cmd: str, prompt: str, repo_root: str, state: Dict[str, Any]) -> int:
    env = os.environ.copy()

    out_dir = os.path.join(repo_root, ".codex", "tts")
    os.makedirs(out_dir, exist_ok=True)
    out_file = os.path.join(out_dir, "last_message.txt")

    session_path = os.path.join(repo_root, ".codex", "tts", "last_session.txt")
    session_id = state.get("session_id") or None
    if not session_id and os.path.exists(session_path):
        try:
            session_id = open(session_path, "r", encoding="utf-8").read().strip()
        except Exception:
            session_id = None

    args: List[str] = [
        "exec",
        "--skip-git-repo-check",
        "-C",
        repo_root,
        "--output-last-message",
        out_file,
        "--color",
        "never",
    ]
    if state.get("model"):
        args += ["--model", state["model"]]
    if state.get("sandbox"):
        args += ["--sandbox", state["sandbox"]]
    if state.get("approval"):
        args += ["--ask-for-approval", state["approval"]]
    if state.get("profile"):
        args += ["--profile", state["profile"]]
    if session_id:
        args += ["resume", session_id]
    prompt_prefixes = []
    if state.get("mode_compact"):
        prompt_prefixes.append("Be concise.")
    if state.get("mode_plan"):
        prompt_prefixes.append("Provide a brief plan before details.")
    if prompt_prefixes:
        prompt = " ".join(prompt_prefixes) + "\n\n" + prompt
    args.append(prompt)
    proc = subprocess.Popen(
        [codex_cmd, *args],
        stdin=None,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        env=env,
    )

    log_path = os.path.join(out_dir, "exec_transcript.log")
    try:
        log_f = open(log_path, "a", encoding="utf-8")
    except Exception:
        log_f = None
    if log_f:
        log_f.write("\n" + ("-" * 40) + "\n")
        if session_id:
            log_f.write(f"SESSION: {session_id}\n")
        log_f.write(f"PROMPT: {prompt}\n")

    assert proc.stdout is not None
    expect_tokens = False
    current_usage: Dict[str, str] = {}
    for line in proc.stdout:
        line = line.rstrip("\n")
        if log_f:
            log_f.write(line + "\n")
        # Only surface errors/warnings to keep the UI clean.
        if line and any(k in line for k in ("ERROR", "warning", "Reconnecting")):
            print(line)
        if line.strip() == "tokens used":
            expect_tokens = True
            continue
        if expect_tokens:
            raw = line.strip()
            if raw.isdigit():
                last = int(raw)
                state["last_tokens"] = last
                state["total_tokens"] = int(state.get("total_tokens") or 0) + last
                current_usage = {"total": str(last)}
                state["last_usage"] = current_usage
                _save_state(state)
                expect_tokens = False
            elif raw:
                # Parse native-style usage lines
                # e.g., "Token usage: total=1,002,890 input=907,698 (+ 14,594,048 cached) output=95,192 (reasoning 43,712)"
                if "Token usage:" in raw:
                    raw = raw.split("Token usage:", 1)[1].strip()
                parts = raw.split()
                for part in parts:
                    if "=" in part:
                        k, v = part.split("=", 1)
                        current_usage[k.strip()] = v.strip().strip(",")
                if current_usage:
                    state["last_usage"] = current_usage
                    _save_state(state)
                expect_tokens = False
        if "session id:" in line:
            sid = line.split("session id:", 1)[1].strip()
            if sid:
                try:
                    with open(session_path, "w", encoding="utf-8") as sf:
                        sf.write(sid)
                except Exception:
                    pass
                state["session_id"] = sid
                _save_state(state)
                sessions = _load_sessions()
                sessions["sessions"][sid] = sessions["sessions"].get(sid, {})
                sessions["sessions"][sid]["last_seen"] = datetime.now().isoformat(timespec="seconds")
                _save_sessions(sessions)
                if log_f:
                    log_f.write(f"SESSION: {sid}\n")

    rc = proc.wait()
    if os.path.exists(out_file):
        try:
            text = open(out_file, "r", encoding="utf-8").read().strip()
        except Exception:
            text = ""
        if text:
            if log_f:
                log_f.write("ASSISTANT:\n")
                log_f.write(text + "\n")
            # Per-session log
            if state.get("session_id"):
                s_log = _session_log_path(state["session_id"])
                os.makedirs(os.path.dirname(s_log), exist_ok=True)
                try:
                    with open(s_log, "a", encoding="utf-8") as sf:
                        sf.write("\n" + ("-" * 20) + "\n")
                        sf.write(f"PROMPT: {prompt}\n")
                        sf.write("ASSISTANT:\n")
                        sf.write(text + "\n")
                except Exception:
                    pass
            print(f"Codex> {text}")
            print("")
            _speak(text)
    if log_f:
        log_f.close()
    return rc


def main() -> int:
    args = sys.argv[1:]
    pretty = True
    stream = False
    if "--raw" in args:
        pretty = False
    if "--stream" in args:
        stream = True

    codex_cmd = _find_codex()
    if not codex_cmd:
        print("Could not find Codex CLI. Set CODEX_CLI to the full path.", file=sys.stderr)
        return 1

    repo_root = os.path.abspath(os.path.dirname(__file__))

    state = _load_state()
    if "--session" in args:
        try:
            idx = args.index("--session")
            sid = args[idx + 1]
            state["session_id"] = sid
            _save_state(state)
        except Exception:
            pass
    sessions = _load_sessions()
    if "--session" not in args and sessions["sessions"]:
        items = list(sessions["sessions"].keys())
        choice = _select_session_interactive(items, state.get("session_id"))
        if choice is None:
            state.pop("session_id", None)
            _save_state(state)
            # Remove last_session.txt to ensure a fresh session.
            try:
                session_path = os.path.join(repo_root, ".codex", "tts", "last_session.txt")
                if os.path.exists(session_path):
                    os.remove(session_path)
            except Exception:
                pass
        else:
            state["session_id"] = choice
            _save_state(state)

    print("Codex TTS wrapper (exec mode). Type /help for wrapper commands.")
    if state.get("session_id"):
        _print_recent_exchanges(repo_root, state["session_id"])
    while True:
        try:
            prompt = input("You> ").strip()
        except EOFError:
            print()
            if state.get("session_id"):
                sid = state["session_id"]
                print(f"Resume this session with: .venv\\Scripts\\python.exe .\\codex-tts-json.py --session {sid}")
            break
        if not prompt:
            continue
        if prompt.lower() in ("/exit", "/quit"):
            last_usage = state.get("last_usage")
            if isinstance(last_usage, dict) and last_usage:
                # Reconstruct native-style line as best as possible.
                pieces = []
                for key in ("total", "input", "output"):
                    if key in last_usage:
                        pieces.append(f"{key}={last_usage[key]}")
                if pieces:
                    print("Token usage: " + " ".join(pieces))
            elif state.get("total_tokens") is not None:
                total = state.get("total_tokens")
                last = state.get("last_tokens")
                if last is not None:
                    print(f"Token usage: total={total} (last turn={last})")
                else:
                    print(f"Token usage: total={total}")
            if state.get("session_id"):
                sid = state["session_id"]
                print(f"To continue this session, run .venv\\Scripts\\python.exe .\\codex-tts-json.py --session {sid}")
            break
        if prompt.lower() == "/help":
            print("Wrapper commands (not native Codex TUI):")
            print("/context      Show current wrapper state")
            print("/model <name> Set model for future runs")
            print("/compact      Toggle concise mode")
            print("/plan         Toggle plan-first mode")
            print("/skills       Ask Codex to list skills for this repo")
            print("/mcp [args]   Run `codex mcp` in a subprocess")
            print("/sessions     List known sessions")
            print("/session use <id>   Switch session")
            print("/session name <label>   Label current session")
            print("/new          Start a fresh session")
            print("/reset        Clear session resume state")
            print("/exit         Quit")
            print("CLI resume:   .venv\\Scripts\\python.exe .\\codex-tts-json.py --session <id>")
            continue
        if prompt.lower() == "/context":
            session_path = os.path.join(repo_root, ".codex", "tts", "last_session.txt")
            session_id = ""
            if os.path.exists(session_path):
                try:
                    session_id = open(session_path, "r", encoding="utf-8").read().strip()
                except Exception:
                    session_id = ""
            print("Wrapper state:")
            print(f"session_id: {session_id or '(none)'}")
            print(f"model: {state.get('model') or '(default)'}")
            print(f"sandbox: {state.get('sandbox') or '(default)'}")
            print(f"approval: {state.get('approval') or '(default)'}")
            print(f"profile: {state.get('profile') or '(default)'}")
            print(f"compact: {bool(state.get('mode_compact'))}")
            print(f"plan: {bool(state.get('mode_plan'))}")
            continue
        if prompt.lower() == "/sessions":
            sessions = _load_sessions()
            if not sessions["sessions"]:
                print("No sessions recorded.")
                continue
            print("Sessions:")
            for sid, meta in sessions["sessions"].items():
                label = meta.get("label", "")
                mark = "*" if sid == state.get("session_id") else " "
                if label:
                    print(f"{mark} {sid}  ({label})")
                else:
                    print(f"{mark} {sid}")
            continue
        if prompt.lower().startswith("/session use "):
            sid = prompt.split(" ", 2)[2].strip()
            if sid:
                state["session_id"] = sid
                _save_state(state)
                print(f"session set to: {sid}")
            continue
        if prompt.lower().startswith("/session name "):
            label = prompt.split(" ", 2)[2].strip()
            if not state.get("session_id"):
                print("No active session to label.")
                continue
            sessions = _load_sessions()
            sid = state["session_id"]
            sessions["sessions"][sid] = sessions["sessions"].get(sid, {})
            sessions["sessions"][sid]["label"] = label
            _save_sessions(sessions)
            print(f"session labeled: {label}")
            continue
        if prompt.lower().startswith("/model "):
            model = prompt.split(" ", 1)[1].strip()
            state["model"] = model
            _save_state(state)
            print(f"model set to: {model}")
            continue
        if prompt.lower() == "/compact":
            state["mode_compact"] = not bool(state.get("mode_compact"))
            _save_state(state)
            print(f"compact mode: {state['mode_compact']}")
            continue
        if prompt.lower() == "/plan":
            state["mode_plan"] = not bool(state.get("mode_plan"))
            _save_state(state)
            print(f"plan mode: {state['mode_plan']}")
            continue
        if prompt.lower() == "/skills":
            _run_exec_file(
                codex_cmd,
                "List available skills for this repo and how to use them.",
                repo_root,
                state,
            )
            continue
        if prompt.lower().startswith("/mcp"):
            parts = prompt.split()
            extra = parts[1:] if len(parts) > 1 else []
            subprocess.run([codex_cmd, "mcp", *extra])
            continue
        if prompt.lower() == "/reset":
            session_path = os.path.join(repo_root, ".codex", "tts", "last_session.txt")
            try:
                if os.path.exists(session_path):
                    os.remove(session_path)
                state.pop("session_id", None)
                _save_state(state)
                print("Session cleared.")
            except Exception:
                print("Could not clear session.")
            continue
        if prompt.lower() == "/new":
            session_path = os.path.join(repo_root, ".codex", "tts", "last_session.txt")
            try:
                if os.path.exists(session_path):
                    os.remove(session_path)
                state.pop("session_id", None)
                _save_state(state)
                print("Starting new session.")
            except Exception:
                print("Could not start a new session.")
            continue
        if stream:
            _run_exec_json(codex_cmd, prompt, pretty, repo_root)
        else:
            _run_exec_file(codex_cmd, prompt, repo_root, state)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
