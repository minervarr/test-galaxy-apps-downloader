"""Persistent configuration and download history."""

from __future__ import annotations

import contextlib
import copy
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

APP_DIR_NAME = "galaxyapps"

DEFAULT_MODELS: List[str] = [
    "SM-A515F",
    "SM-A525F",
    "SM-A536B",
    "SM-F926B",
    "SM-G950F",
    "SM-G955F",
    "SM-G970F",
    "SM-G973F",
    "SM-G975F",
    "SM-G991B",
    "SM-G996B",
    "SM-G998B",
    "SM-N950F",
    "SM-N970F",
    "SM-S918B",
    "SM-S928B",
    "SM-T860",
    "SM-T970",
    "SM-X700",
]

DEFAULT_API: Dict[str, str] = {
    "mcc": "425",
    "mnc": "01",
    "csc": "ILO",
    "system_id": "1608665720954",
    "caller_id": "com.sec.android.app.samsungapps",
    "abi_type": "64",
    "extuk": "0191d6627f38685f",
}

_API_KEYS = frozenset(DEFAULT_API)

_MAX_HISTORY = 500


def _platform_config_home() -> Path:
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata)
    elif sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg)
    return Path.home() / ".config"


def config_dir() -> Path:
    """Return the app config directory, honouring env overrides."""
    override = os.environ.get("GALAXYAPPS_CONFIG_DIR") or os.environ.get("GAD_CONFIG_DIR")
    if override:
        return Path(override).expanduser()
    return _platform_config_home() / APP_DIR_NAME


def config_file() -> Path:
    return config_dir() / "config.json"


def history_file() -> Path:
    return config_dir() / "history.json"


def default_download_dir() -> Path:
    # Create it on first use if it does not exist; APKs should not land in $HOME.
    return Path.home() / "Downloads"


def default_config() -> Dict[str, Any]:
    return {
        "download_dir": str(default_download_dir()),
        "last_device_model": None,
        "last_sdk_version": None,
        "saved_models": list(DEFAULT_MODELS),
        "api": dict(DEFAULT_API),
    }


def _deep_merge(base: Dict[str, Any], override: Mapping[str, Any]) -> Dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, Mapping) and isinstance(result.get(key), Mapping):
            result[key] = _deep_merge(dict(result[key]), value)
        else:
            result[key] = value
    return result


