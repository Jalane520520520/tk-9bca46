from spm_report import ui_settings
from spm_report.render_word import picture_folder

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c6360f8cfc0f01f0005000201a5f645400000000049454e44ae426082")


def test_operator_confined_to_db_A_reads_picture_of_machine_only_in_db_B(app):
    # mock: CNTV has A-0002, BONM has YM-7001 (only in BONM). Operators are pinned to CNTV.
    ui_settings.save_operators_db_choice("CNTV")
    pics = app.d / "pics"
    folder = picture_folder(pics, "BONM")
    folder.mkdir(parents=True)
    (folder / "YM-7001.png").write_bytes(PNG)
    status, _, body = app.req("GET", "/picture?m=YM-7001", who="op")
    assert status in (403, 404), f"operator in CNTV got {status} with {len(body)} bytes of BONM's picture"
