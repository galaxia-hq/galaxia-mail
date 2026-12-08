# Mail

Your Gmail beside your agents, used in the style of Superhuman: a split inbox, keyboard-first, with AI done by the
app's own agent. Agents attached to Mail can read, search, label and draft mail. Only you send it.

An app of [Galaxia](https://github.com/galaxia-hq/Galaxia) (`app.toml`: what it is, its tools, what it may do). Its
backend is the Python package `galaxia_mail` (`python -m galaxia_mail.backend`), its panel `panel/` (plain
JavaScript, HTML and CSS).

## What it does

- **Split inbox:** Important, Other, News and Notifications, plus splits of your own (by sender, domain or a Gmail
  search). The AI sorts new mail into them; with AI sorting off, Gmail's categories decide. Folders and your Gmail
  labels are on the left.
- **Keys:** `j`/`k` move, `Enter` opens, `Esc` goes back, `e` done, `Shift+E` not done, `h` snooze, `s` star, `u`
  unread, `l` label, `v` move, `#` trash, `z` undo, `/` search, `c` compose, `r` reply, `a` reply all, `f` forward, `x`
  select, `Tab` next split, `?` Ask AI, `⌘K` every command.
- **Threads:** earlier messages folded, quoted text folded, attachments with image and PDF previews. HTML mail is shown
  in a sandboxed frame with no scripts, and pictures from the web stay hidden until you show them (once, or always for
  that sender). The sender's details and your recent threads with them are beside the thread.
- **Sending:** contact autocomplete, simple formatting, a signature, drafts kept in Gmail's Drafts, undo send (10 s by
  default), send later, and "remind me if no one replies".
- **Snooze:** Gmail has none, so Mail archives the thread and puts it back in your inbox at the time you pick ("later
  today", "next week", or a time in words such as "friday 3pm").
- **AI, by Mail's own agent:** a one-line summary of each thread, marks (Needs reply, Waiting, Meeting, FYI), 2-3
  suggested replies, Write with AI (`⌘J` in a message: say what to write, then Shorter, Friendlier, More formal or Fix
  grammar), Ask AI about your inbox, and follow-up drafts when no one replied. New threads are sent to the agent in
  batches, a few minutes apart. Each feature can be turned off in Settings.

## Agents

Any agent working with Mail gets `mail_read`, `mail_search`, `mail_draft` and `mail_label`. A draft waits in the panel
and in Gmail's Drafts until you send, edit or discard it, and the agent is told which. What an agent labels, archives
or snoozes is shown in the panel, where you can undo it. When you open a thread, the agents are told, so "this email"
means it. New mail can be told to them as it arrives (Settings: important only, all, or none).

## Connect Gmail

Mail uses your own Google Cloud OAuth client, so your mail goes from Google to your computer and nowhere else. The
panel walks you through it:

1. Make a project in the [Google Cloud console](https://console.cloud.google.com/projectcreate).
2. Turn on the [Gmail API](https://console.cloud.google.com/apis/library/gmail.googleapis.com).
3. Set up the consent screen: External; add yourself as a test user, or publish the app for your own use.
4. [Create an OAuth client](https://console.cloud.google.com/auth/clients/create) of type "Desktop app" and download
   its JSON.
5. Paste the JSON into the panel (or drop the file) and click "Sign in with Google".

Mail asks for `gmail.modify`, `gmail.compose` and `gmail.send`. The client and your refresh token are kept in the
app's data folder (`credentials.json`, readable by you only). Disconnect deletes them. The same client works for the
Calendar app.

## Install

From Galaxia's Apps page, or:

```sh
galaxia apps install https://github.com/galaxia-hq/galaxia-mail
```

## Develop

A venv with Galaxia and this app installed (Python 3.11 or newer), and the browser tests' Node packages (Node 22,
pnpm through corepack):

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install "galaxia @ git+https://github.com/galaxia-hq/Galaxia"   # or: pip install -e ../Galaxia
pip install -e .
corepack pnpm install --frozen-lockfile
corepack pnpm exec playwright install chromium firefox webkit
```

To try it without a Google account, run a test platform on the sample mailbox (made-up mail, dated from now):

```sh
GALAXIA_MAIL_PROVIDER=sample GALAXIA_MAIL_AGENT=hold python -m galaxia.testing.serve --app . --port 4741
```

`GALAXIA_MAIL_AGENT=hold` keeps the app's AI requests instead of starting an agent; `off` turns the AI off.

## Test

```sh
python -m unittest discover -s tests                                                  # its Python tests
GALAXIA_MAIL_PROVIDER=sample python -m galaxia_app.conformance --app . -- python -m galaxia_mail.backend
python -m galaxia.testing.lint_panels                                                 # its panel, linted
corepack pnpm e2e                                                                     # its browser tests
```

The Python tests run against a fake Google of their own (`tests/fake_google.py`): they never reach Google.

## CI

`.github/workflows/tests.yml` runs all of these on each pull request and push to `main`. Galaxia's repository is
private, so CI checks it out with a deploy key: add a read-only deploy key to galaxia-hq/Galaxia, and its private key
here as the Actions secret `GALAXIA_DEPLOY_KEY`. With the secret missing, a run says so in a notice and runs no tests.
