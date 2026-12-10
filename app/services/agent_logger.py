import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_LOG_DIR = _PROJECT_ROOT / "logs"
AGENT_LOG_FILE = _LOG_DIR / "agent.log"

_agent_file_logger = logging.getLogger("smart_manager.agent_file")
_agent_file_logger.setLevel(logging.INFO)
_agent_file_logger.propagate = False

_backend_agent_logger = logging.getLogger("smart_manager.agent")


def _ensure_file_handler() -> None:
    if _agent_file_logger.handlers:
        return
    _LOG_DIR.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        AGENT_LOG_FILE,
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    )
    _agent_file_logger.addHandler(handler)


def _format_value(value: Any, max_len: int = 300) -> str:
    if value is None:
        return "null"
    if isinstance(value, (dict, list, tuple)):
        try:
            raw = json.dumps(value, ensure_ascii=False, default=str)
        except Exception:
            raw = str(value)
    else:
        raw = str(value)

    single_line = raw.replace("\r", "\\r").replace("\n", "\\n")
    if len(single_line) > max_len:
        return single_line[:max_len] + "...(truncated)"
    return single_line


def log_agent_event(
    event_type: str,
    level: str = "INFO",
    **fields: Any,
) -> None:
    """
    Write a structured single-line activity record to `logs/agent.log`
    and forward it to `smart_manager.agent` so `logs/backend.log` captures it too.
    """
    _ensure_file_handler()
    parts = [f"[{event_type}]"]
    for key, val in fields.items():
        if val is None and key not in ("user_id", "pen_id"):
            continue
        parts.append(f"{key}={_format_value(val)}")
    message = " | ".join(parts)

    lvl = getattr(logging, level.upper(), logging.INFO)
    _agent_file_logger.log(lvl, message)
    _backend_agent_logger.log(lvl, message)


def read_recent_agent_logs(lines: int = 100) -> list[str]:
    """Return the last `lines` entries from `logs/agent.log`."""
    if not AGENT_LOG_FILE.exists():
        return []
    safe_lines = max(1, min(lines, 1000))
    with AGENT_LOG_FILE.open("r", encoding="utf-8", errors="replace") as fh:
        all_lines = fh.read().splitlines()
    return all_lines[-safe_lines:]
