"""Mail's HTML, made safe to show: what a message's HTML keeps before the panel draws it in a sandboxed frame (srcdoc,
no scripts, a strict CSP). The frame's sandbox and CSP are what keep it safe; this is a second line: scripts, frames,
forms' actions, event handlers, `javascript:` links, <meta>, <base> and <link> taken out -- and whether it loads
pictures from the net (remote images), which the panel blocks until the user says "Show images"."""

import html
import re
from html.parser import HTMLParser
from typing import List, Tuple

DROP_WITH_CONTENT = {"script", "noscript", "iframe", "frame", "frameset", "object", "embed", "applet", "title",
                     "template", "svg", "math", "audio", "video", "canvas"}
DROP_TAG = {"meta", "base", "link", "form", "input", "button", "select", "option", "textarea", "html", "head", "body",
            "source", "track", "param", "portal"}
VOID = {"area", "br", "col", "hr", "img", "wbr"}
URL_ATTRS = {"href", "src", "background", "poster", "cite", "action", "formaction", "xlink:href", "srcset"}
REMOTE = re.compile(r"""url\(\s*['"]?\s*(https?:)?//""", re.I)
BAD_URL = re.compile(r"^\s*(javascript|vbscript|data(?!:image/(png|gif|jpe?g|webp);))", re.I)


class _Cleaner(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.out: List[str] = []
        self.skip = 0
        self.remote = False

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in DROP_WITH_CONTENT:
            if tag not in VOID:
                self.skip += 1
            return
        if self.skip or tag in DROP_TAG:
            return
        kept = []
        for k, v in attrs:
            k = k.lower()
            v = v or ""
            if k.startswith("on") or k in ("srcdoc", "formaction", "action", "http-equiv", "ping"):
                continue
            if k in URL_ATTRS:
                if BAD_URL.match(v):
                    continue
                if k in ("src", "background", "srcset", "poster") and re.match(r"^\s*(https?:)?//", v, re.I):
                    self.remote = True
            if k == "style" and REMOTE.search(v):
                self.remote = True
            kept.append(f' {k}="{html.escape(v, quote=True)}"')
        if tag == "a":
            kept.append(' rel="noopener noreferrer"')
        self.out.append(f"<{tag}{''.join(kept)}>")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in DROP_WITH_CONTENT:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip or tag in DROP_TAG or tag in VOID:
            return
        self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)

    def handle_entityref(self, name):
        if not self.skip:
            self.out.append(f"&{name};")

    def handle_charref(self, name):
        if not self.skip:
            self.out.append(f"&#{name};")

    def handle_comment(self, data):
        pass

    def handle_decl(self, decl):
        pass

    def unknown_decl(self, data):
        pass


def clean(source: str) -> Tuple[str, bool]:
    """(the HTML made safe, whether it loads pictures from the net)."""
    c = _Cleaner()
    try:
        c.feed(source or "")
        c.close()
    except Exception:          # (html.parser is forgiving; anything it chokes on is dropped, not shown raw)
        return html.escape(source or ""), False
    out = "".join(c.out)
    styles = re.findall(r"(?is)<style\b[^>]*>(.*?)</style>", out)
    remote = c.remote or any(REMOTE.search(s) for s in styles)
    out = re.sub(r"(?i)@import[^;]*;", "", out)
    return out, remote
