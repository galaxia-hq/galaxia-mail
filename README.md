# Mail

Your Gmail beside your agents, used in the style of Superhuman: a split inbox, keyboard-first, with AI done by the
app's own agent. Every agent of its group can read, search, label and draft mail. Only you send it.

An app of [Galaxia](https://github.com/galaxia-hq/Galaxia) (`app.toml`: what it is, its tools, what it may do). Its
backend is the Python package `galaxia_mail` (`python -m galaxia_mail.backend`), its panel `panel/` (plain
JavaScript, HTML and CSS).

## What it does

- **Several accounts:** any number of Gmail accounts, each signed in with the same OAuth client. "All inboxes" shows
  them together, each thread with its account's colour; or one account at a time (`Ctrl+1`…`9`, `Ctrl+0` for All
  inboxes). Each account syncs and reconnects on its own and has its own name, colour, signature and labels. Compose has
  a From picker: a reply goes from the account (and the address) the mail came to, a new message from the account in
  view or the default one.
- **Split inbox:** Important, Other, News and Notifications, plus splits of your own (by sender, domain or a Gmail
  search). The AI sorts new mail into them: mail that arrives after an account is connected. To have it sort what was
  already there, Settings → AI → "Also sort older mail" (the last week, 2 weeks, month, or the whole inbox; one AI
  request per 25 conversations, in the background, after new mail). Mail the AI hasn't sorted, or all of it with AI
  sorting off, goes where Gmail's categories put it. Each tab shows its unread and its total conversations, `3/25`,
  over your whole inbox, not only the mail Mail keeps. Folders and your Gmail labels are on the left, with Gmail's own
  unread counts.
- **Long lists:** the inbox and each split load the next page as you scroll; older mail is fetched from Gmail as you
  reach it.
- **Keys:** `j`/`k` move, `Enter` opens, `Esc` goes back, `e` done, `Shift+E` not done, `h` snooze, `s` star, `u`
  unread, `l` label, `v` move, `#` trash, `z` undo, `/` search, `c` compose, `r` reply, `a` reply all, `f` forward, `x`
  select, `Tab` next split, `?` Ask AI, `⌘K` every command. Hovering a row shows its quick buttons: done, read or
  unread, snooze, star, trash.
- **Threads:** earlier messages folded, quoted text folded, attachments with image and PDF previews. HTML mail is shown
  in a sandboxed frame with no scripts, and pictures from the web stay hidden until you show them (once, or always for
  that sender). It sits on the panel's own background in your theme, not on a white card: an email's own white or
  light grey page lets the panel's show through, and in the dark theme its other light colours are darkened and any text
  too faint to read is made light; its own coloured bands and pictures stay as they are. The sender's details and your recent threads with them are beside the thread.
- **Sending:** contact autocomplete, simple formatting, a signature, drafts kept in Gmail's Drafts, undo send (10 s by
  default), send later, and "remind me if no one replies".
