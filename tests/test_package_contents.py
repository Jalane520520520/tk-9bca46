"""What goes into the installer (ticket 54).

Reads the build and installer definitions, not a built installer (that needs Windows):
- the build copies into the package only the files listed here: never notes/, sql/ or a key
  (Jalane 12-18: they hold the Provider's Database exports, internal notes and a script that
  changes the server);
- an upgrade never overwrites a file the Site owns;
- every package a build installs is pinned with ==;
- the build copy of the app (ci/app) equals the source, or the failure names every difference.
Each rule has a deliberate bad example next to the check on today's files.
"""

import ast
import re
import shutil
from pathlib import Path

DEAL = Path(__file__).resolve().parents[1]
CI_APP = DEAL / "ci" / "app"
ISS = DEAL / "ci" / "installer" / "SPMReport.iss"

# Files the build adds next to the PyInstaller output. Nothing else goes into the package folder.
SHIPPED_EXTRAS = {"report.ini", "settings.example.ini", "queries.sql"}
# The Site writes or edits these next to the exe; an upgrade must leave them alone.
SITE_FILES = {
    "settings.ini",
    "report.ini",
    "ui_settings.json",
    "users.json",
    "license.lic",
    "license_旧.lic",
    "license_state.json",
    "report_db.json",
    "machine_id.json",
    "last_seen.json",
    "pc_hardware_uuid.json",
    "机器码.txt",
}
# Folders and file kinds that must never reach a customer PC.
NEVER_SHIP = (r"\notes", r"\sql", "*.pem", "*.key")
# Copies of source files kept in ci/app; ci/app/run_web.py and spm.ico exist only there.
MIRRORED = (
    "requirements.txt",
    "queries.sql",
    "report.ini",
    "settings.example.ini",
    "run_selfcheck.py",
    "tools/license_tool.py",
    "tools/make_license.py",
)


def ps_build_files():
    return sorted(
        [
            *(DEAL / "ci" / ".github" / "workflows").glob("*.yml"),
            *(DEAL / "tools" / "windows").glob("*.yml"),
            *(DEAL / "tools" / "windows").glob("*.ps1"),
        ]
    )


# ---- what the build copies into the package folder ----


def ps_package_copies(text):
    """Names a PowerShell build copies into the package folder $d."""
    names = []
    for m in re.finditer(r"Copy-Item\b([^\n;]*?)\s+\$d\b", text):
        for word in m.group(1).split():
            if not word.startswith("-"):
                names += [n.strip("'\"") for n in word.split(",") if n]
    return names


def _into_package(node):
    """True for `d` or `d / "x"`: the package folder in build_on_mac.py."""
    while isinstance(node, ast.BinOp):
        node = node.left
    return isinstance(node, ast.Name) and node.id == "d"


def _is_copy(node):
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in ("copy", "copy2", "copyfile", "copytree")
        and len(node.args) >= 2
        and _into_package(node.args[1])
    )


def py_package_copies(text):
    """Names a Python build copies into the package folder `d`."""
    names = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.For) and any(
            _is_copy(n) for b in node.body for n in ast.walk(b)
        ):
            names += [
                c.value
                for c in ast.walk(node.iter)
                if isinstance(c, ast.Constant) and isinstance(c.value, str)
            ]
        elif _is_copy(node):
            src = node.args[0]
            if isinstance(src, ast.BinOp) and isinstance(
                src.right, ast.Constant
            ):
                names.append(src.right.value)
    return names


def package_copy_faults():
    faults = []
    for path in ps_build_files():
        for name in ps_package_copies(path.read_text("utf-8-sig")):
            if name not in SHIPPED_EXTRAS:
                faults.append(f"{path.relative_to(DEAL)}: copies {name}")
    mac = DEAL / "tools" / "build_on_mac.py"
    for name in py_package_copies(mac.read_text("utf-8")):
        if name not in SHIPPED_EXTRAS:
            faults.append(f"{mac.relative_to(DEAL)}: copies {name}")
    return faults


def test_the_build_copies_only_the_listed_files():
    assert package_copy_faults() == []


def test_a_build_copying_notes_sql_or_a_key_is_caught():
    ps = (
        '$d = "dist/x"\n'
        "Copy-Item -Recurse notes,sql $d; New-Item x\n"
        "Copy-Item report.ini,vendor/key.pem $d\n"
        'Copy-Item "dist/发证工具.exe" ../vendor/\n'
    )
    assert ps_package_copies(ps) == [
        "notes",
        "sql",
        "report.ini",
        "vendor/key.pem",
    ]
    py = (
        "for x in ('notes', 'sql'):\n    shutil.copytree(app / x, d / x)\n"
        "shutil.copy2(app / 'key.pem', d)\n"
        "shutil.copy2(ci / 'patch_key.py', work)\n"
    )
    assert py_package_copies(py) == ["notes", "sql", "key.pem"]


