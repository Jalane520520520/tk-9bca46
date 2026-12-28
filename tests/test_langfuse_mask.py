"""The Langfuse step sends only a masked copy of each session (.sandcastle/langfuse/mask.py)."""

import json
import subprocess
import sys
from pathlib import Path

MASK = (
    Path(__file__).resolve().parent.parent
    / ".sandcastle"
    / "langfuse"
    / "mask.py"
)


def _session(tmp_path: Path, lines: list[dict], beside: dict[str, str]) -> Path:
    folder = tmp_path / "projects" / "-home-runner-work"
    folder.mkdir(parents=True)
    transcript = folder / "abc.jsonl"
    transcript.write_text(
        "".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8"
    )
    for name, text in beside.items():
        path = folder / "abc" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return transcript


def _mask(transcript: Path, dest: Path, env: dict[str, str]) -> Path:
    run = subprocess.run(
        [sys.executable, "-I", str(MASK), str(transcript), str(dest)],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    return Path(run.stdout.strip())


def test_secrets_are_replaced_and_the_rest_is_kept(tmp_path):
    ticket = "Connect with DRIVER={SQL Server};UID=reader;PWD=Hunter2xyz;DATABASE=Condmaster"
    transcript = _session(
        tmp_path,
        [
            {"type": "user", "message": {"content": ticket}},
            {
                "type": "assistant",
                "message": {
                    "content": [
                        {"type": "text", "text": "token: ghp_" + "a" * 36}
                    ]
                },
            },
        ],
        {
            "subagents/agent-1.jsonl": json.dumps(
                {"text": "the pat is factory-pat-value-123"}
            )
            + "\n",
            "tool-results/out.txt": "Authorization: Bearer " + "b" * 40,
        },
    )
    masked = _mask(
        transcript,
        tmp_path / "masked",
        {"FACTORY_PAT": "factory-pat-value-123"},
    )

    sent = "".join(
        p.read_text() for p in (tmp_path / "masked").rglob("*") if p.is_file()
    )
    for secret in (
        "Hunter2xyz",
        "ghp_" + "a" * 36,
        "factory-pat-value-123",
        "b" * 40,
    ):
        assert secret not in sent
    assert "UID=reader;PWD=<REDACTED>;DATABASE=Condmaster" in masked.read_text()
    assert (
        tmp_path / "masked" / "abc" / "subagents" / "agent-1.jsonl"
    ).exists()
    for line in masked.read_text().splitlines():
        json.loads(line)


def test_a_file_that_is_not_utf8_stops_the_session_instead_of_leaving_unmasked(
    tmp_path,
):
    transcript = _session(tmp_path, [{"type": "user"}], {})
    tool_result = transcript.with_suffix("") / "tool-results" / "out.txt"
    tool_result.parent.mkdir(parents=True)
    tool_result.write_bytes("PWD=秘密口令123;".encode("gbk"))

    run = subprocess.run(
        [
            sys.executable,
            "-I",
            str(MASK),
            str(transcript),
            str(tmp_path / "masked"),
        ],
        capture_output=True,
        text=True,
        env={},
    )

    assert run.returncode != 0
    assert "CannotMask" in run.stderr
    assert not (
        tmp_path / "masked" / "abc" / "tool-results" / "out.txt"
    ).exists()


def test_a_line_separator_inside_a_string_keeps_the_record_whole_and_masked(
    tmp_path,
):
    folder = tmp_path / "projects" / "-home-runner-work"
    folder.mkdir(parents=True)
    transcript = folder / "abc.jsonl"
    record = {
        "type": "user",
        "message": {"content": 'a\u2028 password="Hunter2xyz"'},
    }
    transcript.write_text(
        json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    masked = _mask(transcript, tmp_path / "masked", {})

    records = masked.read_text(encoding="utf-8").split("\n")
    assert records[-1] == ""
    assert len(records) == 2
    assert "Hunter2xyz" not in records[0]
    assert json.loads(records[0])["type"] == "user"


def test_a_json_value_under_a_secret_key_is_replaced(tmp_path):
    tool_call = {
        "type": "tool_use",
        "input": {
            "server": "10.0.0.5",
            "Password": "Hunter2",
            "token": "abc123",
        },
    }
    transcript = _session(tmp_path, [{"message": {"content": [tool_call]}}], {})

    masked = _mask(transcript, tmp_path / "masked", {})

    sent = json.loads(masked.read_text(encoding="utf-8"))["message"]["content"][
        0
    ]
    assert sent["input"] == {
        "server": "10.0.0.5",
        "Password": "<REDACTED>",
        "token": "<REDACTED>",
    }


def test_the_hook_runs_without_every_masked_token_but_its_own_key():
    run = subprocess.run(
        [sys.executable, "-I", str(MASK), "--unset-for-hook"],
        capture_output=True,
        text=True,
        check=True,
    )

    names = run.stdout.split()
    assert {
        "FACTORY_PAT",
        "GH_TOKEN",
        "GITHUB_TOKEN",
        "SPM_TEST_ADMIN_PW",
    } <= set(names)
    assert "LANGFUSE_SECRET_KEY" not in names
