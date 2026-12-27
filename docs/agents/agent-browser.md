# Giving the agent a browser

This is how you drive a page in the app, and ask it questions.

It uses [agent-browser](https://github.com/vercel-labs/agent-browser), a CLI
built for exactly this — one command per action, an answer on stdout.

## Once, per machine

```bash
npm install -g agent-browser
agent-browser install
```

## Asking your own question

Start the app with `python tools/dev_server.py &` first. It prints the
address on a line that starts with `http://`; the port changes on every start,
so the examples below use `$URL` for it. Wait for it with
`until curl -s --noproxy '*' "$URL" >/dev/null; do sleep 1; done` rather than a
fixed sleep.

A screenshot is pixels. To verify a fix you need a yes or a no, so read the
DOM:

```bash
agent-browser open "$URL/"
agent-browser fill 'input[name=user]' admin
agent-browser fill 'input[name=password]' "$PASSWORD"
agent-browser press Enter

# Where did the login land?
agent-browser get url

# How many machines can be ticked?
agent-browser get count 'input[name=machine]'

# What does the preview say?
agent-browser get text '#preview'

# Did anything break?
agent-browser errors
agent-browser console
```

The commands worth knowing: `open`, `click`, `fill`,
`find <role|text|label|placeholder> …`, `wait`, `get text|html|attr|count|url`,
`is visible|enabled|checked`, `eval`, `snapshot` (the accessibility tree, with
refs), `screenshot`, `console`, `errors`, `close`. `agent-browser --help` has
the rest.

**Ask the page, do not ask the person.** A change you have not looked at is a
change you are reporting on trust.

Screenshots are PR evidence: a before and an after for a change that shows in
the UI.

## Signing in

Every page past the login needs an account. Sign in on the login page, as
above. `tools/dev_server.py` over the recorded Database export gives these
accounts, both with the password `PASSWORD` in `tests/live_app.py`:

| Account | Who      |
| ------- | -------- |
| `admin` | Admin    |
| `op`    | Operator |

`tests/live_app.py` has the rest.

## Two things that will bite you

**The preview answers late.** Ticking a machine or changing a date asks the
server for a new preview, and the answer can land after your next command.
Poll for the change and read again, rather than waiting a fixed time.

**Chinese text needs a Chinese font.** On a Linux machine without one, Chrome
draws boxes instead of characters. `scripts/agent-setup.sh` installs one in the
agent workflows.
