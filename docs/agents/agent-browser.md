# Giving the agent a browser

This is how you drive a page in the app, and ask it questions.

It uses [agent-browser](https://github.com/vercel-labs/agent-browser), a CLI
built for exactly this: one command per action, an answer on stdout.

## Once, per machine

```bash
npm install -g agent-browser
agent-browser install
```

The agent workflows install it before the agent starts.

## Starting the app

```bash
python tools/dev_server.py &
```

It is the app the tests use (`tests/live_app.py` `LiveApp`): the real web server
over the Client's recorded Database export, the licence check open. The line that
starts with `http://` is the address; the port changes on every start. Wait for it
with `until curl -s --noproxy '*' "$URL" >/dev/null; do sleep 1; done` rather than
a fixed sleep. Stop it with `kill %1` when you are done.

## Signing in

Every page past the login needs an account. The dev server makes two, both with
the password `PASSWORD` in `tests/live_app.py`:

| Account | Role     |
| ------- | -------- |
| `admin` | Admin    |
| `op`    | Operator |

```bash
agent-browser open "$URL/"
agent-browser fill 'input[name=user]' admin
agent-browser fill 'input[name=password]' "$PASSWORD"
agent-browser press Enter
```

## Asking your own question

A screenshot is pixels. To verify a fix you need a yes or a no, so read the
page:

```bash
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

The commands worth knowing: `open`, `click`, `fill`, `press`,
`find <role|text|label|placeholder> …`, `wait`, `get text|html|attr|count|url`,
`is visible|enabled|checked`, `eval`, `snapshot` (the accessibility tree, with
refs), `screenshot`, `console`, `errors`, `close`. `agent-browser --help` has
the rest.

**Ask the page, do not ask the person.** A change you have not looked at is a
change you are reporting on trust.

Screenshots are PR evidence: a before and an after for a change that shows in
the UI.

## Two things that will bite you

**The preview answers late.** Ticking a machine or changing a date asks the
server for a new preview, and the answer can land after your next command.
Wait for the page to show what you expect (`agent-browser wait`), never a fixed
time.

**Chinese text needs a Chinese font.** On a Linux machine without one, Chrome
draws boxes instead of characters. `scripts/agent-setup.sh` installs one in the
agent workflows.
