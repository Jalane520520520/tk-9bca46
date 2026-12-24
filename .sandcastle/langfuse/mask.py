"""Copies one Claude Code session with its secrets replaced by <REDACTED>.

Usage: python mask.py SRC_TRANSCRIPT DEST_DIR
       python mask.py --unset-for-hook
  Writes DEST_DIR/<id>.jsonl and DEST_DIR/<id>/ (the subagents and tool
  results the hook reads session_folder the transcript), and prints the new transcript
  path. Every string is masked: in .jsonl and .json files each string value of
  the JSON, in any other text file the whole text. A file that is not UTF-8
  text cannot be masked, so it raises CannotMask and the session is not sent.
  --unset-for-hook prints the MASK_ENV_NAMES the hook must run without, one
  per line, so send-sessions.sh does not keep a second list.

What counts as a secret:
- the value of every environment variable named in MASK_ENV_NAMES below, word
  for word (the factory's own tokens, if the job hands them to this step);
- connection-string passwords (PWD=..., Password=...), so a ticket that quotes
  the SQL login does not leave with its password;
- "password"/"secret"/"token"/"api key" assignments and the known token shapes
  (GitHub, Anthropic, Langfuse, DeepSeek-style sk-, AWS, Bearer, PEM keys).
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

REDACTED = "<REDACTED>"

MASK_ENV_NAMES = (
    "FACTORY_PAT",
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "CLAUDE_CODE_OAUTH_TOKEN",
    "DEEPSEEK_API_KEY",
    "LANGFUSE_CREDENTIAL_KEY",
    "SPM_TEST_ADMIN_PW",
)
# The hook signs in with this one; every other name is taken from its env.
HOOK_NEEDS = ("LANGFUSE_SECRET_KEY",)

CREDENTIAL_NAMES = (
    r"pwd|password|passwd|pass|secret|client_secret|token|access_token|"
    r"api[_-]?key|auth"
)
# Keep the name, drop the value: "PWD=abc;" -> "PWD=<REDACTED>;".
ASSIGNMENT = re.compile(
    rf"(?i)(\b(?:{CREDENTIAL_NAMES})\b[\"']?\s*[:=]\s*[\"']?)([^\s\"';,&]{{3,}})"
)
# A parsed JSON object's key never reaches ASSIGNMENT, so it is matched apart:
# {"password": "abc"} -> {"password": "<REDACTED>"}.
CREDENTIAL_KEY = re.compile(rf"(?i)(?:{CREDENTIAL_NAMES})")
SHAPES = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----"
    r"|\bgh[pousr]_[A-Za-z0-9]{20,}"
    r"|\bgithub_pat_[A-Za-z0-9_]{20,}"
    r"|\bsk-ant-[A-Za-z0-9_\-]{20,}"
    r"|\b[sp]k-lf-[A-Za-z0-9\-]{8,}"
    r"|\bsk-[A-Za-z0-9]{20,}"
    r"|\bAKIA[0-9A-Z]{16}\b"
    r"|(?i:\bbearer\s+)[A-Za-z0-9._\-]{20,}",
    re.DOTALL,
)


class CannotMask(Exception):
    """A file in the session could not be read as text, so it cannot be masked."""


def secret_env_values() -> list[str]:
    values = {os.environ.get(name, "") for name in MASK_ENV_NAMES}
    # Longest first, so a value that contains another is masked whole.
    return sorted(
        (value for value in values if len(value) >= 6), key=len, reverse=True
    )


def mask_text(text: str, values: list[str]) -> str:
    for value in values:
        text = text.replace(value, REDACTED)
    text = SHAPES.sub(REDACTED, text)
    return ASSIGNMENT.sub(lambda match: match.group(1) + REDACTED, text)


def mask_json(node, values: list[str]):
    if isinstance(node, str):
        return mask_text(node, values)
    if isinstance(node, list):
        return [mask_json(item, values) for item in node]
    if isinstance(node, dict):
        return {
            key: REDACTED
            if isinstance(item, str) and item and CREDENTIAL_KEY.fullmatch(key)
            else mask_json(item, values)
            for key, item in node.items()
        }
    return node


def mask_file(src: Path, dest: Path, values: list[str]) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        text = src.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError) as error:
        # A raw copy would send its secrets unmasked.
        raise CannotMask(f"{src}: {error}") from error
    if src.suffix == ".jsonl":
        lines = []
        # Only "\n" ends a JSONL record; splitlines() would also split on the
        # U+2028 and form feeds JSON leaves raw inside strings.
        for line in text.rstrip("\n").split("\n") if text else []:
            try:
                lines.append(
                    json.dumps(
                        mask_json(json.loads(line), values), ensure_ascii=False
                    )
                )
            except json.JSONDecodeError:
                lines.append(mask_text(line, values))
        out = "\n".join(lines) + ("\n" if text.endswith("\n") else "")
    elif src.suffix == ".json":
        try:
            out = json.dumps(
                mask_json(json.loads(text), values), ensure_ascii=False
            )
        except json.JSONDecodeError:
            out = mask_text(text, values)
    else:
        out = mask_text(text, values)
    dest.write_text(out, encoding="utf-8")


def main(src_transcript: str, dest_dir: str) -> None:
    src = Path(src_transcript)
    dest = Path(dest_dir)
    values = secret_env_values()
    mask_file(src, dest / src.name, values)
    # The hook reads the subagents and tool results here, so they go masked too.
    session_folder = src.with_suffix("")
    if session_folder.is_dir():
        for path in session_folder.rglob("*"):
            if path.is_file():
                mask_file(
                    path,
                    dest
                    / session_folder.name
                    / path.relative_to(session_folder),
                    values,
                )
    sys.stdout.write(f"{dest / src.name}\n")


if __name__ == "__main__":
    if sys.argv[1:] == ["--unset-for-hook"]:
        sys.stdout.write(
            "".join(
                f"{name}\n" for name in MASK_ENV_NAMES if name not in HOOK_NEEDS
            )
        )
    else:
        main(sys.argv[1], sys.argv[2])