- **Snooze:** Gmail has none, so Mail archives the thread and puts it back in your inbox at the time you pick ("later
  today", "next week", or a time in words such as "friday 3pm").
- **AI, by Mail's own agent** (named "Mail", made with Mail as it opens): a one-line summary of each thread, marks (Needs reply, Waiting, Meeting, FYI), 2-3
  suggested replies, Write with AI (`⌘J` in a message: say what to write, then Shorter, Friendlier, More formal or Fix
  grammar), Ask AI about your inbox, and follow-up drafts when no one replied. Each feature can be turned off in
  Settings.
- **Sorting and follow-ups run as jobs:** new threads are sorted in batches, a few minutes apart, each batch on a new
  agent of Mail's own ("Mail · sorting") that closes once it's done; a follow-up draft the same way ("Mail ·
  follow-up"). So they never wait behind what you're asking Mail's agent, nor fill its context. A batch it left
  unsorted is asked again at once. On a Galaxia older than its apps protocol 1.19 they go to Mail's agent, as
  before.

## Agents

Any agent working with Mail gets `mail_read`, `mail_search`, `mail_draft` and `mail_label`. They cover every account
unless an agent names one (`account`, an address), and say which account each thread is in. A draft waits in the panel
and in Gmail's Drafts until you send, edit or discard it, and the agent is told which. What an agent labels, archives
or snoozes is shown in the panel, where you can undo it. When you open a thread, the agents are told, so "this email"
means it. New mail can be told to them as it arrives (Settings: important only, all, or none).

## Connect Gmail

Mail signs in to Google with an OAuth client of your own, so your mail goes from Google to your computer and nowhere
else. Mail and Calendar share the client and the sign-in: you set it up once, and an account you connect in one app
connects in the other. What you do yourself is only what Google needs a person for: log in to Google, tick Google's
"I agree" box, and click Allow.

The setup screen first uses what is there:

- **A client both apps share already:** "Sign in with Google".
- **A Google client file in your downloads** (Google names it `client_secret_….json`; any name works, as long as it
  is a Desktop app client): "Use it" keeps it and opens Google's sign-in. Mail looks in the Galaxia Browser's
  downloads and in `~/Downloads`, reading only small `.json` files there. It deletes the Browser's copy once it is
  kept, and never changes anything in your own Downloads.
- **Otherwise, "Set it up for me":** Mail's agent makes the client in the Galaxia Browser of its task. It creates a
  new Google Cloud project, turns on the Gmail and Calendar APIs, sets up the consent screen and publishes it, then
  creates a Desktop app client and downloads it. The screen shows each step, and says when it's your turn: log in to
  Google, then tick "I agree". If Google won't publish the app, the screen asks for your addresses to add as test
  users. Mail takes the downloaded client by itself. The agent never types a password, never ticks Google's box, and
  never reads the client's secret. Cancel stops it. If the task has no Browser, the screen asks you to add one.
- **"Use another client"** (folded): the console's steps by hand, and a box to paste the client's JSON or drop its
  file.

An account signed in from Calendar shows up in Mail by itself. One Calendar signed in before Mail asked for Gmail
shows as "Connect <address>": one click, and Google adds Mail's access. To add another account, open Settings →
Accounts → Add an account.

**Where it's kept:** the shared sign-in is in the Galaxia home, in `google/`, a folder readable by you only:

- `client.json`: the client.
- `apps.json`: each app's scopes.
- `accounts/<address>.json`: one per account, with its refresh token, the scopes Google granted, and the apps using
  it.

Each sign-in asks for every app's scopes; Mail's are `gmail.modify`, `gmail.compose` and `gmail.send`. Each app
refreshes its own access tokens, in memory.

**Removing an account** deletes what Mail keeps of its mail. Its Google sign-in is turned off (revoked) only when no
other app uses it, and the client is deleted with the last account. Mail never takes an account you removed back by
itself.

**A sign-in that lapses** (revoked, or expired) is notified once; the notification opens "Sign in again".

**Moving in:** a Mail that kept its own sign-in (`credentials.json` in its data folder) moves it into the shared
folder on its first start, and keeps the old file as `credentials.moved.json`.

### What Mail asks of Gmail

Mail keeps a copy of your newest mail (the 100 newest inbox conversations, and 30 each of Sent, Starred and Drafts,
when an account is first synced), then only what changes. Its numbers are your whole mailbox's, not that copy's:

- **Inbox, Starred, Sent, Drafts, Spam, Trash and your labels:** Gmail's own numbers (`labels.get`, one call per
  label), asked again for the labels a sync saw change, and for all of them every 30 minutes.
- **Splits:** every conversation in your inbox listed by id, never read: the inbox, its unread, Gmail's categories and
  each split of your own (`threads.list`, 500 ids a call). For an inbox of 5,000 that's about 25 calls, once. It's done
  again only when the inbox stops adding up to Gmail's numbers, at most every 10 minutes.
- **Every 30 seconds:** one `history.list` call; when something changed, each changed conversation and the numbers of
  the labels it touched.
- **Scrolling past the copy:** up to 100 older conversations fetched per page, 6 at a time.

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

The Python tests run against a fake Google of their own (`tests/fake_google.py`, any number of users): they never
reach Google. The browser tests run two platforms: one on the sample mailboxes (two accounts), and one on Google with
no account, for the sign-in screen (any Google page the browser would open there is answered by the test). Every control
of the panel, where it is, what it does and which test covers it: `CONTROLS.md`.

## CI

`.github/workflows/tests.yml` runs all of these on each pull request and push to `main`. Galaxia's repository is
private, so CI checks it out with a deploy key: add a read-only deploy key to galaxia-hq/Galaxia, and its private key
here as the Actions secret `GALAXIA_DEPLOY_KEY`. With the secret missing, a run says so in a notice and runs no tests.
When the browser tests fail, the run keeps their traces and HTML report for 14 days as its artifact `playwright`:
`gh run download <run id> -R galaxia-hq/galaxia-mail -n playwright`, then `pnpm exec playwright show-trace
test-results/<test>/trace.zip` or `pnpm exec playwright show-report playwright-report`.