# ---- the installer ----


def iss_entries(text, section):
    """[{param: value}] for each line of an Inno Setup section."""
    m = re.search(
        rf"^\[{section}\]\s*$(.*?)(?=^\[)", text, re.MULTILINE | re.DOTALL
    )
    entries = []
    for line in (m.group(1) if m else "").splitlines():
        if line.strip() and not line.lstrip().startswith((";", "#")):
            pairs = re.findall(r'(\w+):\s*("[^"]*"|[^;]*)', line)
            entries.append({k: v.strip().strip('"') for k, v in pairs})
    return entries


def never_ships(source):
    """True when an installer Source is inside a NEVER_SHIP folder or vendor/, or is a key."""
    low = source.lower()
    folders = [p.lower() + "\\" for p in NEVER_SHIP if not p.startswith("*")]
    kinds = [p[1:].lower() for p in NEVER_SHIP if p.startswith("*")]
    return any(f in low for f in [*folders, "\\vendor\\"]) or low.endswith(
        tuple(kinds)
    )


def excludes_faults(entry):
    """The line that ships the whole package folder must leave out Site files and secrets."""
    excludes = {x.strip() for x in entry.get("Excludes", "").split(",")}
    faults = [
        f"upgrade overwrites {x}: not in Excludes"
        for x in sorted(SITE_FILES - excludes)
    ]
    return faults + [
        f"{x} not in Excludes" for x in NEVER_SHIP if x not in excludes
    ]


def installer_faults(text):
    faults = []
    for e in iss_entries(text, "Files"):
        source = e.get("Source", "")
        name = source.rsplit("\\", 1)[-1]
        flags = e.get("Flags", "").split()
        if never_ships(source):
            faults.append(f"ships {source}")
        if name in SITE_FILES and "onlyifdoesntexist" not in flags:
            faults.append(f"upgrade overwrites {name}")
        if name == "*" and "recursesubdirs" in flags:
            faults += excludes_faults(e)
    for e in iss_entries(text, "InstallDelete"):
        if e.get("Name", "").rsplit("\\", 1)[-1] in SITE_FILES:
            faults.append(f"upgrade deletes {e['Name']}")
    return faults


def test_the_installer_ships_no_notes_sql_or_key_and_keeps_site_files():
    assert installer_faults(ISS.read_text("utf-8-sig")) == []


def test_a_bad_installer_is_caught():
    bad = (
        "[Files]\n"
        'Source: "..\\app\\dist\\x\\*"; DestDir: "{app}"; Flags: recursesubdirs; '
        'Excludes: "users.json"\n'
        'Source: "..\\app\\notes\\db.md"; DestDir: "{app}"\n'
        'Source: "..\\app\\sql\\change.sql"; DestDir: "{app}"\n'
        'Source: "..\\app\\vendor\\key.pem"; DestDir: "{app}"\n'
        'Source: "..\\app\\dist\\x\\server.PEM"; DestDir: "{app}"\n'
        'Source: "..\\app\\dist\\x\\report.ini"; DestDir: "{app}"; Flags: ignoreversion\n'
        "[InstallDelete]\n"
        'Type: files; Name: "{app}\\settings.ini"\n'
        "[Icons]\n"
    )
    faults = installer_faults(bad)
    assert "upgrade overwrites settings.ini: not in Excludes" in faults
    assert r"\notes not in Excludes" in faults
    assert "ships ..\\app\\notes\\db.md" in faults
    assert "ships ..\\app\\sql\\change.sql" in faults
    assert "ships ..\\app\\vendor\\key.pem" in faults
    assert "ships ..\\app\\dist\\x\\server.PEM" in faults
    assert "upgrade overwrites report.ini" in faults
    assert "upgrade deletes {app}\\settings.ini" in faults


# ---- pinned dependencies ----

_TAKES_VALUE = {
    "-r",
    "-c",
    "-i",
    "--index-url",
    "--trusted-host",
    "--requirement",
}


def unpinned_pip(text):
    """Packages named on a `pip install` line without an exact == version."""
    found = []
    for line in text.splitlines():
        m = re.search(r"pip install\b(.*)", line)
        if not m:
            continue
        words = m.group(1).split("|")[0].split()
        skip = False
        for w in words:
            if skip:
                skip = False
            elif w in _TAKES_VALUE:
                skip = True
            elif not w.startswith("-") and "==" not in w:
                found.append(w)
    return found


def unpinned_requirements(text):
    """Lines of a requirements file that do not pin an exact version."""
    text = text.replace("\\\n", " ")
    return [
        line.split()[0]
        for line in text.splitlines()
        if line.strip()
        and not line.lstrip().startswith(("#", "-"))
        and "==" not in line
    ]


