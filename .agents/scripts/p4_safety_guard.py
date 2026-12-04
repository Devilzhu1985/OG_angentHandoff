#!/usr/bin/env python3
"""PreToolUse safety guard for Perforce & destructive shell operations.

Enforces:
1. HARD DENY on `p4 submit` (never submit without explicit user approval).
2. HARD DENY on P4 file mutations (`edit`, `add`, `delete`, `move`, `reopen`, `reconcile`)
   that omit a numbered changelist flag (`-c <digits>`) after the subcommand.
3. FORCE ASK on destructive P4 commands (`revert`, `obliterate`, `shelve -d`, `change -d`)
   and force-delete shell commands (`rm -rf`, `Remove-Item -Force`, `del /f`, `rmdir /s`).
4. Preserves normal approval prompts (`ask`) for any `BypassSandbox: true` command.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys


P4_GLOBAL_FLAGS_WITH_ARG = {
    "-b", "-c", "-C", "-d", "-E", "-F", "-H", "-L",
    "-p", "-P", "-Q", "-r", "-u", "-x", "-z", "-Z",
}

P4_CL_REQUIRED_SUBCMDS = {"edit", "add", "delete", "move", "reopen", "reconcile"}
P4_DESTRUCTIVE_SUBCMDS = {"revert", "obliterate"}

DESTRUCTIVE_FS_PATTERNS = [
    (re.compile(r"(?:^|[;&|\n\s])rm\s+[^\n;|&]*-[a-zA-Z]*[rf][a-zA-Z]*\b", re.IGNORECASE), "rm with -r/-f"),
    (re.compile(r"\bRemove-Item\b[^\n;|&]*-Force\b", re.IGNORECASE), "Remove-Item -Force"),
    (re.compile(r"(?:^|[;&|\n\s])(?:del|erase)\s+[^\n;|&]*/[fq]\b", re.IGNORECASE), "del /f or /q"),
    (re.compile(r"(?:^|[;&|\n\s])(?:rmdir|rd)\s+[^\n;|&]*/s\b", re.IGNORECASE), "rmdir /s"),
]


def respond(decision: str, reason: str = "") -> None:
    payload = {"decision": decision}
    if reason:
        payload["reason"] = reason
    sys.stdout.write(json.dumps(payload))
    sys.exit(0)


def split_shell_segments(cmd: str) -> list[str]:
    return [seg.strip() for seg in re.split(r"&&|\|\||[;|\n]", cmd) if seg.strip()]


def tokenize(segment: str) -> list[str]:
    try:
        return shlex.split(segment, posix=False)
    except ValueError:
        return segment.split()


def strip_quotes(tok: str) -> str:
    if len(tok) >= 2 and tok[0] == tok[-1] and tok[0] in ("'", '"'):
        return tok[1:-1]
    return tok


def is_p4_binary(tok: str) -> bool:
    name = os.path.basename(strip_quotes(tok)).lower()
    return name in ("p4", "p4.exe")


def parse_p4_segment(tokens: list[str]) -> tuple[str, list[str]] | None:
    idx = 0
    while idx < len(tokens) and tokens[idx] in ("&", "call", "cmd", "/c", "/C"):
        idx += 1
    if idx >= len(tokens) or not is_p4_binary(tokens[idx]):
        return None

    idx += 1
    while idx < len(tokens):
        tok = strip_quotes(tokens[idx])
        if tok.startswith("-"):
            if tok in P4_GLOBAL_FLAGS_WITH_ARG:
                idx += 2
            else:
                idx += 1
            continue
        return tok.lower(), [strip_quotes(t) for t in tokens[idx + 1 :]]
    return None


def has_numbered_cl_flag(sub_args: list[str]) -> bool:
    for i, arg in enumerate(sub_args):
        if arg == "-c" and i + 1 < len(sub_args) and sub_args[i + 1].isdigit():
            return True
        if re.fullmatch(r"-c\d+", arg):
            return True
    return False


def check_command(cmd: str, bypass_sandbox: bool) -> None:
    if not cmd:
        respond("ask" if bypass_sandbox else "allow")

    for seg in split_shell_segments(cmd):
        tokens = tokenize(seg)
        parsed = parse_p4_segment(tokens)
        if not parsed:
            continue
        subcmd, sub_args = parsed

        if subcmd == "submit":
            respond(
                "deny",
                "[SAFETY GUARD] `p4 submit` is hard-blocked. Never submit without explicit user approval. "
                "Leave changes in a pending numbered changelist (or shelve them for handoff).",
            )

        if subcmd in P4_CL_REQUIRED_SUBCMDS:
            if subcmd == "reconcile" and any(a == "-n" or a == "--preview" for a in sub_args):
                continue
            if not has_numbered_cl_flag(sub_args):
                respond(
                    "deny",
                    f"[SAFETY GUARD] `p4 {subcmd}` must include a numbered changelist (`-c <CL_NUMBER>`). "
                    "Create or reuse a numbered pending changelist first so all changes stay tracked.",
                )

        if subcmd in P4_DESTRUCTIVE_SUBCMDS:
            extra = " Never run `p4 revert -k` on a whole folder — target individual file paths only." if subcmd == "revert" else ""
            respond(
                "force_ask",
                f"[SAFETY GUARD] Destructive Perforce command `p4 {subcmd}` requires explicit user confirmation.{extra}",
            )
        if subcmd in {"shelve", "change"} and any(a == "-d" for a in sub_args):
            respond(
                "force_ask",
                f"[SAFETY GUARD] Destructive Perforce command `p4 {subcmd} -d` requires explicit user confirmation.",
            )

    for pattern, label in DESTRUCTIVE_FS_PATTERNS:
        if pattern.search(cmd):
            respond(
                "force_ask",
                f"[SAFETY GUARD] Force-delete command ({label}) detected. "
                "Prefer `p4 delete -c <CL>` or safe Recycle-Bin deletion.",
            )

    if bypass_sandbox:
        respond("ask")
    respond("allow")


def main() -> None:
    try:
        raw = sys.stdin.read()
        data = json.loads(raw) if raw.strip() else {}
    except Exception as exc:
        respond("force_ask", f"[SAFETY GUARD] Failed to parse hook input ({exc}); requesting confirmation.")

    tool_call = data.get("toolCall") or {}
    args = tool_call.get("args") or {}
    cmd = args.get("CommandLine") or ""
    bypass_sandbox = bool(args.get("BypassSandbox", False))

    check_command(cmd, bypass_sandbox)


if __name__ == "__main__":
    main()
