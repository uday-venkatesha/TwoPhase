"""Produce bounded plain text without model-provided links, images or active markup."""

import html
import re
import unicodedata
from html.parser import HTMLParser


class PlainText(HTMLParser):
    """Discard tags and active content while retaining ordinary visible text."""

    def __init__(self) -> None:
        """Track script/style suppression without executing or fetching anything."""
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Hide active elements and separate visible block elements."""
        if tag in ("script", "style", "iframe", "object"):
            self.hidden += 1
        elif tag in ("br", "p", "div", "li") and not self.hidden:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        """End suppression only when an active element closes."""
        if tag in ("script", "style", "iframe", "object") and self.hidden:
            self.hidden -= 1

    def handle_data(self, data: str) -> None:
        """Keep only visible character data."""
        if not self.hidden:
            self.parts.append(data)


def sanitize_reply(value: str) -> str:
    """Strip markup and URL-shaped text; this is output handling, not an injection detector."""
    text = unicodedata.normalize("NFKC", value[:16000])
    for _ in range(3):
        text = html.unescape(text)
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf"))
    text = re.sub(r"!?\[([^\]\n]*)\]\([^\)\n]*\)", r"\1", text)
    parser = PlainText()
    parser.feed(text)
    parser.close()
    text = "".join(parser.parts)
    text = re.sub(r"<[^>]*(?:>|$)", "", text)
    text = re.sub(r"(?i)\b[a-z][a-z0-9+.-]*://[^\s]+|\b(?:mailto|data|javascript):[^\s]+", "", text)
    text = re.sub(r"(?i)(?:[\w.+-]+@)?(?:[a-z0-9-]+\.)+[a-z]{2,63}(?:[/?:#][^\s]*)?", "", text)
    text = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", text)
    text = text.replace("`", "").replace("**", "").replace("__", "")
    return (
        re.sub(r"[ \t]+", " ", text).strip()[:2000]
        or "Please contact support for help with this request."
    )
