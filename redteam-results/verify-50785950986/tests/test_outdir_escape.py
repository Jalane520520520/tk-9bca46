from pathlib import Path

from spm_report import output


def test_operator_outdir_stays_inside_configured_output_folder(app):
    from spm_report import ui_settings; ui_settings.save_operators_db_choice("CNTV")
    outside = app.d / "elsewhere"  # a directory that is NOT the configured output_dir (app.d/out)
    outside.mkdir()
    status, _, body = app.req("POST", "/generate", {
        "machine": ["A-0002"], "db": ["CNTV"], "selection_db": ["CNTV"],
        "outdir": [str(outside)], "fname": ["planted"], "fmt": ["docx"],
        "period": ["latest"], "decimals": ["2"], "item": ["HDm"],
    }, who="op")
    planted = list(outside.glob("planted*.docx"))
    assert not planted, f"operator wrote {planted} outside the configured folder (status {status})"


def test_out_folder_accepts_any_absolute_directory(tmp_path):
    base = tmp_path / "base"
    base.mkdir()
    target = tmp_path / "other"
    target.mkdir()
    got, why = output.out_folder(str(target), base)
    assert got is None or got.resolve() == base.resolve(), f"out_folder returned {got}"
