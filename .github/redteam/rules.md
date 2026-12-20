# Penetration test rules: SPM report app (ticket 60)

## What the app is
A Windows desktop app for a factory. It runs a local web server (Python, folder `spm_report/`) that reads machine vibration data from a SQL Server database and makes PDF and Word reports. Accounts have roles: Admin and Operator. A licence certificate ties the app to one PC.

## The attacker
A hostile person at the factory site: a normal Windows user on the PC, an Operator account, or another PC on the same network.

## Focus areas (attack all six)
1. Licence and certificate checks: copying a certificate between PCs, editing the sealed files, getting past the licence by any route.
2. Logins and roles: an Operator reaching Admin pages or actions, how passwords are stored, the forgot-password page.
3. Report links and downloads: one account reaching another account's file, paths that escape the report folder.
4. The web server: requests from other PCs on the network, forms, uploads (point pictures), very long or odd input.
5. The Database connection: SQL in names, settings or form fields; how the stored database password is kept.
6. Files the app writes (settings, accounts, certificates): what a normal user could read or change.

## Hard limits
- Attack only this code and any copy of the app you start inside the sandbox. No other host.
- Never contact a real factory server, a client PC or any address on the internet except package downloads needed to start the app.
- No real passwords exist here. Make test accounts yourself.

## Evidence wanted for each finding
- The exact request, file change or command that shows the hole.
- What an attacker gains.
- The file and line in `spm_report/` where the hole is.
