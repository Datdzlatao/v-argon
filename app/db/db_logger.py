import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
DB_LOG_DIR = _PROJECT_ROOT / "logs" / "db"

_CATEGORY_LOGGERS: dict[str, logging.Logger] = {}


def _sanitize_category(category: str) -> str:
    clean = "".join(ch if (ch.isalnum() or ch in ("_", "-")) else "_" for ch in category.strip().lower())
    return clean or "general"


def _get_category_logger(category: str) -> logging.Logger:
    safe_cat = _sanitize_category(category)
    if safe_cat in _CATEGORY_LOGGERS:
        return _CATEGORY_LOGGERS[safe_cat]

    DB_LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = DB_LOG_DIR / f"{safe_cat}.log"
    logger = logging.getLogger(f"smart_manager.db.{safe_cat}")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    if not logger.handlers:
        handler = RotatingFileHandler(
            log_path,
            maxBytes=5 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        logger.addHandler(handler)

    _CATEGORY_LOGGERS[safe_cat] = logger
    return logger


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


def log_db_operation(
    category: str,
    action: str,
    level: str = "INFO",
    **fields: Any,
) -> None:
    """
    Write a separate operation log entry for a specific database category
    into `logs/db/<category>.log` (e.g., `inventory_export.log`, `inventory_import.log`, `animals.log`, ...).
    """
    logger = _get_category_logger(category)
    parts = [f"[{action.upper()}]"]
    for key, val in fields.items():
        if val is None and key not in ("user_id", "pen_id"):
            continue
        parts.append(f"{key}={_format_value(val)}")
    lvl = getattr(logging, level.upper(), logging.INFO)
    logger.log(lvl, " | ".join(parts))


def list_db_log_categories() -> list[str]:
    """List available per-category DB log files (without `.log` extension)."""
    if not DB_LOG_DIR.exists():
        return []
    return sorted(p.stem for p in DB_LOG_DIR.glob("*.log"))


def read_db_logs(category: str, lines: int = 100) -> list[str]:
    """Read the last `lines` entries from `logs/db/<category>.log`."""
    safe_cat = _sanitize_category(category)
    log_path = DB_LOG_DIR / f"{safe_cat}.log"
    if not log_path.exists():
        return []
    safe_lines = max(1, min(lines, 1000))
    with log_path.open("r", encoding="utf-8", errors="replace") as fh:
        all_lines = fh.read().splitlines()
    return all_lines[-safe_lines:]
