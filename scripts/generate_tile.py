#!/usr/bin/env python3
"""Lean CLI for submitting QianFlow image jobs for a self-media WeChat tile project.

This is the fast path around the bundled ``qianflow_image.py`` engine: read a
project's ``_work/image-assets.json`` manifest and submit one asset's job, or
skip the project scaffold entirely and submit a one-off prompt file. It keeps
the engine's real safety rules (no network spend without ``--confirm-spend``,
SSRF-safe downloads, textless-generation checks) and drops the old
cryptographic approval-snapshot ledger in favor of a plain append-only spend
log for the user's own transparency.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

import qianflow_image as engine


SKILL_ROOT = Path(__file__).resolve().parents[1]
ENGINE = SKILL_ROOT / "scripts/qianflow_image.py"
ASSET_RE = re.compile(r"^A\d{2,}$")

# Tracks real (non-dry-run, non-fixture) submissions made by this Python process,
# so --max-per-run can catch a runaway batch/loop that calls submit() repeatedly
# without spawning a fresh process each time.
_REAL_SUBMIT_COUNT = 0


class CliError(Exception):
    def __init__(self, kind: str, message: str, *, exit_code: int = 2, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.exit_code = exit_code
        self.details = details or {}


class JsonArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise CliError("input", message)


def emit(value: dict[str, Any], *, pretty: bool = False) -> None:
    json.dump(value, sys.stdout, ensure_ascii=False, indent=2 if pretty else None, sort_keys=pretty)
    sys.stdout.write("\n")


def error_envelope(operation: str, exc: CliError) -> dict[str, Any]:
    error: dict[str, Any] = {"kind": exc.kind, "message": exc.message, "retryable": False}
    if exc.details:
        error["details"] = exc.details
    return {"schema_version": 1, "ok": False, "operation": operation, "error": error}


def add_runtime_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--allow-asset-host", action="append", default=[])
    parser.add_argument("--request-timeout", type=float, default=30.0)
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--poll-interval", type=float, default=2.0)
    parser.add_argument("--max-download-mib", type=int, default=25)
    parser.add_argument("--max-pixels", type=int, default=40_000_000)
    parser.add_argument("--pretty", action="store_true")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = JsonArgumentParser(
        description="Submit or poll one QianFlow image job for a WeChat tile project, or a standalone one-off image."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    models = subparsers.add_parser("models", help="List exact model IDs routed for the current API key.")
    models.add_argument("--fixture")
    models.add_argument("--request-timeout", type=float, default=30.0)
    models.add_argument("--pretty", action="store_true")

    submit = subparsers.add_parser(
        "submit",
        help="Submit one image job, either from a project manifest asset or a standalone prompt file.",
    )
    submit.add_argument("--project", help="Project directory scaffolded by scaffold_project.py.")
    submit.add_argument("--asset-id", help="Asset ID from _work/image-assets.json (project mode).")
    submit.add_argument("--prompt-file", help="UTF-8 prompt file for a standalone one-off job.")
    submit.add_argument("--model", help="Exact model ID (standalone mode; defaults to QIANFLOW_IMAGE_MODEL).")
    submit.add_argument("--size", choices=sorted(engine.ALLOWED_SIZES), help="Documented output size (standalone mode).")
    submit.add_argument("--quality", choices=["standard", "high"], default="standard")
    submit.add_argument("--n", type=int, default=1)
    submit.add_argument("--operation", choices=["generate", "edit"], default="generate")
    submit.add_argument("--image", action="append", default=[], help="Reference image URL for --operation edit; repeatable.")
    submit.add_argument("--output-dir", help="Standalone mode output directory (default: ./qianflow-output/<name>).")
    submit.add_argument("--name", default="image", help="Safe ASCII output basename (default: image).")
    mode = submit.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--fixture")
    submit.add_argument("--confirm-spend", action="store_true")
    submit.add_argument("--max-per-run", type=int, default=10, help="Refuse more than N real submissions in one process (default: 10).")
    add_runtime_args(submit)

    poll = subparsers.add_parser("poll", help="Resume polling an existing task state without resubmitting.")
    poll.add_argument("--state-file", required=True)
    poll.add_argument("--fixture")
    add_runtime_args(poll)
    return parser.parse_args(argv)


def run_engine(command: list[str]) -> tuple[int, dict[str, Any]]:
    completed = subprocess.run(command, text=True, capture_output=True, encoding="utf-8", errors="replace")
    try:
        result = json.loads(completed.stdout)
    except json.JSONDecodeError:
        result = {
            "schema_version": 1,
            "ok": False,
            "operation": "engine",
            "error": {
                "kind": "shape",
                "message": "Bundled engine did not return its JSON contract.",
                "retryable": False,
            },
        }
    if completed.stderr.strip():
        result.setdefault("warnings", []).append("Bundled engine wrote unexpected stderr; content was suppressed.")
    return completed.returncode, result


def load_manifest(project: Path) -> dict[str, Any]:
    manifest_path = project / "_work/image-assets.json"
    if not manifest_path.is_file() or engine.is_reparse_point(manifest_path):
        raise CliError("manifest", "Missing or unsafe _work/image-assets.json.", exit_code=5)
    try:
        manifest = engine.read_json_file(manifest_path)
    except engine.SkillError as exc:
        raise CliError("manifest", exc.message, exit_code=5) from exc
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        raise CliError("manifest", "image-assets.json must be a schema-version 1 object.", exit_code=5)
    return manifest


def find_asset(manifest: dict[str, Any], asset_id: str) -> dict[str, Any]:
    if not ASSET_RE.fullmatch(asset_id):
        raise CliError("input", "--asset-id must look like A01.")
    assets = manifest.get("assets")
    if not isinstance(assets, list):
        raise CliError("manifest", "image-assets assets must be a list.", exit_code=5)
    matches = [item for item in assets if isinstance(item, dict) and item.get("id") == asset_id]
    if len(matches) != 1:
        raise CliError("manifest", f"Expected exactly one manifest entry for {asset_id}.", exit_code=5)
    return matches[0]


def safe_project_path(project: Path, raw: Any, allowed_root: Path, label: str, *, require_file: bool = False) -> Path:
    value = str(raw or "")
    relative = Path(value)
    if not value or relative.is_absolute():
        raise CliError("manifest", f"{label} must be a non-empty project-relative path.", exit_code=5)
    absolute = (project / relative).absolute()
    resolved = absolute.resolve(strict=False)
    root = allowed_root.resolve(strict=False)
    try:
        contained = resolved.is_relative_to(root)
    except AttributeError:  # pragma: no cover - Python < 3.9
        import os
        contained = os.path.commonpath([str(resolved), str(root)]) == str(root)
    if not contained:
        raise CliError("manifest", f"{label} must stay under {root}.", exit_code=5)
    try:
        engine.assert_no_reparse_ancestors(absolute.parent if require_file else absolute)
    except engine.SkillError as exc:
        raise CliError("filesystem", exc.message, exit_code=5) from exc
    if require_file and not resolved.is_file():
        raise CliError("manifest", f"{label} is missing: {value}", exit_code=5)
    return resolved


def resolve_project_config(project: Path, asset_id: str) -> dict[str, Any]:
    manifest = load_manifest(project)
    asset = find_asset(manifest, asset_id)

    spec_path = project / "_work/content-spec.json"
    if spec_path.is_file():
        try:
            spec = engine.read_json_file(spec_path)
        except engine.SkillError as exc:
            raise CliError("manifest", exc.message, exit_code=5) from exc
        if isinstance(spec, dict):
            referenced: set[str] = set()
            owners = [spec.get("cover"), *(spec.get("pages") if isinstance(spec.get("pages"), list) else [])]
            for owner in owners:
                if isinstance(owner, dict) and isinstance(owner.get("asset_ids"), list):
                    referenced.update(str(value) for value in owner["asset_ids"])
            if referenced and asset_id not in referenced:
                raise CliError(
                    "manifest",
                    f"Asset {asset_id} is not referenced by any page in content-spec.json.",
                    exit_code=5,
                )

    operation = str(asset.get("operation", "generate")).lower()
    if operation not in {"generate", "edit"}:
        raise CliError("manifest", "Asset operation must be generate or edit.", exit_code=5)
    evidence_class = str(asset.get("evidence_class", "")).lower()
    if evidence_class == "proof":
        raise CliError(
            "manifest",
            "Proof assets cannot be generated or edited through QianFlow; use verified real evidence.",
            exit_code=5,
        )
    model = str(asset.get("model", "")).strip()
    n = asset.get("n", 1)
    if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= 4:
        raise CliError("manifest", "Asset n must be an integer from 1 to 4.", exit_code=5)
    size = str(asset.get("size", ""))
    if size not in engine.ALLOWED_SIZES:
        raise CliError("manifest", f"Unsupported documented asset size: {size}", exit_code=5)
    quality = str(asset.get("quality", "standard"))
    if quality not in {"standard", "high"}:
        raise CliError("manifest", "Asset quality must be standard or high.", exit_code=5)
    prompt_path = safe_project_path(
        project, asset.get("prompt_file"), project / "_work/generated-assets/prompts", "prompt_file", require_file=True,
    )
    run_directory = safe_project_path(
        project, asset.get("run_directory"), project / "_work/generated-assets/runs", "run_directory",
    )
    references = asset.get("reference_images", [])
    if operation == "edit":
        if not isinstance(references, list) or not 1 <= len(references) <= 8 or not all(isinstance(v, str) for v in references):
            raise CliError("manifest", "Edit assets require 1-8 reference_images URLs.", exit_code=5)
    elif references not in (None, []):
        raise CliError("manifest", "Generate assets must not declare reference_images.", exit_code=5)

    return {
        "label": asset_id,
        "operation": operation,
        "model": model,
        "n": n,
        "size": size,
        "quality": quality,
        "prompt": prompt_path,
        "output_dir": run_directory,
        "name": "candidate",
        "reference_images": list(references or []),
        "spend_log": project / "_work/spend-log.json",
    }


def require_sane_for_real(config: dict[str, Any]) -> None:
    """A light sanity gate before a real (non-dry-run, non-fixture) network call.

    Not a security boundary -- just a guard against submitting an obviously
    unfilled manifest asset or standalone job (blank model, empty prompt file).
    """
    if not config["model"]:
        raise CliError(
            "manifest",
            "Refusing a real submission with no model set; fill in an exact model ID first (see the models command).",
            exit_code=5,
        )
    try:
        prompt_text = config["prompt"].read_text(encoding="utf-8-sig").strip()
    except OSError as exc:
        raise CliError("manifest", f"Cannot read prompt file: {config['prompt']}", exit_code=5) from exc
    if not prompt_text:
        raise CliError("manifest", "Refusing a real submission with an empty prompt file.", exit_code=5)


def resolve_standalone_config(args: argparse.Namespace) -> dict[str, Any]:
    if not args.prompt_file:
        raise CliError("input", "Standalone mode requires --prompt-file.")
    prompt_path = Path(args.prompt_file).expanduser().absolute()
    if engine.is_reparse_point(prompt_path):
        raise CliError("filesystem", "Refusing a symlink or reparse-point prompt file.", exit_code=5)
    if not prompt_path.is_file():
        raise CliError("input", f"--prompt-file is missing: {prompt_path}")
    model = engine.validate_model(args.model)
    size = args.size or "1024x1024"
    if size not in engine.ALLOWED_SIZES:
        raise CliError("input", f"Unsupported --size: {size}")
    if not 1 <= args.n <= 4:
        raise CliError("input", "--n must be between 1 and 4.")
    if args.operation == "edit":
        if not 1 <= len(args.image) <= 8:
            raise CliError("input", "--operation edit requires 1-8 --image URLs.")
    elif args.image:
        raise CliError("input", "--operation generate must not pass --image.")
    name = args.name or "image"
    if args.output_dir:
        output_dir = Path(args.output_dir).expanduser().absolute()
    else:
        output_dir = Path.cwd() / "qianflow-output" / name
    return {
        "label": name,
        "operation": args.operation,
        "model": model,
        "n": args.n,
        "size": size,
        "quality": args.quality,
        "prompt": prompt_path,
        "output_dir": output_dir,
        "name": name,
        "reference_images": list(args.image),
        "spend_log": output_dir / ".qianflow-private/spend-log.json",
    }


def engine_creation_command(config: dict[str, Any], args: argparse.Namespace, *, dry_run: bool) -> list[str]:
    command = [
        sys.executable, "-B", str(ENGINE), config["operation"],
        "--model", config["model"],
        "--prompt-file", str(config["prompt"]),
        "--n", str(config["n"]),
        "--size", config["size"],
        "--quality", config["quality"],
        "--output-dir", str(config["output_dir"]),
        "--name", config["name"],
        "--request-timeout", str(args.request_timeout),
        "--timeout", str(args.timeout),
        "--poll-interval", str(args.poll_interval),
        "--max-download-mib", str(args.max_download_mib),
        "--max-pixels", str(args.max_pixels),
    ]
    for reference in config["reference_images"]:
        command.extend(["--image", reference])
    for host in args.allow_asset_host:
        command.extend(["--allow-asset-host", host])
    if dry_run:
        command.append("--dry-run")
    elif args.fixture:
        command.extend(["--fixture", args.fixture])
    else:
        command.append("--confirm-spend")
    return command


def append_spend_log(path: Path, entry: dict[str, Any]) -> None:
    try:
        engine.assert_no_reparse_ancestors(path.parent)
        path.parent.mkdir(parents=True, exist_ok=True)
        existing: list[Any] = []
        if path.is_file():
            try:
                loaded = engine.read_json_file(path)
                if isinstance(loaded, list):
                    existing = loaded
            except engine.SkillError:
                existing = []
        existing.append(entry)
        engine.atomic_write_json(path, existing)
    except OSError:
        # The spend log is a transparency convenience, not a security gate;
        # never fail a completed submission just because the log write failed.
        pass


def command_submit(args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    global _REAL_SUBMIT_COUNT
    if (args.dry_run or args.fixture) and args.confirm_spend:
        raise CliError("input", "--confirm-spend cannot be combined with --dry-run or --fixture.")
    if not args.dry_run and not args.fixture and not args.confirm_spend:
        raise CliError("authorization", "A real submission requires --confirm-spend after user authorization.", exit_code=3)
    if args.max_per_run < 1:
        raise CliError("input", "--max-per-run must be at least 1.")

    project_mode = bool(args.project)
    standalone_mode = bool(args.prompt_file)
    if project_mode == standalone_mode:
        raise CliError("input", "Pass either --project with --asset-id, or --prompt-file for a standalone job (not both).")

    if project_mode:
        if not args.asset_id:
            raise CliError("input", "--project requires --asset-id.")
        project = Path(args.project).expanduser().absolute().resolve()
        config = resolve_project_config(project, args.asset_id)
    else:
        config = resolve_standalone_config(args)

    is_real = not args.dry_run and not args.fixture
    if is_real:
        require_sane_for_real(config)
        _REAL_SUBMIT_COUNT += 1
        if _REAL_SUBMIT_COUNT > args.max_per_run:
            raise CliError(
                "limit",
                f"Refusing to submit more than --max-per-run={args.max_per_run} real task(s) in this process.",
                exit_code=3,
                details={"max_per_run": args.max_per_run},
            )

    command = engine_creation_command(config, args, dry_run=args.dry_run)
    code, result = run_engine(command)
    mode = "dry-run" if args.dry_run else ("fixture" if args.fixture else "live")
    response = {
        "schema_version": 1,
        "ok": code == 0,
        "operation": "submit",
        "mode": mode,
        "label": config["label"],
        "engine": result,
    }

    if mode != "dry-run" and code == 0:
        entry = {
            "timestamp": engine.utc_now(),
            "asset_id_or_name": config["label"],
            "operation": config["operation"],
            "model": config["model"],
            "size": config["size"],
            "quality": config["quality"],
            "n": config["n"],
            "task_id": str(result.get("task_id", "")) if isinstance(result, dict) else "",
        }
        append_spend_log(config["spend_log"], entry)
        response["spend_log"] = str(config["spend_log"])

    return code, response


def command_poll(args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    command = [
        sys.executable, "-B", str(ENGINE), "poll", "--state-file", str(args.state_file),
        "--request-timeout", str(args.request_timeout),
        "--timeout", str(args.timeout),
        "--poll-interval", str(args.poll_interval),
        "--max-download-mib", str(args.max_download_mib),
        "--max-pixels", str(args.max_pixels),
    ]
    if args.fixture:
        command.extend(["--fixture", args.fixture])
    for host in args.allow_asset_host:
        command.extend(["--allow-asset-host", host])
    code, result = run_engine(command)
    return code, {"schema_version": 1, "ok": code == 0, "operation": "poll", "engine": result}


def command_models(args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    command = [sys.executable, "-B", str(ENGINE), "models", "--request-timeout", str(args.request_timeout)]
    if args.fixture:
        command.extend(["--fixture", args.fixture])
    code, result = run_engine(command)
    return code, {"schema_version": 1, "ok": code == 0, "operation": "models", "engine": result}


def main(argv: list[str] | None = None) -> int:
    operation = "unknown"
    args: argparse.Namespace | None = None
    try:
        args = parse_args(argv)
        operation = args.command
        if args.command == "submit":
            code, result = command_submit(args)
        elif args.command == "poll":
            code, result = command_poll(args)
        else:
            code, result = command_models(args)
        emit(result, pretty=getattr(args, "pretty", False))
        return code
    except engine.SkillError as exc:
        wrapped = CliError(exc.kind, exc.message, exit_code=exc.exit_code, details=exc.details)
        emit(error_envelope(operation, wrapped), pretty=getattr(args, "pretty", False) if args else False)
        return wrapped.exit_code
    except CliError as exc:
        emit(error_envelope(operation, exc), pretty=getattr(args, "pretty", False) if args else False)
        return exc.exit_code
    except KeyboardInterrupt:
        exc = CliError("interrupted", "Interrupted; inspect saved task state before any retry.", exit_code=130)
        emit(error_envelope(operation, exc), pretty=getattr(args, "pretty", False) if args else False)
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
