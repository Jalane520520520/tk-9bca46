import pytest


def gate_opened(real, message="test gate open"):

    def check(folder=None, *a, **k):
        if folder is None and not a and not k:
            return True, message
        return real(folder, *a, **k)

    return check


@pytest.fixture(autouse=True)
def _license_gate_open(monkeypatch):
    from spm_report import license as lic

    monkeypatch.setattr(lic, "check", gate_opened(lic.check))
