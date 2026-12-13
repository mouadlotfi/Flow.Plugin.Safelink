#!/usr/bin/env python3
"""Smoke-test a Flow Launcher V2 plugin without Flow Launcher.

Spawns the plugin entry file exactly like Flow does (a child process speaking
newline-delimited JSON-RPC on stdin/stdout), performs the initialize handshake,
then sends one or more queries and prints the returned rows.

Usage:
    python3 smoke_v2.py --plugin . --query "ABC-123"
    python3 smoke_v2.py --plugin . --query "" --query "hello" --json
    python3 smoke_v2.py --plugin . --request 'context_menu:["item-1"]'

Exit code 0 when every request produced a well-formed response.
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import subprocess
import sys
import threading
import time


def _pump(stream, q):
    for line in iter(stream.readline, ""):
        q.put(line)
    q.put(None)


class _Fatal(Exception):
    """Abort the run after an unrecoverable protocol failure."""


class PluginProcess:
    def __init__(self, python: str, entry: str, cwd: str, timeout: float = 15.0):
        env = os.environ.copy()
        env.setdefault("PYTHONIOENCODING", "utf-8")
        env.setdefault("PYTHONDONTWRITEBYTECODE", "1")
        self.timeout = timeout
        self.proc = subprocess.Popen(
            [python, entry],
            cwd=cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=env,
        )
        self.out_q: queue.Queue = queue.Queue()
        self.err_lines: list[str] = []
        self._err_q: queue.Queue = queue.Queue()
        threading.Thread(target=_pump, args=(self.proc.stdout, self.out_q), daemon=True).start()
        threading.Thread(target=_pump, args=(self.proc.stderr, self._err_q), daemon=True).start()
        self._id = 0
        self.host_calls: list[tuple[str, list]] = []

    def _next_message(self, deadline: float):
        try:
            line = self.out_q.get(timeout=max(0.0, deadline - time.time()))
        except queue.Empty:
            raise TimeoutError
        if line is None:
            raise RuntimeError("plugin closed stdout (crash or early exit)")
        line = line.strip()
        if not line:
            return self._next_message(deadline)
        try:
            return json.loads(line)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"non-JSON on stdout: {line[:300]!r}") from exc

    def call(self, method: str, params: list):
        self._id += 1
        rid = self._id
        payload = {"jsonrpc": "2.0", "id": rid, "method": method, "params": params}
        try:
            self.proc.stdin.write(json.dumps(payload) + "\n")
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            raise RuntimeError("plugin closed stdin") from exc

        deadline = time.time() + self.timeout
        while True:
            try:
                msg = self._next_message(deadline)
            except TimeoutError:
                raise TimeoutError(
                    f"no response to '{method}' within {self.timeout}s "
                    "(blocking I/O inside the handler?)"
                )
            if "method" in msg:
                # Plugin -> host call (FuzzySearch, OpenUrl, ...): answer with null
                # so the plugin never waits forever, and record it for inspection.
                self.host_calls.append((msg["method"], msg.get("params", [])))
                if "id" in msg:
                    self.proc.stdin.write(
                        json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": None}) + "\n"
                    )
                    self.proc.stdin.flush()
                continue
            if msg.get("id") == rid:
                if msg.get("error"):
                    raise RuntimeError(f"plugin returned error: {msg['error']}")
                return msg.get("result")
            # Stale response from a cancelled request: ignore.

    def stderr_text(self) -> str:
        while True:
            try:
                line = self._err_q.get_nowait()
            except queue.Empty:
                break
            if line:
                self.err_lines.append(line.rstrip())
        return "\n".join(self.err_lines)

    def close(self):
        try:
            self.call("close", [])
        except Exception:
            pass
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()


QUERY_TEMPLATE = {
    "originalQuery": "",
    "trimmedQuery": "",
    "search": "",
    "searchTerms": [],
    "actionKeyword": "",
    "isReQuery": False,
    "isHomeQuery": False,
}


def query_object(text: str, keyword: str) -> dict:
    obj = dict(QUERY_TEMPLATE)
    obj["originalQuery"] = f"{keyword} {text}".strip()
    obj["trimmedQuery"] = obj["originalQuery"]
    obj["search"] = text
    obj["searchTerms"] = text.split() if text else []
    obj["actionKeyword"] = keyword
    obj["isHomeQuery"] = not text
    return obj


def print_rows(result, show_json: bool) -> int:
    if result is None:
        print("  <no result envelope>")
        return 0
    if show_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return len(result.get("result") or []) if isinstance(result, dict) else 0
    rows = result.get("result") if isinstance(result, dict) else None
    if rows is None:
        print(f"  unexpected payload: {result!r}")
        return 0
    if not rows:
        print("  <no rows>")
    for i, row in enumerate(rows, 1):
        title = row.get("Title") or row.get("title") or "?"
        subtitle = row.get("SubTitle") or row.get("subtitle") or ""
        score = row.get("Score", row.get("score", 0))
        icon = row.get("IcoPath") or row.get("icon") or ""
        print(f"  {i:>2}. {title}  |  {subtitle}  [score={score}] {icon}")
    if isinstance(result, dict) and result.get("debugMessage"):
        print(f"  debug: {result['debugMessage']}")
    return len(rows)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plugin", default=".", help="plugin folder containing plugin.json")
    ap.add_argument("--python", default=sys.executable, help="interpreter to run the entry file")
    ap.add_argument("--query", action="append", default=[], help="query text (repeatable)")
    ap.add_argument("--keyword", default="", help="action keyword used to build the Query object")
    ap.add_argument("--request", action="append", default=[],
                    help="extra call as method:[json,args]")
    ap.add_argument("--settings", default="", help="JSON object passed as the settings map")
    ap.add_argument("--json", action="store_true", help="dump raw response payloads")
    ap.add_argument("--timeout", type=float, default=15.0)
    args = ap.parse_args(argv[1:])

    plugin_dir = os.path.abspath(args.plugin)
    manifest_path = os.path.join(plugin_dir, "plugin.json")
    if not os.path.isfile(manifest_path):
        print(f"no plugin.json in {plugin_dir}")
        return 2
    with open(manifest_path, encoding="utf-8-sig") as fh:
        manifest = json.load(fh)

    language = str(manifest.get("Language", ""))
    entry = manifest.get("ExecuteFileName", "")
    if not entry or not os.path.isfile(os.path.join(plugin_dir, entry)):
        print(f"ExecuteFileName '{entry}' not found in {plugin_dir}")
        return 2
    if language.lower() != "python_v2":
        print(f"warning: Language is '{language}', not 'python_v2'. This harness only speaks V2 "
              "(newline-delimited). V1 plugins take the request in sys.argv[1].")

    settings = json.loads(args.settings) if args.settings else {}
    proc = PluginProcess(args.python, entry, plugin_dir, timeout=args.timeout)
    failures = 0
    try:
        try:
            proc.call("initialize", [{"api": None, "currentPluginMetadata": manifest}])
        except Exception as exc:
            print(f"initialize FAILED: {exc}")
            failures += 1
            raise _Fatal from exc
        for text in args.query:
            print(f"query({text!r}):")
            try:
                result = proc.call("query", [query_object(text, args.keyword), settings])
            except Exception as exc:
                print(f"  FAILED: {exc}")
                failures += 1
                continue
            print_rows(result, args.json)
        for spec in args.request:
            method, _, raw = spec.partition(":")
            params = json.loads(raw) if raw.strip() else []
            print(f"{method}({params}):")
            try:
                print_rows(proc.call(method, params), True)
            except Exception as exc:
                print(f"  FAILED: {exc}")
                failures += 1
    except _Fatal:
        pass
    finally:
        err = proc.stderr_text()
        if proc.host_calls:
            print("host calls made by the plugin:")
            for name, params in proc.host_calls:
                print(f"  {name}({params})")
        if err:
            print("stderr:")
            print("\n".join("  " + line for line in err.splitlines()[-20:]))
        proc.close()

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
