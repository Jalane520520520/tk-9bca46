from __future__ import annotations

import json
import sys

from spm_report.measurement_catalog import kind_of, read_record


def replay(report: dict) -> list:
    samples = {}
    for s in report.get("samples") or []:
        key = (int(s["assignment"]), s.get("tech_name") or "")
        samples.setdefault(key, []).append(s.get("symcache") or "")
    out = []
    for g in report.get("funnel") or []:
        a, name = int(g["assignment"]), g.get("tech_name") or ""
        blobs = samples.get((a, name), [])
        if not blobs:
            result = (
                "record not sampled"
                if kind_of(name)
                else "dropped: technique name not recognised"
            )
        elif any(read_record(b, name)[1] for b in blobs):
            result = "readable"
        else:
            result = "dropped: record does not decode"
        out.append(
            {
                "assignment": a,
                "tech_name": name,
                "records": g.get("records"),
                "result": result,
            }
        )
    return out


def main(path: str) -> None:
    with open(path, encoding="utf-8-sig") as f:
        report = json.load(f)
    for key, value in (report.get("environment") or {}).items():
        print(f"{key}: {value}")
    for err in report.get("errors") or []:
        print("ERROR", err)
    for row in replay(report):
        print(
            f"{row['assignment']} | {row['tech_name']} | {row['records']} | {row['result']}"
        )


if __name__ == "__main__":
    main(sys.argv[1])