class Config:
    """A JSON-backed configuration file."""

    def __init__(self, path: Optional[Path] = None, data: Optional[Mapping[str, Any]] = None) -> None:
        self.path = Path(path) if path is not None else config_file()
        self.data: Dict[str, Any] = _deep_merge(
            default_config(), data if data is not None else self._read()
        )
        self._normalise()

    # -- loading / saving -------------------------------------------------
    def _read(self) -> Dict[str, Any]:
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                loaded = json.load(handle)
        except FileNotFoundError:
            return {}
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(
                f"Could not read config file {self.path}: {exc}. "
                f"Fix it or delete it to start over."
            ) from exc
        if not isinstance(loaded, dict):
            raise ValueError(f"Config file {self.path} must contain a JSON object.")
        return loaded

    @classmethod
    def load(cls, path: Optional[Path] = None) -> Config:
        return cls(path=path)

    def _normalise(self) -> None:
        if not self.data.get("download_dir"):
            self.data["download_dir"] = str(default_download_dir())
        self.data["download_dir"] = str(Path(str(self.data["download_dir"])).expanduser())

        models = self.data.get("saved_models")
        if not isinstance(models, list):
            models = list(DEFAULT_MODELS)
        cleaned: List[str] = []
        seen = set()
        for model in models:
            if not isinstance(model, str):
                continue
            value = model.strip().upper()
            if value and value not in seen:
                seen.add(value)
                cleaned.append(value)
        self.data["saved_models"] = sorted(cleaned)

        api = self.data.get("api")
        if not isinstance(api, dict):
            api = {}
        self.data["api"] = _deep_merge(DEFAULT_API, api)

        sdk = self.data.get("last_sdk_version")
        if sdk in (None, ""):
            self.data["last_sdk_version"] = None
        else:
            try:
                self.data["last_sdk_version"] = int(sdk)
            except (TypeError, ValueError):
                self.data["last_sdk_version"] = None

        model = self.data.get("last_device_model")
        self.data["last_device_model"] = (
            model.strip().upper() if isinstance(model, str) and model.strip() else None
        )

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            prefix=".config-", suffix=".json", dir=str(self.path.parent)
        )
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(self.data, handle, indent=2, ensure_ascii=False)
                handle.write("\n")
            with contextlib.suppress(OSError):
                os.chmod(tmp_path, 0o600)
            os.replace(tmp_path, self.path)
        finally:
            if tmp_path.exists():
                with contextlib.suppress(OSError):
                    tmp_path.unlink()

    # -- values -----------------------------------------------------------
    @property
    def download_dir(self) -> Path:
        return Path(str(self.data["download_dir"])).expanduser()

    def ensure_download_dir(self) -> Path:
        path = self.download_dir
        path.mkdir(parents=True, exist_ok=True)
        return path

    def get(self, key: str, default: Any = None) -> Any:
        current: Any = self.data
        for part in key.split("."):
            if not isinstance(current, Mapping) or part not in current:
                return default
            current = current[part]
        return current

    def set(self, key: str, value: Any) -> None:
        parts = key.split(".")
        if parts[0] == "saved_models":
            raise ValueError("Manage saved models with `gad models add/remove`, not `config set`.")
        if parts[0] == "api":
            if len(parts) != 2 or parts[1] not in _API_KEYS:
                raise ValueError(
                    f"Unknown API setting {key!r}. Choose one of: "
                    + ", ".join(sorted(f"api.{name}" for name in _API_KEYS))
                )
            coerced: Any = str(value)
        elif key == "download_dir":
            coerced = str(Path(str(value)).expanduser())
        elif key == "last_sdk_version":
            coerced = int(value) if str(value).strip() else None
        elif key == "last_device_model":
            coerced = str(value).strip().upper() or None
        else:
            raise ValueError(
                f"Unknown setting {key!r}. Valid keys: download_dir, last_device_model, "
                "last_sdk_version, " + ", ".join(f"api.{name}" for name in sorted(_API_KEYS))
            )

        if len(parts) == 1:
            self.data[parts[0]] = coerced
        else:
            section = self.data.setdefault(parts[0], {})
            section[parts[1]] = coerced

    def as_dict(self) -> Dict[str, Any]:
        return copy.deepcopy(self.data)

    # -- models -----------------------------------------------------------
    @property
    def saved_models(self) -> List[str]:
        return list(self.data.get("saved_models") or [])

    def add_model(self, model: str) -> bool:
        value = model.strip().upper()
        if not value:
            return False
        models = set(self.saved_models)
        if value in models:
            return False
        models.add(value)
        self.data["saved_models"] = sorted(models)
        return True

    def remove_model(self, model: str) -> bool:
        value = model.strip().upper()
        models = set(self.saved_models)
        if value not in models:
            return False
        models.remove(value)
        self.data["saved_models"] = sorted(models)
        return True

    def reset_models(self) -> None:
        self.data["saved_models"] = list(DEFAULT_MODELS)

    def remember(self, model: str, sdk: int) -> None:
        self.data["last_device_model"] = model.strip().upper()
        self.data["last_sdk_version"] = int(sdk)

    # -- history ----------------------------------------------------------
    @property
    def history_path(self) -> Path:
        return self.path.parent / "history.json"

    def load_history(self) -> List[Dict[str, Any]]:
        try:
            with self.history_path.open("r", encoding="utf-8") as handle:
                loaded = json.load(handle)
        except FileNotFoundError:
            return []
        except (OSError, json.JSONDecodeError):
            return []
        return loaded if isinstance(loaded, list) else []

    def append_history(self, entry: Mapping[str, Any]) -> None:
        record = dict(entry)
        record.setdefault("timestamp", datetime.now(timezone.utc).isoformat(timespec="seconds"))
        history = self.load_history()
        history.append(record)
        history = history[-_MAX_HISTORY:]
        self.history_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.history_path.with_suffix(".json.tmp")
        with tmp.open("w", encoding="utf-8") as handle:
            json.dump(history, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        os.replace(tmp, self.history_path)

    def clear_history(self) -> None:
        with contextlib.suppress(FileNotFoundError):
            self.history_path.unlink()
