#!/usr/bin/env python3
"""Pre-flight checker for a Flow Launcher plugin folder or release zip.

Usage:
    python3 validate_plugin.py <plugin-folder>
    python3 validate_plugin.py <plugin.zip>

Exit code 0 = no errors (warnings may still be printed), 1 = errors found.
"""

from __future__ import annotations

import json
import re
import sys
import zipfile
from pathlib import Path

LANGUAGES = {
    "csharp", "fsharp",
    "python", "python_v2",
    "javascript", "javascript_v2",
    "typescript", "typescript_v2",
    "executable", "executable_v2",
}

DOTNET = {"csharp", "fsharp"}
PYTHON = {"python", "python_v2"}
NODE = {"javascript", "javascript_v2", "typescript", "typescript_v2"}
EXE = {"executable", "executable_v2"}

REQUIRED = ["ID", "ActionKeyword", "Name", "Description", "Author", "Version",
            "Language", "Website", "IcoPath", "ExecuteFileName"]

ID_RE = re.compile(r"^[0-9a-fA-F]{32}$|^[0-9a-fA-F]{8}-([0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$")
JUNK = (".git/", "__pycache__/", ".env", "node_modules/.cache/", ".DS_Store",
        ".venv/", "tests/", ".github/")


def check(manifest: dict, exists, listing, label: str) -> tuple[list[str], list[str]]:
    errs: list[str] = []
    warns: list[str] = []

    for key in REQUIRED:
        value = manifest.get(key)
        if value is None or (isinstance(value, str) and not value.strip()):
            errs.append(f"plugin.json: missing or empty '{key}'")

    pid = str(manifest.get("ID", ""))
    if pid and not ID_RE.match(pid):
        errs.append(f"plugin.json: ID '{pid}' is not a 32-char UUID")

    lang = str(manifest.get("Language", "")).strip()
    if lang and lang.lower() not in LANGUAGES:
        errs.append(f"plugin.json: Language '{lang}' not in {sorted(LANGUAGES)}")
    lang = lang.lower()

    entry = str(manifest.get("ExecuteFileName", "")).strip().replace("\\", "/")
    if entry:
        if not exists(entry):
            if lang in DOTNET:
                warns.append(f"ExecuteFileName '{entry}' not built yet (expected for a source tree)")
            else:
                errs.append(f"ExecuteFileName '{entry}' not found in {label}")
        suffix = Path(entry).suffix.lower()
        if lang in DOTNET and suffix != ".dll":
            errs.append("Language is .NET but ExecuteFileName is not a .dll")
        if lang in PYTHON and suffix not in (".py", ".pyz"):
            errs.append("Language is Python but ExecuteFileName is not .py/.pyz")
        if lang in NODE and suffix != ".js":
            errs.append("Language is JavaScript/TypeScript but ExecuteFileName is not .js")
        if lang in EXE and suffix == ".dll":
            errs.append("Language is executable but ExecuteFileName is a .dll")
        if lang in EXE and not suffix:
            warns.append("Executable has no extension; confirm the binary is committed")

    icon = str(manifest.get("IcoPath", "")).strip().replace("\\", "/")
    if icon and not icon.startswith(("http://", "https://", "data:")) and not exists(icon):
        errs.append(f"IcoPath '{icon}' not found relative to the plugin root")

    name = str(manifest.get("Name", ""))
    if any(c in name for c in "/\\:*?\"<>|"):
        warns.append("Name contains path-illegal characters; the installer uses it as a folder name")

    if lang in PYTHON and not (exists("requirements.txt") or exists("pyproject.toml")):
        warns.append("Python plugin without requirements.txt/pyproject.toml — vendored deps unclear")
    if lang in PYTHON and not any(p.startswith(("lib/", "plugin/site-packages/", "site-packages/")) for p in listing):
        warns.append("No vendored Python packages found (lib/ or site-packages/); users cannot pip install")
    if lang in NODE and not any(p.startswith("node_modules/") for p in listing):
        warns.append("No node_modules/ in the package; users cannot npm install")
    if lang.endswith("_v2") and "MinimumAppVersion" not in manifest:
        warns.append("_v2 language without MinimumAppVersion; older Flow versions will fail to load it")

    for path in listing:
        if path.startswith(JUNK) or "__pycache__/" in path:
            if path.startswith(".env"):
                errs.append(".env file in package — secrets leak")
            else:
                warns.append(f"development artifact in package: {path}")
                break

    return errs, warns


def validate_dir(root: Path) -> int:
    manifest_path = root / "plugin.json"
    if not manifest_path.is_file():
        print(f"ERROR: no plugin.json at {root}")
        return 1
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        print(f"ERROR: plugin.json is not valid JSON: {exc}")
        return 1

    listing = sorted(str(p.relative_to(root)).replace("\\", "/")
                     for p in root.rglob("*") if p.is_file())
    errs, warns = check(manifest, lambda p: (root / p).is_file(), listing, str(root))
    report(manifest, errs, warns, listing)
    return 1 if errs else 0


def validate_zip(path: Path) -> int:
    with zipfile.ZipFile(path) as zf:
        names = [n for n in zf.namelist() if not n.endswith("/")]
        if "plugin.json" not in names:
            nested = sorted({n.split("/")[0] for n in names if "/" in n})
            print("ERROR: plugin.json is not at the zip root. "
                  f"Top-level folders: {nested or 'none'}. "
                  "Flow requires the manifest at the archive root.")
            return 1
        manifest = json.loads(zf.read("plugin.json").decode("utf-8-sig"))

    listing = sorted(n.replace("\\", "/") for n in names)
    errs, warns = check(manifest, lambda p: p.replace("\\", "/") in listing, listing, str(path))
    report(manifest, errs, warns, listing)
    return 1 if errs else 0


def report(manifest: dict, errs: list[str], warns: list[str], listing: list[str]) -> None:
    print(f"Plugin : {manifest.get('Name')} ({manifest.get('Version')})")
    print(f"ID     : {manifest.get('ID')}")
    print(f"Lang   : {manifest.get('Language')}")
    print(f"Files  : {len(listing)}")
    for w in dict.fromkeys(warns):
        print(f"WARN  : {w}")
    for e in dict.fromkeys(errs):
        print(f"ERROR : {e}")
    print("OK" if not errs else f"FAILED ({len(errs)} error(s))")


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__.strip())
        return 2
    target = Path(argv[1]).expanduser()
    if target.is_dir():
        return validate_dir(target)
    if target.is_file() and target.suffix.lower() == ".zip":
        return validate_zip(target)
    print(f"ERROR: {target} is neither a folder nor a .zip")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
