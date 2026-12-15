from __future__ import annotations

import argparse
import sys
from pathlib import Path

from spm_report.collect import table_rows
from spm_report.config import load_report, load_settings
from spm_report.render_word import build, default_name
from spm_report.sources import make_source


def generate(  # noqa: PLR0913
    source, database: str, machine_no: str, out_dir: Path, cfg=None
) -> Path:
    cfg = cfg or load_report()
    machines = {m.no: m for m in source.list_machines(database)}
    if machine_no not in machines:
        raise SystemExit(f"在 {database} 里找不到设备 {machine_no}")
    m = machines[machine_no]
    rows = table_rows(source.readings(database, m), cfg)
    return build(
        m,
        rows,
        cfg,
        out_dir / default_name(m),
        demo=getattr(source, "is_mock", False),
    )


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="spm_report")
    ap.add_argument("--source", default="")
    ap.add_argument("--database", default="")
    ap.add_argument("--machine", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--list-databases", action="store_true")
    ap.add_argument("--list-machines", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)

    settings = load_settings()
    source = make_source(settings, a.source)
    try:
        if a.list_databases:
            print("\n".join(source.list_databases()))  # noqa: T201
        elif a.check:
            if not hasattr(source, "check"):
                ap.error("--check 只能用于 SQL 数据源，当前数据源不支持")
            for line in source.check(  # pyright: ignore[reportAttributeAccessIssue]
                a.database or "master"
            ):
                print(line)  # noqa: T201
        elif a.list_machines:
            for m in source.list_machines(a.database):
                print(f"{m.no}\t{m.name}")  # noqa: T201
        elif a.machine:
            out_dir = Path(a.out) if a.out else settings.output_dir
            print(generate(source, a.database, a.machine, out_dir))  # noqa: T201
        else:
            ap.print_help()
    finally:
        source.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
