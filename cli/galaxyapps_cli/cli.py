"""Command-line interface for Galaxy Apps Downloader."""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from galaxyapps import __version__
from galaxyapps.api import (
    AUTO_SDK_MAX,
    AUTO_SDK_MIN,
    ApiError,
    ApkInfo,
    api_settings_from_config,
    fetch_apk_info,
    scan_apk_variants,
)
from galaxyapps_cli.config import Config, config_file
from galaxyapps.download import DownloadError, DownloadResult, download_apk
from galaxyapps.presets import APP_PRESETS, AppPreset, group_by_category, search_apps
from galaxyapps_cli.ui import UI, human_size
from galaxyapps.validation import (
    ValidationError,
    validate_device_model,
    validate_package_name,
    validate_sdk_version,
)


class UserError(RuntimeError):
    """A recoverable CLI error that should be shown without a traceback."""


# ---------------------------------------------------------------------------
# argparse setup
# ---------------------------------------------------------------------------


def _add_output_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--json", action="store_true", help="machine-readable JSON output"
    )
    parser.add_argument(
        "-q", "--quiet", action="store_true", help="suppress progress and human output"
    )
    parser.add_argument(
        "--no-color", action="store_true", help="disable coloured output"
    )


def _add_profile_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "-m", "--model", help="Samsung device model, e.g. SM-G970F"
    )
    parser.add_argument(
        "-s", "--sdk", help="Android SDK level, e.g. 34"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="galaxyapps",
        description=(
            "Download APKs from Samsung Galaxy Store servers. "
            "Run without arguments for the guided wizard."
        ),
        epilog=(
            "Examples:\n"
            "  galaxyapps\n"
            "  galaxyapps download \"My Files\"\n"
            "  galaxyapps download com.sec.android.app.myfiles -m SM-G970F -s 29\n"
            "  galaxyapps download Clock -m SM-S918B --all-versions\n"
            "  galaxyapps info com.sec.android.app.sbrowser\n"
            "  galaxyapps apps notes\n"
            "  galaxyapps models add SM-G991B\n"
            "  galaxyapps config set download_dir ~/APKs\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--version", action="version", version=f"Galaxy Apps Downloader {__version__}"
    )

    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")

    wizard = subparsers.add_parser(
        "wizard", help="guided, interactive download (default)"
    )
    _add_profile_flags(wizard)
    wizard.add_argument("-o", "--output", help="folder for downloaded APKs")
    wizard.add_argument("-y", "--yes", action="store_true", help="skip confirmation")
    _add_output_flags(wizard)
    wizard.set_defaults(func=cmd_wizard)

    download = subparsers.add_parser(
        "download", help="download one or more packages"
    )
    download.add_argument(
        "packages",
        nargs="*",
        help="package name(s) or preset app name(s), e.g. 'My Files'",
    )
    _add_profile_flags(download)
    download.add_argument("-o", "--output", help="folder for downloaded APKs")
    download.add_argument("-y", "--yes", action="store_true", help="skip confirmation")
    download.add_argument(
        "--all-sdks",
        "--all-versions",
        dest="all_sdks",
        action="store_true",
        help="download every APK version Samsung serves across Android SDK levels",
    )
    mode = download.add_mutually_exclusive_group()
    mode.add_argument(
        "--overwrite", action="store_true", help="replace an existing APK"
    )
    mode.add_argument(
        "--resume", action="store_true", help="resume a partial .part download"
    )
    mode.add_argument(
        "--rename", action="store_true", help="keep both files by adding a number"
    )
    download.add_argument(
        "--timeout", type=float, default=60.0, help="network timeout in seconds"
    )
    _add_output_flags(download)
    download.set_defaults(func=cmd_download)

    info = subparsers.add_parser("info", help="look up an APK without downloading")
    info.add_argument("package", help="package name or preset app name")
    _add_profile_flags(info)
    info.add_argument(
        "--all-sdks",
        "--all-versions",
        dest="all_sdks",
        action="store_true",
        help="list every APK version available across Android SDK levels",
    )
    info.add_argument(
        "--timeout", type=float, default=20.0, help="network timeout in seconds"
    )
    _add_output_flags(info)
    info.set_defaults(func=cmd_info)

    apps = subparsers.add_parser("apps", help="list or search bundled app presets")
    apps.add_argument("query", nargs="?", help="search text (name, package, category)")
    _add_output_flags(apps)
    apps.set_defaults(func=cmd_apps)

    models = subparsers.add_parser("models", help="manage saved device models")
    models_sub = models.add_subparsers(dest="models_command", metavar="ACTION")

    models_list = models_sub.add_parser("list", help="list saved models (default)")
    _add_output_flags(models_list)
    models_list.set_defaults(func=cmd_models_list)

    models_add = models_sub.add_parser("add", help="add one or more models")
    models_add.add_argument("models", nargs="+", metavar="MODEL")
    _add_output_flags(models_add)
    models_add.set_defaults(func=cmd_models_add)

    models_remove = models_sub.add_parser("remove", help="remove one or more models")
    models_remove.add_argument("models", nargs="+", metavar="MODEL")
    _add_output_flags(models_remove)
    models_remove.set_defaults(func=cmd_models_remove)

    models_reset = models_sub.add_parser("reset", help="restore the default model list")
    models_reset.add_argument("-y", "--yes", action="store_true")
    _add_output_flags(models_reset)
    models_reset.set_defaults(func=cmd_models_reset)

    config = subparsers.add_parser("config", help="inspect or change settings")
    config_sub = config.add_subparsers(dest="config_command", metavar="ACTION")

    config_show = config_sub.add_parser("show", help="show all settings (default)")
    _add_output_flags(config_show)
    config_show.set_defaults(func=cmd_config_show)

    config_get = config_sub.add_parser("get", help="read one setting")
    config_get.add_argument("key")
    _add_output_flags(config_get)
    config_get.set_defaults(func=cmd_config_get)

    config_set = config_sub.add_parser("set", help="change one setting")
    config_set.add_argument("key")
    config_set.add_argument("value")
    _add_output_flags(config_set)
    config_set.set_defaults(func=cmd_config_set)

    config_reset = config_sub.add_parser("reset", help="restore default settings")
    config_reset.add_argument("-y", "--yes", action="store_true")
    _add_output_flags(config_reset)
    config_reset.set_defaults(func=cmd_config_reset)

    config_path = config_sub.add_parser("path", help="show where settings are stored")
    _add_output_flags(config_path)
    config_path.set_defaults(func=cmd_config_path)

    history = subparsers.add_parser("history", help="show previous downloads")
    history.add_argument(
        "-n", "--limit", type=int, default=20, help="number of entries (default 20)"
    )
    history.add_argument("--clear", action="store_true", help="delete the history file")
    history.add_argument("-y", "--yes", action="store_true")
    _add_output_flags(history)
    history.set_defaults(func=cmd_history)

    last = subparsers.add_parser("last", help="show the last used device and SDK")
    _add_output_flags(last)
    last.set_defaults(func=cmd_last)

    return parser


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _ui(args: argparse.Namespace) -> UI:
    return UI(
        no_color=getattr(args, "no_color", False),
        quiet=getattr(args, "quiet", False),
        json_mode=getattr(args, "json", False),
    )


def _interactive() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def _ask(question: str, default: Optional[str] = None) -> str:
    suffix = f" [{default}]" if default not in (None, "") else ""
    try:
        answer = input(f"{question}{suffix}: ").strip()
    except EOFError:
        raise UserError("Input ended unexpectedly. Use the non-interactive flags instead.") from None
    return answer if answer else (default or "")


def _ask_yes_no(question: str, default: bool = True) -> bool:
    hint = "Y/n" if default else "y/N"
    try:
        answer = input(f"{question} [{hint}]: ").strip().lower()
    except EOFError:
        return default
    if not answer:
        return default
    return answer in ("y", "yes")


def _write_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def _load_config() -> Config:
    try:
        return Config.load()
    except ValueError as exc:
        raise UserError(str(exc)) from exc


def _flatten_config(config: Config) -> List[Tuple[str, str]]:
    rows: List[Tuple[str, str]] = []
    for key, value in config.data.items():
        if key == "api" and isinstance(value, dict):
            for api_key in sorted(value):
                rows.append((f"api.{api_key}", str(value[api_key])))
        elif key == "saved_models":
            models = ", ".join(value) if value else "—"
            rows.append(("saved_models", models))
        else:
            rows.append((key, "—" if value in (None, "") else str(value)))
    return rows


def _print_info(info: ApkInfo, ui: UI) -> None:
    ui.detail("App", info.display_name)
    ui.detail("Package", info.package_name)
    ui.detail("Version", info.version_display)
    size = human_size(info.content_size) if info.content_size else "unknown"
    ui.detail("Size", size)


def _info_payload(info: ApkInfo) -> Dict[str, Any]:
    return {
        "package": info.package_name,
        "app": info.display_name,
        "version": info.version_name,
        "version_code": info.version_code,
        "size_bytes": info.content_size,
        "download_url": info.download_uri,
    }


def _pick_preset(query: str) -> Optional[AppPreset]:
    """Resolve a preset by exact package, exact name, or a unique fuzzy match."""
    needle = query.strip().lower()
    for preset in APP_PRESETS:
        if preset.package.lower() == needle or preset.name.lower() == needle:
            return preset
    matches = search_apps(needle)
    if len(matches) == 1:
        return matches[0]
    return None


def _resolve_package(value: str, ui: UI) -> str:
    """Accept a package name or a friendly preset name."""
    preset = _pick_preset(value)
    if preset is not None:
        ui.note(f"Using {preset.name} ({preset.package})")
        return preset.package
    if "." not in value:
        matches = search_apps(value)
        if matches:
            names = ", ".join(preset.name for preset in matches[:6])
            raise UserError(
                f"{value!r} matches several apps ({names}). "
                "Pass the package name or a longer search term."
            )
        raise UserError(
            f"Unknown app {value!r}. Run `galaxyapps apps {value}` to search, "
            "or pass a package name such as com.sec.android.app.myfiles."
        )
    return validate_package_name(value)


def _resolve_model(
    args: argparse.Namespace, cfg: Config, ui: UI, *, interactive: bool
) -> str:
    model_arg = getattr(args, "model", None)
    if model_arg:
        return validate_device_model(model_arg)
    saved = cfg.get("last_device_model")
    if saved:
        return validate_device_model(str(saved))
    if interactive and _interactive():
        return _choose_model(cfg, ui)
    raise UserError(
        "No device model configured. Pass -m SM-G970F or run interactively."
    )


def _resolve_profile(
    args: argparse.Namespace, cfg: Config, ui: UI, *, interactive: bool
) -> Tuple[str, int]:
    model = _resolve_model(args, cfg, ui, interactive=interactive)

    sdk_arg = getattr(args, "sdk", None)
    if sdk_arg is not None and str(sdk_arg).strip() != "":
        sdk = validate_sdk_version(sdk_arg)
    else:
        saved_sdk = cfg.get("last_sdk_version")
        if saved_sdk is not None:
            sdk = validate_sdk_version(saved_sdk)
        elif interactive and _interactive():
            sdk = _choose_sdk(cfg, ui)
        else:
            # The lookup path can probe other SDK levels, so 34 is a safe start
            # for scripts that only know the device model.
            sdk = 34
    return model, sdk


def _choose_model(cfg: Config, ui: UI) -> str:
    models = cfg.saved_models
    last = cfg.get("last_device_model")
    _render_models(models, last, ui)
    ui.line(f"  {ui.style('c', 'bold')}) Type a different model")
    ui.line(f"  {ui.style('a', 'bold')}) Add a model to the saved list")
    while True:
        answer = _ask("Choose a device model", str(models[0]) if models else "SM-G970F")
        lowered = answer.lower()
        if lowered in ("c", "custom"):
            return validate_device_model(_ask("Device model (e.g. SM-G970F)"))
        if lowered in ("a", "add"):
            new_model = validate_device_model(_ask("New device model (e.g. SM-G970F)"))
            if cfg.add_model(new_model):
                cfg.save()
                ui.success(f"Added {new_model}")
            return new_model
        if answer.isdigit() and 1 <= int(answer) <= len(models):
            return models[int(answer) - 1]
        try:
            return validate_device_model(answer)
        except ValidationError as exc:
            ui.error(str(exc))


def _render_models(models: Sequence[str], last: Optional[str], ui: UI) -> None:
    rows = []
    for index, model in enumerate(models, start=1):
        label = f"{model} (last used)" if model == last else model
        rows.append((index, label))
    if rows:
        ui.table(("#", "Device model"), rows)


def _choose_sdk(cfg: Config, ui: UI) -> int:
    default = cfg.get("last_sdk_version") or 34
    while True:
        answer = _ask("Android SDK level (19+), e.g. 34", str(default))
        try:
            return validate_sdk_version(answer)
        except ValidationError as exc:
            ui.error(str(exc))


def _choose_app(ui: UI) -> AppPreset:
    current: List[AppPreset] = list(APP_PRESETS)
    _render_apps(current, ui)
    ui.note(
        "Pick a number, type a name to search, or enter a package name directly."
    )
    while True:
        default = current[0].name if current else ""
        answer = _ask("App", default)
        if answer.isdigit():
            index = int(answer)
            if 1 <= index <= len(current):
                return current[index - 1]
            ui.error(f"Choose a number between 1 and {len(current)}.")
            continue
        if "." in answer:
            package = validate_package_name(answer)
            return AppPreset(package=package, name=package, category="Custom")
        if not answer:
            if current:
                return current[0]
            ui.error("Enter a package name.")
            continue
        matches = search_apps(answer)
        if not matches:
            ui.warn(f"No preset matches {answer!r}. Try a package name or another search.")
            continue
        if len(matches) == 1:
            return matches[0]
        current = matches
        ui.line()
        _render_apps(current, ui)
        ui.note("Matches above. Pick a number or refine the search.")


def _render_apps(presets: Sequence[AppPreset], ui: UI) -> None:
    rows = []
    for index, preset in enumerate(presets, start=1):
        rows.append((index, preset.name, preset.category, preset.package))
    ui.table(("#", "App", "Category", "Package"), rows)


def _choose_output_dir(cfg: Config, ui: UI, override: Optional[str]) -> Path:
    default = override or str(cfg.download_dir)
    while True:
        answer = _ask("Download folder", default)
        path = Path(answer).expanduser()
        if path.exists() and not path.is_dir():
            ui.error(f"{path} exists but is not a folder.")
            continue
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            ui.error(f"Cannot create {path}: {exc}")
            continue
        if str(path) != str(cfg.download_dir):
            cfg.set("download_dir", str(path))
            cfg.save()
        return path


def _fetch_with_sdk_fallback(
    package: str,
    model: str,
    sdk: int,
    settings: Any,
    timeout: float,
    ui: UI,
    *,
    allow: bool,
) -> Tuple[ApkInfo, int]:
    """Look up an APK, optionally trying other SDK levels.

    Samsung returns resultCode 0 when a package has no build for the requested
    device/SDK combination. A user who picked a modern default SDK for an older
    phone would otherwise hit a dead end, so the wizard and implicit-SDK paths
    walk a few likely levels and report which one worked.
    """
    candidates = [sdk]
    if allow:
        for candidate in (35, 34, 33, 32, 31, 30, 29, 28, 27, 26, 25, 24):
            if candidate != sdk:
                candidates.append(candidate)

    last_error: Optional[ApiError] = None
    for index, candidate in enumerate(candidates):
        try:
            return (
                fetch_apk_info(package, model, candidate, settings, timeout=timeout),
                candidate,
            )
        except ApiError as exc:
            last_error = exc
            if not allow or exc.result_code != "0":
                raise
            if index == 0:
                ui.warn(
                    f"No APK for SDK {candidate} on {model}; checking other SDK levels..."
                )
    assert last_error is not None
    raise last_error


def _download_one(
    info: ApkInfo,
    dest: Path,
    ui: UI,
    *,
    resume: bool,
    overwrite: bool,
    rename: bool,
    timeout: float,
    label: Optional[str] = None,
) -> Tuple[DownloadResult, float]:
    sys.stdout.flush()
    progress = ui.progress(
        info.content_size, f"Downloading {label or info.display_name}"
    )
    started = time.monotonic()
    try:
        result = download_apk(
            info,
            dest,
            resume=resume,
            overwrite=overwrite,
            rename=rename,
            timeout=timeout,
            progress=progress.update,
        )
    finally:
        progress.close()
    return result, time.monotonic() - started


def _report_result(
    info: ApkInfo, result: DownloadResult, elapsed: float, ui: UI
) -> None:
    if result.skipped:
        ui.warn(f"Already exists, skipped: {result.path}")
        return
    verb = "Resumed and saved" if result.resumed else "Saved"
    ui.success(f"{verb} {info.display_name} ({info.version_display})")
    ui.detail("File", str(result.path))
    ui.detail("Size", f"{human_size(result.bytes_written)} in {elapsed:.1f}s")


def _history_entry(
    info: ApkInfo,
    result: Optional[DownloadResult],
    status: str,
    error: str = "",
    *,
    sdk: Optional[int] = None,
) -> Dict[str, Any]:
    entry: Dict[str, Any] = {
        "package": info.package_name,
        "app": info.display_name,
        "version": info.version_name,
        "version_code": info.version_code,
        "status": status,
    }
    if sdk is not None:
        entry["sdk"] = sdk
    if result is not None:
        entry["path"] = str(result.path)
        entry["size_bytes"] = result.bytes_written
    if error:
        entry["error"] = error
    return entry


def _try_download(
    info: ApkInfo,
    dest: Path,
    ui: UI,
    args: argparse.Namespace,
    cfg: Config,
    timeout: float,
    *,
    sdk: Optional[int] = None,
) -> Tuple[Dict[str, Any], int]:
    """Download one APK, record history, and return (payload, failure count)."""
    label = f"{info.display_name} {info.version_name}" if sdk is not None else None
    try:
        result, elapsed = _download_one(
            info,
            dest,
            ui,
            resume=args.resume,
            overwrite=args.overwrite,
            rename=args.rename,
            timeout=timeout,
            label=label,
        )
    except DownloadError as exc:
        ui.error(f"{info.display_name}: {exc}")
        cfg.append_history(
            _history_entry(info, None, "failed", str(exc), sdk=sdk)
        )
        payload = _history_entry(info, None, "failed", str(exc), sdk=sdk)
        return payload, 1

    status = "exists" if result.skipped else "downloaded"
    payload = _history_entry(info, result, status, sdk=sdk)
    cfg.append_history(payload)
    ui.blank()
    _report_result(info, result, elapsed, ui)
    if not ui.json_mode:
        ui.blank()
    return payload, 0


# ---------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------


def cmd_wizard(args: argparse.Namespace) -> int:
    ui = _ui(args)
    cfg = _load_config()
    if ui.json_mode:
        raise UserError(
            "The wizard is interactive and cannot write JSON. "
            "Use `galaxyapps download <package> --json` instead."
        )
    if not _interactive():
        raise UserError(
            "The wizard needs an interactive terminal. "
            "Use `galaxyapps download <package> --model <model> --sdk <level>` instead."
        )

    ui.line()
    ui.line(ui.style("Galaxy Apps Downloader", "bold", "cyan") + ui.style(f"  v{__version__}", "dim"))
    ui.note("Downloads APKs directly from Samsung's servers.")
    ui.blank()

    model = (
        validate_device_model(args.model)
        if getattr(args, "model", None)
        else _choose_model(cfg, ui)
    )
    ui.blank()
    sdk = (
        validate_sdk_version(args.sdk)
        if getattr(args, "sdk", None)
        else _choose_sdk(cfg, ui)
    )
    ui.blank()
    app = _choose_app(ui)
    ui.blank()

    settings = api_settings_from_config(cfg.data)
    try:
        info, sdk = _fetch_with_sdk_fallback(
            app.package,
            model,
            sdk,
            settings,
            getattr(args, "timeout", 20.0),
            ui,
            allow=not getattr(args, "sdk", None),
        )
    except ApiError as exc:
        ui.error(str(exc))
        return 1

    ui.line(ui.style("Found", "bold"))
    _print_info(info, ui)
    ui.blank()

    dest = _choose_output_dir(cfg, ui, getattr(args, "output", None))
    cfg.remember(model, sdk)
    cfg.save()

    if not getattr(args, "yes", False) and not _ask_yes_no("Download now?", True):
        ui.info("Cancelled.")
        return 0

    try:
        result, elapsed = _download_one(
            info,
            dest,
            ui,
            resume=False,
            overwrite=False,
            rename=False,
            timeout=getattr(args, "timeout", 60.0),
        )
    except DownloadError as exc:
        cfg.append_history(_history_entry(info, None, "failed", str(exc)))
        ui.error(str(exc))
        return 1

    cfg.append_history(_history_entry(info, result, "exists" if result.skipped else "downloaded"))
    ui.blank()
    _report_result(info, result, elapsed, ui)
    return 0


def cmd_download(args: argparse.Namespace) -> int:
    ui = _ui(args)
    cfg = _load_config()

    packages: List[str] = list(args.packages)
    if not packages:
        if getattr(args, "all_sdks", False):
            raise UserError("--all-versions needs at least one package name.")
        return cmd_wizard(args)

    if getattr(args, "all_sdks", False) and args.sdk:
        raise UserError("Use either --all-versions or -s/--sdk, not both.")

    if getattr(args, "all_sdks", False):
        model = _resolve_model(args, cfg, ui, interactive=True)
        sdk = None
        cfg.set("last_device_model", model)
        cfg.save()
    else:
        model, sdk = _resolve_profile(args, cfg, ui, interactive=True)
        cfg.remember(model, sdk)
        cfg.save()

    dest = Path(args.output).expanduser() if args.output else cfg.download_dir
    try:
        dest.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise UserError(f"Cannot create download folder {dest}: {exc}") from exc

    settings = api_settings_from_config(cfg.data)
    timeout = args.timeout
    results: List[Dict[str, Any]] = []
    failures = 0

    if not ui.json_mode:
        ui.detail("Device", model)
        if getattr(args, "all_sdks", False):
            ui.detail("SDK", f"all ({AUTO_SDK_MIN}–{AUTO_SDK_MAX})")
        else:
            ui.detail("SDK", str(sdk))
        ui.detail("Folder", str(dest))
        ui.blank()

    for raw in packages:
        try:
            package = _resolve_package(raw, ui)
        except (ValidationError, UserError) as exc:
            failures += 1
            ui.error(str(exc))
            results.append({"package": raw, "status": "failed", "error": str(exc)})
            continue

        if getattr(args, "all_sdks", False):
            ui.info(
                f"Scanning SDK levels {AUTO_SDK_MIN}–{AUTO_SDK_MAX} for {package}..."
            )
            try:
                variants = scan_apk_variants(
                    package, model, settings, min(timeout, 30.0)
                )
            except ApiError as exc:
                failures += 1
                ui.error(f"{package}: {exc}")
                results.append(
                    {"package": package, "status": "failed", "error": str(exc)}
                )
                cfg.append_history(
                    {"package": package, "status": "failed", "error": str(exc)}
                )
                continue

            if not variants:
                failures += 1
                message = "No downloadable versions found for this device/SDK range."
                ui.error(f"{package}: {message}")
                results.append(
                    {"package": package, "status": "failed", "error": message}
                )
                cfg.append_history(
                    {"package": package, "status": "failed", "error": message}
                )
                continue

            cfg.remember(model, variants[-1][0])
            cfg.save()

            if not ui.json_mode:
                ui.blank()
                ui.line(
                    ui.style(
                        f"Found {len(variants)} version(s) for "
                        f"{variants[0][1].display_name}",
                        "bold",
                    )
                )
                rows = [
                    (
                        sdk_variant,
                        info.version_name,
                        info.version_code,
                        human_size(info.content_size) if info.content_size else "unknown",
                    )
                    for sdk_variant, info in variants
                ]
                ui.table(("SDK", "Version", "Version code", "Size"), rows)
                ui.blank()

            total_size = sum(info.content_size for _, info in variants)
            if (
                not args.yes
                and _interactive()
                and not _ask_yes_no(
                    f"Download {len(variants)} version(s) "
                    f"({human_size(total_size) if total_size else 'size unknown'})?",
                    True,
                )
            ):
                ui.warn("Skipped by user.")
                for sdk_variant, info in variants:
                    results.append(
                        {
                            "package": package,
                            "app": info.display_name,
                            "sdk": sdk_variant,
                            "status": "cancelled",
                        }
                    )
                continue

            for sdk_variant, info in variants:
                payload, failed = _try_download(
                    info, dest, ui, args, cfg, timeout, sdk=sdk_variant
                )
                results.append(payload)
                failures += failed
            continue

        try:
            info, used_sdk = _fetch_with_sdk_fallback(
                package,
                model,
                sdk,
                settings,
                min(timeout, 30.0),
                ui,
                allow=not args.sdk,
            )
        except ApiError as exc:
            failures += 1
            ui.error(f"{package}: {exc}")
            results.append(
                {"package": package, "status": "failed", "error": str(exc)}
            )
            cfg.append_history(
                {"package": package, "status": "failed", "error": str(exc)}
            )
            continue

        if used_sdk != sdk:
            sdk = used_sdk
            cfg.remember(model, sdk)
            cfg.save()
            if not ui.json_mode:
                ui.note(f"Using SDK {sdk} for subsequent packages.")

        if not ui.json_mode:
            _print_info(info, ui)
        if (
            not args.yes
            and _interactive()
            and not _ask_yes_no(f"Download {info.display_name}?", True)
        ):
            ui.warn("Skipped by user.")
            results.append(
                {
                    "package": package,
                    "app": info.display_name,
                    "status": "cancelled",
                }
            )
            continue

        payload, failed = _try_download(info, dest, ui, args, cfg, timeout)
        results.append(payload)
        failures += failed

    if ui.json_mode:
        _write_json(results)
    else:
        downloaded = sum(1 for item in results if item["status"] == "downloaded")
        existing = sum(1 for item in results if item["status"] == "exists")
        cancelled = sum(1 for item in results if item["status"] == "cancelled")
        if len(results) > 1:
            ui.success(
                f"Finished: {downloaded} downloaded, {existing} already present, "
                f"{cancelled} cancelled, {failures} failed."
            )
    return 1 if failures else 0


def cmd_info(args: argparse.Namespace) -> int:
    ui = _ui(args)
    cfg = _load_config()
    package = _resolve_package(args.package, ui)
    settings = api_settings_from_config(cfg.data)

    if getattr(args, "all_sdks", False):
        if args.sdk:
            raise UserError("Use either --all-versions or -s/--sdk, not both.")
        model = _resolve_model(args, cfg, ui, interactive=True)
        ui.info(f"Scanning SDK levels {AUTO_SDK_MIN}–{AUTO_SDK_MAX} for {package}...")
        variants = scan_apk_variants(package, model, settings, args.timeout)
        if not variants:
            raise UserError(
                "No downloadable versions found for this device/SDK range."
            )
        if ui.json_mode:
            _write_json(
                [{**_info_payload(info), "sdk": sdk} for sdk, info in variants]
            )
        else:
            ui.line(
                ui.style(
                    f"Found {len(variants)} version(s) for "
                    f"{variants[0][1].display_name}",
                    "bold",
                )
            )
            ui.table(
                ("SDK", "Version", "Version code", "Size"),
                [
                    (
                        sdk_variant,
                        info.version_name,
                        info.version_code,
                        human_size(info.content_size) if info.content_size else "unknown",
                    )
                    for sdk_variant, info in variants
                ],
            )
            ui.blank()
            ui.detail("Device", model)
        return 0

    model, sdk = _resolve_profile(args, cfg, ui, interactive=True)
    info, sdk = _fetch_with_sdk_fallback(
        package,
        model,
        sdk,
        settings,
        args.timeout,
        ui,
        allow=not args.sdk,
    )
    if ui.json_mode:
        _write_json(_info_payload(info))
    else:
        _print_info(info, ui)
        ui.detail("Device", model)
        ui.detail("SDK", str(sdk))
    return 0


def cmd_apps(args: argparse.Namespace) -> int:
    ui = _ui(args)
    presets = search_apps(args.query or "")
    if ui.json_mode:
        _write_json(
            [
                {"package": p.package, "name": p.name, "category": p.category}
                for p in presets
            ]
        )
        return 0
    if not presets:
        ui.warn(f"No bundled apps match {args.query!r}.")
        return 1
    for category, grouped in group_by_category(presets):
        ui.line(ui.style(category, "bold"))
        rows = [(p.name, p.package) for p in grouped]
        ui.table(("App", "Package"), rows)
        ui.blank()
    return 0


def _resolve_models_arg(values: Sequence[str]) -> List[str]:
    models = []
    for value in values:
        models.append(validate_device_model(value))
    return models


def cmd_models_list(args: argparse.Namespace) -> int:
    ui = _ui(args)
    cfg = _load_config()
    models = cfg.saved_models
    if ui.json_mode:
        _write_json(models)
        return 0
    if not models:
        ui.warn("No saved models. Add one with `galaxyapps models add SM-G970F`.")
        return 0
    last = cfg.get("last_device_model")
    _render_models(models, last, ui)
    return 0


def cmd_models_add(args: argparse.Namespace) -> int:
    ui = _ui(args)
    cfg = _load_config()
    models = _resolve_models_arg(args.models)
    added = []
    for model in models:
        if cfg.add_model(model):
            added.append(model)
        else:
            ui.warn(f"{model} is already saved.")
    cfg.save()
    if ui.json_mode:
        _write_json({"added": added, "models": cfg.saved_models})
    else:
        for model in added:
            ui.success(f"Added {model}")
    return 0


def cmd_models_remove(args: argparse.Namespace) -> int:
    ui = _ui(args)
    cfg = _load_config()
    models = _resolve_models_arg(args.models)
    removed = []
    for model in models:
        if cfg.remove_model(model):
            removed.append(model)
        else:
            ui.warn(f"{model} was not in the saved list.")
    cfg.save()
    if ui.json_mode:
        _write_json({"removed": removed, "models": cfg.saved_models})
    else:
        for model in removed:
            ui.success(f"Removed {model}")
    return 0


def cmd_models_reset(args: argparse.Namespace) -> int:
    ui = _ui(args)
    cfg = _load_config()
    if (
        not args.yes
        and _interactive()
        and not _ask_yes_no("Restore the default device model list?", False)
    ):
        ui.info("Cancelled.")
        return 0
    cfg.reset_models()
    cfg.save()
    if ui.json_mode:
        _write_json(cfg.saved_models)
    else:
        ui.success("Device models reset to defaults.")
    return 0


def cmd_config_show(args: argparse.Namespace) -> int:
    ui = _ui(args)
    cfg = _load_config()
    if ui.json_mode:
        _write_json(cfg.as_dict())
        return 0
    ui.table(("Setting", "Value"), _flatten_config(cfg))
    ui.blank()
    ui.note(f"Config file: {cfg.path}")
    return 0


def cmd_config_get(args: argparse.Namespace) -> int:
    ui = _ui(args)
    cfg = _load_config()
    value = cfg.get(args.key)
    if value is None and args.key not in cfg.data:
        raise UserError(f"Unknown setting {args.key!r}. Try `galaxyapps config show`.")
    if ui.json_mode:
        _write_json(value)
    else:
        print(value if value is not None else "—")
    return 0


def cmd_config_set(args: argparse.Namespace) -> int:
    ui = _ui(args)
    cfg = _load_config()
    key = args.key
    if key.startswith("api.") and not args.value.strip():
        raise UserError(f"{key} cannot be empty. Use `galaxyapps config reset` to restore defaults.")
    if key == "last_sdk_version":
        cfg.set(key, validate_sdk_version(args.value))
    elif key == "last_device_model":
        cfg.set(key, validate_device_model(args.value))
    elif key == "download_dir":
        path = Path(args.value).expanduser()
        cfg.set(key, str(path))
    else:
        try:
            cfg.set(key, args.value)
        except ValueError as exc:
            raise UserError(str(exc)) from exc
    cfg.save()
    if ui.json_mode:
        _write_json({"key": key, "value": cfg.get(key)})
    else:
        ui.success(f"Set {key} = {cfg.get(key)}")
    return 0


def cmd_config_reset(args: argparse.Namespace) -> int:
    ui = _ui(args)
    if (
        not args.yes
        and _interactive()
        and not _ask_yes_no("Reset all settings to defaults?", False)
    ):
        ui.info("Cancelled.")
        return 0
    cfg = Config(path=config_file(), data={})
    cfg.save()
    if ui.json_mode:
        _write_json(cfg.as_dict())
    else:
        ui.success("Settings reset to defaults.")
    return 0


def cmd_config_path(args: argparse.Namespace) -> int:
    ui = _ui(args)
    path = config_file()
    history = path.parent / "history.json"
    if ui.json_mode:
        _write_json({"config": str(path), "history": str(history)})
    else:
        ui.detail("Config", str(path))
        ui.detail("History", str(history))
    return 0


def cmd_history(args: argparse.Namespace) -> int:
    ui = _ui(args)
    cfg = _load_config()
    if args.clear:
        if (
            not args.yes
            and _interactive()
            and not _ask_yes_no("Delete all download history?", False)
        ):
            ui.info("Cancelled.")
            return 0
        cfg.clear_history()
        if ui.json_mode:
            _write_json({"cleared": True})
        else:
            ui.success("History cleared.")
        return 0

    entries = cfg.load_history()
    if args.limit > 0:
        entries = entries[-args.limit :]
    if ui.json_mode:
        _write_json(entries)
        return 0
    if not entries:
        ui.note("No downloads recorded yet.")
        return 0
    rows = []
    for entry in reversed(entries):
        timestamp = entry.get("timestamp", "")
        try:
            when = datetime.fromisoformat(timestamp).astimezone().strftime("%Y-%m-%d %H:%M")
        except (TypeError, ValueError):
            when = timestamp or "—"
        size = entry.get("size_bytes")
        rows.append(
            (
                when,
                entry.get("app") or entry.get("package") or "—",
                entry.get("version") or "—",
                human_size(size) if size else "—",
                entry.get("status") or "—",
                entry.get("error") or entry.get("path") or "—",
            )
        )
    ui.table(("When", "App", "Version", "Size", "Status", "Location / error"), rows)
    return 0


def cmd_last(args: argparse.Namespace) -> int:
    ui = _ui(args)
    cfg = _load_config()
    model = cfg.get("last_device_model")
    sdk = cfg.get("last_sdk_version")
    if ui.json_mode:
        _write_json({"device_model": model, "sdk_version": sdk})
        return 0
    ui.detail("Device", model or "—")
    ui.detail("SDK", str(sdk) if sdk is not None else "—")
    return 0


# ---------------------------------------------------------------------------
# entry point
# ---------------------------------------------------------------------------


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    ui = _ui(args)
    try:
        if not getattr(args, "command", None):
            args = parser.parse_args(["wizard"] + list(argv or []))
            return cmd_wizard(args)
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        print()
        ui.warn("Cancelled. Partial downloads are kept; re-run with --resume.")
        return 130
    except (UserError, ValidationError, ApiError, DownloadError) as exc:
        ui.error(str(exc))
        return 1
    except OSError as exc:
        ui.error(str(exc))
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
