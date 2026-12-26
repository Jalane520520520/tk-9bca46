# Changelog

Every change to the app (`spm_report/`, `ci/app/`, `ci/installer/`) raises the
version in `spm_report/_version.py` (semantic versioning) and adds one entry
here: PATCH for a fix, MINOR for a new feature, MAJOR for a change that breaks
compatibility (settings file, database schema, licence format).
`scripts/check_version_raise.py` (in `scripts/check-commit.sh`, so in CI) fails
an app change without both. After the merge,
`bash scripts/tag-release.sh origin/<base branch>` tags the version on the
pull requests' base branch as `vX.Y.Z`.

## 1.15.0

Everything that reached the base branch after 1.14.0 (the app changes of
pull requests 24 to 91). New features, so MINOR.

Added

- After 5 wrong passwords in a row an account waits 5 minutes, on the login
  page and in the Admin's password dialog (ticket 73).
- A new password follows the classic rule (at least 8 characters, an
  uppercase letter, a lowercase letter, a number and a symbol); a checklist
  under every new-password box turns each rule green as it is met (issue 41).
- LR and HR, and handheld dBm/dBc readings, are read from the Database.
- The clock turned back is noticed even offline (ticket 59).

Fixed

- A password reset ends every login of that account, also a reset by
  certificate or a rename (ticket 74).
- A reset certificate resets the Admin password once only, even when sent
  twice at the same moment; a certificate that cannot reset says why and
  shows the machine code (ticket 82).
- An Operator sees a machine's picture only from the Database the Admin chose
  for them (ticket 80).
- A server, database or driver name with `;` or `}` stays one value in the
  connection text and cannot add settings (ticket 77).
- A request body over its size is refused before it is read (ticket 78).
- An unknown account name takes as long to refuse as a real one (ticket 79).
- A Report link opens only for the account that made it, also after a
  restart.
- Wrong entries are shown at their box when they happen; an older preview
  answering late no longer overwrites the newest choices; a damaged photo's
  reason names the device.
- Client messages in formal wording, matching the app's existing words.
- Code clean-ups with no visible change: typed failures instead of blind
  catches, one clock, logging through Python's logging.

## 1.14.0

The version on 12-07, first in git at commit dabb3b6 (tagged `v1.14.0` by
`bash scripts/tag-release.sh dabb3b6`).
