# Mail's controls

Every control of the Mail panel: where it is, what it should do, how it was checked, and the result. Each was clicked
(or pressed) in a real browser on a scratch platform with the sample provider (two accounts, work and personal), and
each is covered by at least one browser test, run in Chromium, Firefox and WebKit (`e2e/`; the spec named under "How").
What a control does to the backend's state (the mailbox, the settings) is checked from the panel's own routes in the
same test; what agents are told is checked in the Python tests (`tests/`). The AI's buttons were also tried once with
Mail's own agent really running (Claude Code, context model `claude-code/sonnet`, on a scratch home): see the end.

Specs: **acc** `accounts.spec.ts` · **list** `controls-list.spec.ts` · **thr** `controls-thread.spec.ts` · **cmp**
`controls-compose.spec.ts` · **set** `controls-settings.spec.ts` · **setup** `setup.spec.ts` (Mail on Google, no
account) · **mail** `mail.spec.ts` · **cnt** `counts.spec.ts`. The numbers themselves, on a mailbox bigger than what
Mail keeps: Python, `test_counts.py`.

Results: **works** (as it should, nothing changed); **fixed** (it was broken: what was wrong is said); **new** (added
with several accounts, or to fix a control that couldn't work).

## The bar

| Control | What it should do | How | Result |
|---|---|---|---|
| Folders button (☰) | Show or hide the folders; aria-expanded says which | list | works |
| Split tabs (Important, Other, News, Notifications, one's own) | Open that split; its unread/total ("3/25") over the whole inbox, said in words to screen readers | list, mail, cnt | works; new: unread/total (it was the total of the threads Mail kept) |
| "+" after the splits | Settings, at Splits, the name field focused | list | works |
| Search button | Open the search field | set | works |
| Ask AI button (Galaxia's mark) | Open or close Ask AI (aria-pressed); hidden when Ask AI is off | set | fixed: it stayed when Ask AI was off and only said so in a toast |
| Settings button | Open or close Settings | set, acc | works |

## Folders and accounts

| Control | What it should do | How | Result |
|---|---|---|---|
| Compose | A new message | list (key C), acc | works |
| All inboxes (with two accounts or more) | Every account's mail together, each row with its account's dot | acc | new |
| An account (its colour dot, its unread count) | Only that account's mail, splits and counts | acc | new |
| Inbox, Starred, Snoozed, Reminders, Sent, Drafts, Scheduled, Done, Spam, Trash | Open that folder (of the account in view); Inbox and Spam show their unread, Drafts its drafts, as Gmail counts them; the list's head says how many it has | list, cnt | works; fixed: from Settings or the sign-in screen a folder left the main area blank; new: Gmail's own numbers (Inbox's was the unread Mail kept) |
| A label (under its account) | Its threads; its unread, as Gmail counts it | list, acc, cnt | works (each account's labels listed under it: new; its unread: new) |
| An account's state, when it isn't fine ("Personal: Signed out") | Settings, at Accounts | not in a browser test: the sample's accounts never sign out (the state itself: Python, test_accounts) | new |
| "Done by agents": Undo | Undo what an agent did | Python (undo_agent), mail | works |
| Narrow: a click beside the folders | Close them | list | fixed: they stayed over the list |

## The list

| Control | What it should do | How | Result |
|---|---|---|---|
| A row | Open its thread | mail, thr | works |
| Shift-click / Cmd or Ctrl-click a row | Select a range / one more | list | works |
| A row's box (on hover) | Select it | list | works (keyboard: X) |
| Done (hover) | Archive; Undo in its toast | list | works |
| Mark read / Mark unread (hover) | Read or unread, the thread not opened; the row, its split's count and the Inbox count change at once; Undo in its toast | list | new |
| Move to inbox (hover, in Done) | Back to the inbox | list | works |
| Snooze (hover) | Its picker; the thread leaves until then | list | works |
| Star / Unstar (hover) | Star or unstar | list | works |
| Trash (hover) | To Trash | list | works |
| Restore (hover, in Trash) | Out of Trash, to the inbox | list | new: nothing took a thread out of Trash ("Move to inbox" left it in Trash) |
| Not spam (hover, in Spam) | Out of Spam, to the inbox | list | new: nothing took a thread out of Spam |
| Unsnooze (hover, in Snoozed) | Back to the inbox now | list | new: nothing unsnoozed a thread |
| The end of the inbox or a split: "Show 100 more", or scrolling to it | The next page; past what Mail keeps, older mail fetched from Gmail | cnt, Python (test_counts) | new: a list stopped at 100 |
| An agent's new message, in Drafts | Open it to send, edit or discard | thr | fixed: mouse only; now Enter too |
| A message of one's own drafts | Open it in the compose box | cmp | fixed: a new message's draft opened as an empty thread |
| Scheduled: Edit | Take it back into a compose box | cmp | works |
| Selection bar: Done, Snooze, Label, Read / unread, Trash, Clear | On every selected thread | list | works |
| Undo, in the toast | Undo the last action | list, mail | fixed: pressed at once, it undid the action before |

## An open thread

| Control | What it should do | How | Result |
|---|---|---|---|
| Back | The list | thr | works |
| Done / Move to inbox | Archive (the next thread opened) / back to the inbox | thr | works |
| Restore / Not spam / Unsnooze (in Trash, Spam, Snoozed) | As in the list | list (keys), thr | new |
| Snooze | Its picker | thr | works |
| Star / Unstar (aria-pressed) | Star or unstar | thr | works |
| Label | Its picker: put a label on, or take it off | thr | works |
| Move | Its picker: to a label, out of the inbox | thr | works |
| Mark unread | Unread, back to the list | thr | works |
| Trash | To Trash | thr | works |
| An earlier message's head | Show or fold it | thr | fixed: mouse only; now a button (Enter, Space), and kept as left when the thread is drawn again |
| ••• (quoted text) | Show or hide it | thr | works |
| Show images / Always from <sender> | Pictures once / always from them | thr, mail | works |
| An attachment's preview | The viewer (picture or PDF) | thr | works |
| The viewer's Close, and Esc | Close it (only it) | thr | fixed: its Close lay under the page's own buttons and couldn't be clicked |
| Download (attachment, viewer) | The file | thr | works |
| AI summary (Galaxia's mark) | Shown when the AI said one | thr, real agent | works |
| Suggested replies (Galaxia's mark) | A reply with that text | thr, real agent | works |
| Reply box | An inline reply | thr | works |
| An agent's draft: Send | Sent; the agent told | mail, Python | works |
| An agent's draft: Edit / Discard | Open it / discard it; the agent told | thr, Python | works |
| Sender: a recent thread | Open it | thr | works |
| Sender: All mail with them / Write to them / Mark as VIP, Remove from VIPs | A search / a new message to them / VIP on or off | thr | works |

## Compose

| Control | What it should do | How | Result |
|---|---|---|---|
| From (with two addresses or more) | The account and address it goes from; a reply's from the thread's account and the address it came to; a new message's from the account in view, else the default | acc | new |
| To, Cc, Bcc (suggestions, Enter, Tab, comma, paste of a list) | Recipients | cmp, mail | fixed: a suggestion arriving late took the focus back, so what was typed next went into To; an address typed and Send pressed at once was left out ("Add someone to send it to") |
| A recipient's x, Backspace | Take one off | cmp | works |
| Cc Bcc | Show Cc and Bcc | cmp | works |
| Subject | The subject | cmp | works |
| Bold, Italic (and their keys), Link, Bulleted list, Numbered list | Format | cmp | works |
| Send (and Cmd/Ctrl+Enter) | Send (held for undo, or later) | cmp, mail | works |
| Undo in "Sending in Ns" | Take it back into the box | mail | works |
| Send later, and "Send now instead" | Pick a time / go back to now | cmp | works |
| Remind me if no reply | Pick or type days | cmp | fixed: what was typed was ignored, Enter always chose 1 day |
| Attach, and a file's x | Add / take off a file | cmp | works |
| Write with AI (Galaxia's mark; Cmd/Ctrl+J) | The AI row; asked, the AI's text in the box | cmp, real agent | works; fixed: the AI's text was lost when the thread was drawn again meanwhile (the inline reply closed) |
| Shorter, Friendlier, More formal, Fix grammar | The AI rewrites it | cmp, real agent | works |
| Cancel (while the AI writes) | Stop waiting; the box as it was | cmp | works |
| Discard draft | Discard it (from Gmail's Drafts too) | cmp, thr | works |
| Close (x), and Esc from any field | Close it, the draft kept | cmp | fixed: Esc in To, Cc, Bcc or Subject did nothing; an inline reply had no Close |
| R, A, F (in a thread) | Reply, reply all, forward | thr | fixed: pressed before the thread had loaded, a reply had no recipients |

## Pickers

| Control | What it should do | How | Result |
|---|---|---|---|
| Snooze: a time in words, 1-4, Up/Down, Enter, Esc | Snooze until then | mail, list, thr | works |
| Label / Move: filter, Create "…", Inbox, Up/Down, Enter, Esc | As named | list, thr | works (a label is applied by its name, so it works across accounts: new) |
| Link: Enter, Esc | Add the link | cmp | works |

## Search, the palette, Ask AI

| Control | What it should do | How | Result |
|---|---|---|---|
| Search field: Enter, Esc, Down | Search / back / to the list | set, mail | works |
| A recent search | Run it again | set | works |
| Palette (Cmd/Ctrl+K): Up/Down, Enter, a click, Esc, Cmd/Ctrl+K, a click beside it | Run / close | set | works |
| Every command it lists (each run once) | As named | set | works; new: Switch to All inboxes / <account> (with their keys), Restore from Trash, Not spam, Unsnooze, Add an account; Ask AI offered only when it is on |
| "Ask AI: …" (Galaxia's mark) | Ask it | set | works |
| Ask AI: its field (Enter, Esc), its suggestions, a source, Close | Ask / close / open the thread | set, mail, real agent | works |

## Settings

| Control | What it should do | How | Result |
|---|---|---|---|
| Accounts: an account's name | Its name in the folders and lists | acc | new |
| Accounts: its colour (8 swatches) | Its dot everywhere | acc | new |
| Accounts: its signature | Added to what is sent from it | acc | new (was one signature for all) |
| Accounts: Make default | New messages from it | acc | new |
| Accounts: Remove (asked first: Remove, Cancel) | Forget its mail here and stop using its sign-in; the confirm says whether Calendar still uses it, or that it is turned off | acc, Python (test_shared_signin) | new (the old "Disconnect"; removing the last one signs out of Mail) |
| Accounts: Connect <address> (an account Calendar signed in without Mail's access) | Google's consent page for it | Python (test_shared_signin) | new |
| Accounts: Sign in again (an account signed out) | Google's sign-in for it | Python (test_accounts) | new |
| Accounts: Add an account / Add a sample account | Google's sign-in (the client kept) / a made-up account | acc, setup | new |
| Splits: name, takes mail by, which mail, Add; Remove | A split of one's own | set | works |
| AI: Sort, Summaries, Instant replies, Write with AI, Ask AI, Follow-up drafts | On or off, kept; off: its results and buttons gone | set, cmp | works |
| AI: Also sort older mail (Off, Last week, Last 2 weeks, Last month, Everything in the inbox) | The AI sorts new mail only; this sorts that period of the inbox too, in the background, after new mail. Under it: one AI request per 25 conversations, and how far it is ("Sorting older mail: 75 of 400 · about 13 AI requests to go"). Off stops it | set, Python (test_older) | new |
| Summaries in the list | On or off | set | works |
| Undo send, Tell agents about new mail, Pictures | Kept | set | works |
| Notifications | On or off | set | works |
| VIPs: add (Enter), a VIP's x | Add / remove | set | works |
| Back, Esc | Leave Settings | set | works |

## Sign-in (Mail on Google, no account)

With no account, the panel shows only what can work: the folders' button, Settings and this screen (fixed: the split
tabs, the folders, Compose, Search and Ask AI were there, empty, and took the screen away). The screen is shared with
Calendar (`panel/google-setup.js`); what it shows depends on what is there.

| Control | What it should do | How | Result |
|---|---|---|---|
| Set it up for me (no client found) | Mail's agent asked to make the client in the Browser; the steps shown, the first one going | setup, Python (test_shared_signin, test_google_home) | new |
| The steps (Browser ready … Save the client) | Each marked done, going, your turn, or failed, as the agent reports them (mail_setup) | setup | new |
| "Your turn in the Browser: log in to Google." / "… tick “I agree”, then Continue and Create." | Said while the agent waits for the user | setup | new |
| "Using <account> in the Browser." | The Google account the console uses | setup | new |
| Your Google addresses, Send (Enter) (publishing refused) | Checked; sent to the agent as test users | setup, Python | new |
| Client ready (the downloaded client picked up) | "✓ Client ready", then Sign in with Google; the Browser's copy deleted | setup, Python | new |
| Cancel | The agent stopped (its turn interrupted, its reports answered "cancelled"); "Cancelled" said | setup, Python | new |
| No Browser in this task | Said, with Try again and Do it yourself | setup | new |
| Try again | Set it up for me again | setup | new |
| Do it yourself | The progress put away; "Use another client" opened | setup | new |
| Use it (a client found in the downloads: "Use the Google client in Downloads/<name>?") | Kept as the shared client, Google's sign-in opened with it; the user's Downloads file left as it was | setup, Python | new |
| Sign in with Google (the shared client kept) | Google's consent page in a tab, asking for Mail's and Calendar's scopes; "Waiting for Google" said | setup, Python | new (was: paste the JSON every time) |
| Connect <address> (an account Calendar signed in without Mail's access) | Google's consent page for it (its address offered first), asking for both apps' scopes | setup, Python | new |
| Use another client (folded) | The console's steps and the JSON box | setup | new (the JSON box moved here) |
| The console's links (Make a project, Gmail API, Consent screen, Create client) | Open in a tab of their own | setup | works |
| The client JSON (pasted, or a file dropped) | Checked: a Desktop app client | setup | works |
| Sign in with this client | Kept as the shared client; Google's consent page in a tab | setup, Python | works (was "Sign in with Google") |
| Use a different OAuth client (adding an account) | The JSON box | not in a browser test: it needs a Google account signed in | new |
| Back (adding an account) | Settings | not in a browser test: as above | new |
| A notification "Mail: sign in again" (a sign-in lapsed) | Opens the panel at that account's "Sign in again" | Python (the notification and its `where`); the panel's opening: not in a browser test | new |

## Keys (focus not in a text field; a focused button keeps Tab, Enter and Space)

| Key | What it should do | How | Result |
|---|---|---|---|
| J K (Down Up), Enter, O, Esc | Move, open, back (in a thread: the next one) | list, mail | works |
| E, Shift+E, #, !, S, U, Shift+U, H, Shift+H, L, V, X, Z | Done, inbox, trash (restore in Trash), spam (not spam in Spam), star, read/unread, snooze, unsnooze, label, move, select, undo | list | works; new: # and ! undo themselves in Trash and Spam, Shift+H |
| G then I S T D E H ! | Inbox, Starred, Sent, Drafts, Done, Snoozed, Spam | list | works |
| Tab, Shift+Tab | Next / previous split (from the list; from a folder, the first or the last split); from a focused button, focus moves on | list, mail | fixed: from a folder, Shift+Tab went to the last split but one; Tab and Enter were taken from focused buttons, so the keyboard couldn't move between them or press them (WebKit, as Safari, moves Tab to text fields only unless Full Keyboard Access is on) |
| / C ? [ | Search, compose, Ask AI, folders | list | works |
| Ctrl+1…9, Ctrl+0 | An account, All inboxes | acc | new |
| Cmd/Ctrl+K, Cmd/Ctrl+Enter, Cmd/Ctrl+J, Cmd/Ctrl+B I U | Palette, send, Write with AI, format | set, cmp | works |

## The rest

| Control | What it should do | How | Result |
|---|---|---|---|
| Minimized Mail (its small form: unread in Important, who wrote) | Pressed (or Enter): whole again | set | fixed: it couldn't be pressed |
| A notification clicked / an ag://mail link clicked in Chat | The thread (or search) opened | Python (what is sent); not in a browser test | works by its code; not driven from the platform in a test |
| Toasts: Open (an agent's draft) | Open its thread | thr | works |

## With Mail's own agent really running

One run of each AI feature, on a scratch home with the agent started on demand (not held):

- **Sorting new mail:** 27 threads from both accounts in two batches (25, then 2 three minutes later), each marked
  with its account; the first came back in 39 s. Summaries, marks and splits in the list; nothing left "working".
- **Instant reply:** a suggested reply put its text in the reply.
- **Write with AI** and each quick change: back in 3-4 s each (Fix grammar returned the text unchanged: nothing to
  fix). The first try showed a bug: the AI's text never reached the box, because the thread was drawn again (the
  sorting's answer) and that closed the reply being written. Fixed, and tried again.
- **Ask AI:** "When is my flight to Denver, and where am I staying?" answered in 34 s, with its two threads as sources.
- **Follow-up draft:** a "remind me" due, the agent drafted a follow-up in the thread, from the thread's account,
  72 s after sending.

Nothing was left "working" after any of them.
