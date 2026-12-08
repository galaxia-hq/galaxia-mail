"""A made-up inbox like a real one, for Mail's prompt tests: what the app's agent is sent to sort 25 new threads,
before and after. Every name, address, link and text here is invented (example domains)."""

NBSP = " "
PRE = "͏‌ " * 40            # a marketing preheader's invisible padding

SHOPS = ["Lumen Outfitters", "Pinecone Paper", "Harbor Coffee Co", "Juniper Books", "Atlas Running", "Cobalt Audio",
         "Fernleaf Garden", "Northstar Travel"]
MENU = ["Holiday", "Cards", "Photo Books", "Calendars", "Wall Art", "Gifts", "Sale"]


def tracker(shop: str, n: int) -> str:
    """A tracking redirect as bulk mail has them: a long query of ids, and the real link inside it."""
    slug = shop.lower().replace(" ", "")
    return (f"https://click.{slug}.example/ls/click?upn=u001.{'Zx9Qw' * 12}{n}-2BkLm"
            f"&url=https%3A%2F%2Fwww.{slug}.example%2Fcollections%2Fwinter%3Futm_source%3Demail%26utm_medium%3Dnews"
            f"%26utm_campaign%3Dholiday_{n}%26mc_eid%3D{'a1b2c3d4e5' * 2}")


def marketing(i: int) -> dict:
    shop = SHOPS[i % len(SHOPS)]
    slug = shop.lower().replace(" ", "")
    links = "\n".join(f"[{w}]({tracker(shop, i * 10 + k)})" for k, w in enumerate(["Shop now", "See the lookbook",
                                                                                  "Find a store"]))
    menu = "\n".join(MENU)
    text = (f"{PRE}\nView this email in your browser ( https://view.{slug}.example/v/{'9f8e7d6c5b4a' * 4}?e=abc123 )\n\n"
            f"{menu}\n\n[]({tracker(shop, i)})\n\n"
            f"WINTER IS HERE\n{NBSP}\n{NBSP}{NBSP}\nUp to 40% off everything you need for the cold months: coats, "
            f"boots, blankets and a few things you didn't know you needed. Ends Sunday at midnight.\n\n{links}\n\n"
            f"{NBSP}\n" + "\n".join(f"{x}\n{tracker(shop, 90 + k)}" for k, x in enumerate(["Free shipping over $50",
                                                                                         "Easy returns"])) +
            f"\n\nFollow us\nInstagram\nFacebook\nPinterest\nYouTube\n\n"
            f"You are receiving this email because you signed up at {slug}.example. To stop getting these emails, "
            f"unsubscribe here: https://{slug}.example/unsubscribe?token={'Q2xpY2s' * 6}&list=news. "
            f"{shop}, 1200 Example Ave, Suite 400, Springfield, EX 00000. (c) 2026 {shop}. All rights reserved. "
            f"Prices and availability subject to change. Offer not valid on gift cards. See terms at "
            f"https://{slug}.example/legal/terms-and-conditions-for-promotions?ref=email&id={i}")
    return {"from": {"name": shop, "address": f"hello@{slug}.example"}, "subject": f"{shop}: winter sale, up to 40% off",
            "text": text, "labels": ["INBOX", "UNREAD", "CATEGORY_PROMOTIONS"]}


def notification(i: int) -> dict:
    run = 7000000000 + i
    text = (f"Run failed: tests - widgets (main)\n\nRepository: example-org/widgets\nWorkflow: tests\nDuration: 4m 12s\n"
            f"Commit: 3f9c2a1b7e6d5c4b3a2f1e0d9c8b7a6f5e4d3c2b\n\n"
            f"View workflow run: https://forge.example/example-org/widgets/actions/runs/{run}?check_suite_focus=true\n\n"
            f"Jobs:\n- build (ubuntu-latest): failed\n  https://forge.example/example-org/widgets/actions/runs/{run}/job/"
            f"{run + 5}?pr=0&token=ghs_{'AbCdEf012345' * 3}\n- lint: passed\n\n"
            f"Download the logs: https://artifacts.example.blob.core.windows.net/actionsresults/{'0a1b2c3d' * 4}/logs.zip"
            f"?rsct=application%2Fzip&se=2026-12-08T00%3A00%3A00Z&sig={'Zm9vYmFy' * 5}%3D&sp=r&spr=https&sr=b&st=2026"
            f"-12-07&sv=2024-11-04\n\n{NBSP}\n\nYou are receiving this because you are subscribed to this thread.\n"
            f"Manage your notification settings: https://forge.example/settings/notifications?email_token="
            f"{'TkVXVE9LRU4' * 4}")
    return {"from": {"name": "Forge", "address": "notifications@forge.example"},
            "subject": f"[example-org/widgets] Run failed: tests - main ({run})", "text": text,
            "labels": ["INBOX", "CATEGORY_UPDATES"]}


