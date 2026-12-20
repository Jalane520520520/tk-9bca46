"""The saved SQL password in settings.ini is recovered by anyone who can read the file and call
secret.unprotect (same Windows user: DPAPI without entropy; here the dev backend)."""
import configparser, pathlib, tempfile

from spm_report import config, secret


def test_db_password_not_recoverable_without_a_secret():
    d = pathlib.Path(tempfile.mkdtemp())
    ini = d / "settings.ini"
    config.save_db_settings({"模式": "远端", "主机": "db1", "端口": "1433", "登录方式": "sql", "账号": "sa", "密码": "Hunter2-real"}, path=ini)
    cp = configparser.ConfigParser(interpolation=None)
    cp.read(ini, encoding="utf-8")
    blob = cp["数据源"]["密码密文"]
    assert "Hunter2-real" not in ini.read_text("utf-8")
    assert secret.unprotect(blob, d) != "Hunter2-real", "password read back with no key other than the file's own folder"