def extras_next_to_requirements(text):
    """Packages named on a `pip install -r ...` line; hash mode refuses them."""
    found = []
    for line in text.splitlines():
        m = re.search(r"pip install\b(.*)", line)
        if not m:
            continue
        words = m.group(1).split("|")[0].split()
        if "-r" not in words and "--requirement" not in words:
            continue
        skip = False
        for w in words:
            if skip:
                skip = False
            elif w in _TAKES_VALUE:
                skip = True
            elif not w.startswith("-"):
                found.append(w)
    return found


def pin_faults():
    faults = []
    for path in [*ps_build_files(), DEAL / "tools" / "build_on_mac.py"]:
        for pkg in unpinned_pip(path.read_text("utf-8-sig")):
            faults.append(f"{path.relative_to(DEAL)}: pip install {pkg}")
    for name in ("requirements.txt", "requirements-check.txt"):
        for pkg in unpinned_requirements((DEAL / name).read_text("utf-8")):
            faults.append(f"{name}: {pkg}")
    return faults


def test_every_installed_package_is_pinned():
    assert pin_faults() == []


def test_an_unpinned_package_is_caught():
    assert unpinned_pip("run: python -m pip install -q pillow pywinauto") == [
        "pillow",
        "pywinauto",
    ]
    assert (
        unpinned_pip(
            "pip install -q -i https://m/simple --require-hashes -r app/requirements.txt"
        )
        == []
    )
    assert unpinned_pip("pip install -r r.txt pyinstaller | Out-Null") == [
        "pyinstaller"
    ]
    assert unpinned_requirements("ruff==0.17.7\npytest-cov\n# note\n") == [
        "pytest-cov"
    ]


def test_a_hashed_requirements_install_names_nothing_else():
    # requirements.txt carries --hash lines, so pip runs in hash mode and refuses any
    # package named next to it without a hash. Those packages belong in requirements.txt.
    assert extras_next_to_requirements(
        "run: python -m pip install -q -r app/requirements.txt pillow==13.0.0"
    ) == ["pillow==13.0.0"]
    assert (
        extras_next_to_requirements(
            "pip install -q --require-hashes -r app/requirements.txt | Out-Null"
        )
        == []
    )
    assert extras_next_to_requirements("pip install -q pillow==13.0.0") == []
    faults = []
    for path in ps_build_files():
        for pkg in extras_next_to_requirements(path.read_text("utf-8-sig")):
            faults.append(f"{path.relative_to(DEAL)}: {pkg} next to -r")
    assert faults == []


# ---- ci/app equals the source ----


def copy_differences(src, copy):
    """Every file of the source app that is missing from or differs in the build copy, and
    every code file only the build copy has."""
    out = []
    pkg_src, pkg_copy = src / "spm_report", copy / "spm_report"

    def files(root):
        return {
            p.relative_to(root)
            for p in root.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts
        }

    a, b = files(pkg_src), files(pkg_copy)
    out += [f"missing in build copy: spm_report/{p}" for p in sorted(a - b)]
    out += [f"only in build copy: spm_report/{p}" for p in sorted(b - a)]
    pairs = [
        (pkg_src / p, pkg_copy / p, f"spm_report/{p}") for p in sorted(a & b)
    ]
    pairs += [(src / m, copy / m, m) for m in MIRRORED]
    for s, c, name in pairs:
        if not c.exists():
            out.append(f"missing in build copy: {name}")
        elif s.read_bytes() != c.read_bytes():
            out.append(f"differs: {name}")
    return out


def test_the_build_copy_equals_the_source():
    assert copy_differences(DEAL, CI_APP) == []


def test_every_difference_in_the_build_copy_is_named(tmp_path):
    src, copy = tmp_path / "src", tmp_path / "copy"
    for root in (src, copy):
        (root / "spm_report").mkdir(parents=True)
        for m in MIRRORED:
            (root / m).parent.mkdir(parents=True, exist_ok=True)
            (root / m).write_text("same")
    (src / "spm_report" / "a.py").write_text("new")
    (copy / "spm_report" / "a.py").write_text("old")
    (src / "spm_report" / "b.py").write_text("x")
    (copy / "spm_report" / "c.py").write_text("x")
    (copy / "report.ini").write_text("changed")
    shutil.rmtree(copy / "tools")
    assert copy_differences(src, copy) == [
        "missing in build copy: spm_report/b.py",
        "only in build copy: spm_report/c.py",
        "differs: spm_report/a.py",
        "differs: report.ini",
        "missing in build copy: tools/license_tool.py",
        "missing in build copy: tools/make_license.py",
    ]