def digest(i: int) -> dict:
    items = "\n\n".join(f"{n + 1}. A headline about item {n + 1} of issue {i}\nTwo sentences on why it matters, written to "
                        f"be read in under a minute, with a link to the whole story.\n"
                        f"Read more: https://news.example/r/{'c0ffee' * 3}{n}?utm_source=digest&uid={'7' * 20}"
                        for n in range(6))
    text = (f"The Weekly Example, issue {200 + i}\n{NBSP}\nTop\nTech\nScience\nCulture\nJobs\n\n{items}\n\n"
            f"Forwarded this? Subscribe at https://news.example/subscribe. Unsubscribe: "
            f"https://news.example/u?e={'ZW1haWw' * 6}&k={'a9' * 16}")
    return {"from": {"name": "The Weekly Example", "address": "digest@news.example"},
            "subject": f"The Weekly Example #{200 + i}", "text": text, "labels": ["INBOX", "CATEGORY_UPDATES"]}


PEOPLE = [("Rina Okoye", "rina@coastal-labs.example"), ("Tomas Berg", "tomas@coastal-labs.example"),
          ("Hana Sato", "hana@studio-nine.example"), ("Omar Haddad", "omar@fieldnote.example"),
          ("Lena Vogel", "lena@coastal-labs.example"), ("Ivan Petrov", "ivan@orbit-works.example")]


def person(i: int, me: dict) -> list:
    """A conversation: their mail, the user's reply quoting it (the attribution wrapped over two lines, as Gmail
    wraps it), and their answer quoting both."""
    name, addr = PEOPLE[i % len(PEOPLE)]
    first = (f"Hi,\n\nFollowing up on our call about the pilot {i}. Could you send the usage numbers for October and "
             f"November, and tell me whether the 15th still works for the review? I've put the draft plan here: "
             f"https://docs.example.com/document/d/{'1AbCdEfGhIjKlMnOpQrStUvWxYz' * 2}/edit?usp=sharing&resourcekey=x\n\n"
             f"Thanks,\n{name.split()[0]}\n--\n{name} | Coastal Labs\nhttps://coastal-labs.example/team/{name.split()[0].lower()}")
    reply = (f"Thanks {name.split()[0]}, the 15th works. I'll send the numbers by Thursday.\n\n"
             f"On Tue, Dec 1, 2026 at 10:02 AM {name} <\n{addr}> wrote:\n\n" +
             "\n".join("> " + ln for ln in first.split("\n")))
    answer = (f"Great, thank you! See you on the 15th.\n\n{name.split()[0]}\n\n"
              f"On Wed, Dec 2, 2026 at 9:15 AM {me['name']} <{me['address']}>\nwrote:\n\n" +
              "\n".join("> " + ln for ln in reply.split("\n")))
    who = {"name": name, "address": addr}
    return [{"from": who, "subject": f"Pilot {i}: numbers and the review", "text": first,
             "labels": ["INBOX", "IMPORTANT", "CATEGORY_PERSONAL"]},
            {"from": me, "subject": f"Re: Pilot {i}: numbers and the review", "text": reply, "labels": ["SENT"],
             "to": [who]},
            {"from": who, "subject": f"Re: Pilot {i}: numbers and the review", "text": answer,
             "labels": ["INBOX", "IMPORTANT", "UNREAD", "CATEGORY_PERSONAL"]}]


def inbox(me: dict) -> list:
    """25 threads, each a list of messages: 8 marketing, 6 notifications, 5 digests (19 automated) and 6 from
    people."""
    out = [[marketing(i)] for i in range(8)] + [[notification(i)] for i in range(6)] + [[digest(i)] for i in range(5)]
    return out + [person(i, me) for i in range(6)]


def put(sample, me: dict) -> list:
    """The inbox delivered into a sample mailbox -> its thread ids."""
    tids = []
    for msgs in inbox(me):
        tid = ""
        for msg in msgs:
            got = sample.deliver(msg["from"], msg["subject"], msg["text"], labels=msg["labels"], thread_id=tid)
            tid = got["thread_id"]
            if msg.get("to"):
                t = sample.state["threads"][tid]
                t["messages"][-1]["to"] = [dict(p) for p in msg["to"]]
        tids.append(tid)
    return tids
