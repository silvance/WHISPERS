"""Turn text pulled out of a document into blocks worth translating.

Text extracted from a PDF or a scan is not prose. Each printed line arrives as
a line, so a sentence that wraps arrives in pieces; every page carries its
running header and footer (a classification banner, "Page 3 of 20", the
mailbox an export came from); an exported email starts with a block of From,
Sent, To and Subject lines; and a document can hold two languages, English
commentary around a foreign original. Handed to a translation model as it
comes, that is slow (each line, English included, goes through the model on
its own) and the result is hard to read.

This module puts the structure back, without translating anything:

* :func:`clean` - characters that cannot go into a Word document, such as page
  breaks and stray control codes, out;
* :func:`remove_page_furniture` - lines repeated at the top or bottom of most
  pages, and bare page numbers, out (never an email header line);
* :func:`parse` - lines joined back into paragraphs, and email header blocks
  recognised as such;
* :func:`choose_language` - for one paragraph, the language to translate it
  from, or None to leave it as it is (English, or nothing to translate).

All of it is plain text processing: no model, no network.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

# -- Cleaning ------------------------------------------------------------------

# Characters an XML document (so a Word file) cannot hold, beyond the line
# breaks handled first: the C0 controls other than tab and newline, DEL, and
# the two non-characters.
_ILLEGAL = re.compile("[\x00-\x08\x0e-\x1f\x7f￾￿]")
# A word broken at the end of a line: PDF text marks the break with a soft
# hyphen or an STX control; either way the halves belong together.
_LINE_END_HYPHEN = re.compile("[­\x02][ \t]*\n")


def clean(text: str) -> str:
    """``text`` with line endings made ``\\n`` and unrepresentable characters out.

    A page break becomes a paragraph break, a vertical tab a line break, and a
    broken character (half of a surrogate pair) the replacement character, so
    the text can always be saved as a Word document.
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _LINE_END_HYPHEN.sub("", text)
    text = text.replace("\x0c", "\n\n").replace("\x0b", "\n")
    text = text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    return _ILLEGAL.sub("", text)


# -- Page furniture ------------------------------------------------------------

# How many lines at each end of a page are looked at for repeats: running
# headers and footers are a line or two, and looking deeper starts to catch
# text that only happens to repeat.
EDGE_LINES = 2
# A line repeated at a page edge on at least this share of the pages (and on
# at least _MIN_REPEATS of them) is a running header or footer.
_REPEAT_SHARE = 0.5
_MIN_REPEATS = 3
_PAGE_NUMBER = re.compile(
    r"^\s*[-–—]?\s*(?:page|p\.|pg\.?|صفحة)?\s*\d{1,4}\s*"
    r"(?:(?:of|/|من)\s*\d{1,4})?\s*[-–—]?\s*$",
    re.IGNORECASE,
)


# Numbers are only set aside in lines this short: a running footer such as
# "Case 2025-0117 | Page 3" is, and two lines of text that differ only in a
# number are not the same line.
_FOOTER_WORDS = 8


def _signature(line: str) -> str:
    """A line with case and spacing flattened, and in a short line its numbers
    too, so "Page 3" and "Page 4" count as the same running footer."""
    flat = " ".join(line.lower().split())
    if len(flat.split()) <= _FOOTER_WORDS:
        flat = re.sub(r"\d+", "#", flat)
    return flat


def _edge_indexes(lines: Sequence[str]) -> List[int]:
    filled = [i for i, line in enumerate(lines) if line.strip()]
    return sorted(set(filled[:EDGE_LINES] + filled[-EDGE_LINES:]))


def remove_page_furniture(pages: Sequence[str]) -> Tuple[List[str], List[str]]:
    """``pages`` without their running headers and footers, and the lines taken out.

    A line counts as furniture when it is one of the first or last two lines
    of a page and either is a bare page number or recurs (numbers aside) at the
    edges of at least half the pages, and of three at the least. Email header
    lines are never removed, however often they repeat: a thread from one
    sender repeats its From line. The lines taken out are returned so that
    what was left out can be shown.
    """
    split = [clean(page).split("\n") for page in pages]
    counts: Counter = Counter()
    for lines in split:
        counts.update({_signature(lines[i]) for i in _edge_indexes(lines)})
    needed = max(_MIN_REPEATS, math.ceil(_REPEAT_SHARE * len(split)))
    repeated = {sig for sig, n in counts.items() if sig and n >= needed}
    removed: List[str] = []
    out: List[str] = []
    for lines in split:
        drop = set()
        for i in _edge_indexes(lines):
            line = lines[i]
            if field_label(line) is not None:
                continue
            if _PAGE_NUMBER.match(line) or _signature(line) in repeated:
                drop.add(i)
        removed += [lines[i].strip() for i in sorted(drop)]
        out.append("\n".join(line for i, line in enumerate(lines) if i not in drop))
    return out, removed


# -- Email header fields -------------------------------------------------------

# Header labels as mail clients and forensic reports print them, in English,
# Arabic, Chinese and Russian, mapped to one English name. These are the
# fields an email is shown with; everything else round a message is left out
# (see _TRANSPORT and _REPORT).
_LABELS: Dict[str, str] = {
    "from": "From",
    "sender": "From",
    "sent": "Sent",
    "date": "Date",
    "timestamp": "Date",
    "date/time": "Date",
    "sent date/time": "Sent",
    "submitted date/time": "Sent",
    "delivered date/time": "Delivered",
    "received date/time": "Date",
    "sender name": "From",
    "to": "To",
    "recipient": "To",
    "recipients": "To",
    "cc": "Cc",
    "bcc": "Bcc",
    "subject": "Subject",
    "attachments": "Attachments",
    "reply-to": "Reply-To",
    "من": "From",
    "المرسل": "From",
    "أرسل": "Sent",
    "أُرسل": "Sent",
    "تم الإرسال": "Sent",
    "التاريخ": "Date",
    "إلى": "To",
    "الى": "To",
    "نسخة": "Cc",
    "نسخة إلى": "Cc",
    "الموضوع": "Subject",
    "المرفقات": "Attachments",
    "发件人": "From",
    "寄件人": "From",
    "寄件者": "From",
    "收件人": "To",
    "收件者": "To",
    "抄送": "Cc",
    "副本": "Cc",
    "密送": "Bcc",
    "密件副本": "Bcc",
    "主题": "Subject",
    "主旨": "Subject",
    "时间": "Date",
    "日期": "Date",
    "发送时间": "Sent",
    "发件时间": "Sent",
    "寄件日期": "Sent",
    "附件": "Attachments",
    "от": "From",
    "от кого": "From",
    "кому": "To",
    "копия": "Cc",
    "скрытая копия": "Bcc",
    "тема": "Subject",
    "дата": "Date",
    "отправлено": "Sent",
    "вложения": "Attachments",
}
_FIELD = re.compile(
    r"^\s*("
    + "|".join(re.escape(label) for label in sorted(_LABELS, key=len, reverse=True))
    + r")\s*[:：]\s?(.*)$",
    re.IGNORECASE,
)
# A line that is mostly right to left (an Arabic subject) comes out of a PDF
# with its English label at the end: "<subject> :Subject".
_FIELD_AT_END = re.compile(
    r"^(.*?)\s*[:：]\s*("
    + "|".join(
        re.escape(label)
        for label in sorted(_LABELS, key=len, reverse=True)
        if label.isascii()
    )
    + r")\s*$",
    re.IGNORECASE,
)
# The order an email's fields are shown in, whatever order they were printed
# in: when, from whom, to whom, about what.
_SHOWN_ORDER = (
    "Date",
    "Sent",
    "Delivered",
    "From",
    "To",
    "Cc",
    "Bcc",
    "Reply-To",
    "Subject",
)
# Fields whose value can run onto the next lines (long address lists).
_LISTS = {"To", "Cc", "Bcc", "Attachments"}
# A header block has at least two of these.
_CORE = {"From", "Sent", "Date", "To", "Subject"}


# What is left out of an email when it is shown. First, the headers mail
# servers and mail programs add to a message on its way: nobody reading for
# what was said needs "Received: by 2002:a05:... with SMTP id ...".
_TRANSPORT = {
    "received",
    "return-path",
    "delivered-to",
    "message-id",
    "mime-version",
    "in-reply-to",
    "references",
    "thread-index",
    "thread-topic",
    "user-agent",
    "precedence",
    "errors-to",
    "feedback-id",
    "auto-submitted",
    "envelope-to",
    "sensitivity",
    "received-spf",
    "authentication-results",
    "dkim-signature",
    "domainkey-signature",
    "organization",
    "disposition-notification-to",
    "accept-language",
    "autocrypt",
    "mailing-list",
    "delivery-date",
    "original-recipient",
    "comments",
    "keywords",
    "newsgroups",
    "xref",
}
_TRANSPORT_PREFIXES = ("x-", "arc-", "list-", "content-", "resent-")
# Second, what a forensic report prints round each message. These are
# ordinary words ("Status:", "Location:"), so they count only next to an
# email's own header fields, never in the middle of what it says.
_REPORT = {
    "#",
    "folder",
    "status",
    "priority",
    "importance",
    "account",
    "headers",
    "source",
    "source file",
    "source info",
    "source extraction",
    "md5",
    "sha1",
    "sha-1",
    "sha256",
    "sha-256",
    "hash",
    "size",
    "deleted",
    "tag",
    "tags",
    "labels",
    "read",
    "direction",
    "item id",
    "evidence number",
    "recovery method",
    "location",
    "artifact",
    "artifact type",
    "extraction",
    "mailbox",
    "flagged",
    "folder name",
    "thread id",
    "message id",
    "created date/time",
    "last modified date/time",
}
# Of those, the ones nobody writes in a message: where one follows what an
# email says, the email has ended.
_AFTER_BODY = {
    "#",
    "source file",
    "source info",
    "source extraction",
    "md5",
    "sha1",
    "sha-1",
    "sha256",
    "sha-256",
    "item id",
    "evidence number",
    "recovery method",
    "folder name",
}
# The label a report puts before what the email says.
_BODY_LABELS = {
    "body",
    "message body",
    "message",
    "content",
    "text",
    "正文",
    "内容",
    "текст",
    "сообщение",
    "النص",
    "نص الرسالة",
}
_LABELLED = re.compile(r"^\s*(#|[^\W\d_][\w /.-]{0,38}?)\s*[:：]\s?(.*)$")
# Any header as a mail server writes one: a name of letters, digits and
# hyphens, then a colon.
_HEADER_NAME = re.compile(r"^([A-Za-z][A-Za-z0-9-]{1,40}):(?:\s|$)")
# A line that says the header block after it is quoted inside a message (a
# forward or a reply), not the start of the next one.
_QUOTED = re.compile(
    r"forwarded message|original message|begin forwarded|wrote:\s*$"
    r"|转发|轉寄|原始邮件|原始郵件|写道[:：]\s*$"
    r"|пересылаем|исходное сообщение|написал"
    r"|رسالة معاد توجيهها|الرسالة الأصلية",
    re.IGNORECASE,
)

_URL = re.compile(r"^(?:https?://|www\.)", re.IGNORECASE)
_ASSIGNED = re.compile(r"(?:^|[\s;(])[\w.-]+=\S")
_MAILER = re.compile(r"\b(?:E?SMTPS?A?|LMTPS?|HTTPS?|TLS\S*)\b|\bid \S*\d\S*")
_CLOCK = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")
_ZONE = re.compile(r"[+-]\d{4}\b|\([A-Z]{2,5}\)")


def _technical(line: str) -> bool:
    """Whether ``line`` reads as the rest of a wrapped header, not as a sentence.

    A long header runs onto the next lines of a page: "client-ip=220.181.12.11;",
    "(PST)", the second half of a signature. Such a line is left out with the
    header it belongs to, so this errs towards no: anything in another script,
    a web address, and anything that reads like words is kept.
    """
    text = line.strip()
    if not text or _URL.match(text):
        return False
    if any(char_script(ch) not in (None, "latin") for ch in text):
        return False
    words = text.split()
    if len(words) == 1:
        return bool(re.search(r"[\d=;:<>@/\\+_()\[\]]", text))
    if _ASSIGNED.search(text) or text.endswith((";", "=")):
        return True
    if _MAILER.search(text):
        return True
    if len(words) <= 8 and _CLOCK.search(text) and _ZONE.search(text):
        return True
    return max(len(word) for word in words) >= 40


def _decoded(value: str) -> str:
    """``value`` with a name or subject a mail server encoded put back as text.

    Headers travel in plain letters, so a Chinese subject is written
    "=?UTF-8?B?5YWz5LqO...?=" in them.
    """
    if "=?" not in value:
        return value
    try:
        from email.header import decode_header, make_header

        return str(make_header(decode_header(value)))
    except Exception:  # noqa: BLE001 - an encoding Python does not know: as written
        return value


# The fields that say who, not what: who something is from, and who it went
# to. Their values are names and accounts.
_WHO = frozenset({"From", "To", "Cc", "Bcc", "Reply-To"})
_WHO_LINE = re.compile(r"^\s*([^:：\n]{1,30}?)\s*[:：]\s*(\S[^\n]*)$")
# What ends a sentence. A name has none of it.
_SENTENCE_END = re.compile(r"[。！？!?؟]")
_NAME_BREAK = re.compile(r"[,;，、；]")
# A name is short: no more than this many letters outside the Latin alphabet,
# and this many words. More than that after "From:" is something written.
_LONGEST_NAME = 24
_MOST_NAME_WORDS = 8


def names_who(text: str) -> bool:
    """Whether ``text`` is a line that only says who: "From: 20481375 张伟".

    A report prints such a line with every message. What follows the label
    is an account and a name, and a name put through a translator comes out
    as something else. Only a line of names counts: with anything that reads
    as a sentence after the label, it is treated as any other text.
    """
    match = _WHO_LINE.match(text)
    if match is None or _LABELS.get(match.group(1).strip().lower()) not in _WHO:
        return False
    value = match.group(2)
    if _SENTENCE_END.search(value):
        return False
    for name in _NAME_BREAK.split(value):
        letters = sum(1 for ch in name if ch.isalpha() and not ch.isascii())
        if letters > _LONGEST_NAME or len(name.split()) > _MOST_NAME_WORDS:
            return False
    return True


def is_field_name(text: str) -> bool:
    """Whether ``text`` alone is the name of a field of an email or a report.

    "Subject", "Sender Name", "Headers", "Item ID": what a report that sets
    each record out as a table puts in its column of names, with no colon.
    A note after a dash is part of the name ("Created Date/Time - UTC+00:00").
    """
    name = text.split(" - ")[0].strip(" :：-").lower()
    return (
        name in _LABELS or name in _REPORT or name in _BODY_LABELS or name in _TRANSPORT
    )


def _left_out_name(line: str, raw: bool = False) -> Optional[str]:
    """The name of the header or report field ``line`` holds, if it is left out.

    With ``raw`` (inside a block of a message's own headers) any header a
    mail server could have written counts, known here or not.
    """
    match = _LABELLED.match(line)
    if match:
        name = match.group(1).strip()
        lower = name.lower()
        if lower in _REPORT:
            return name
        if lower in _TRANSPORT or lower.startswith(_TRANSPORT_PREFIXES):
            return "X-…" if lower.startswith("x-") else name
    if raw:
        # A header this list does not know. Nearly all have a hyphen in the
        # name, and requiring one keeps "John:" at the top of a message from
        # being taken for a header.
        header = _HEADER_NAME.match(line)
        if header and "-" in header.group(1):
            return header.group(1)
    return None


def _field_match(line: str) -> Optional[Tuple[str, str]]:
    match = _FIELD.match(line)
    if match:
        return _LABELS[match.group(1).lower()], match.group(2).strip()
    match = _FIELD_AT_END.match(line)
    if match and dominant_script(match.group(1)) in RIGHT_TO_LEFT:
        return _LABELS[match.group(2).lower()], match.group(1).strip()
    return None


def field_label(line: str) -> Optional[str]:
    """The English name of the header field ``line`` holds, or None."""
    found = _field_match(line)
    return found[0] if found else None


def _field(line: str) -> Tuple[str, str]:
    found = _field_match(line)
    assert found is not None
    return found


# -- Scripts -------------------------------------------------------------------

_RANGES: Tuple[Tuple[str, int, int], ...] = (
    ("han", 0x3400, 0x4DBF),
    ("han", 0x4E00, 0x9FFF),
    ("han", 0xF900, 0xFAFF),
    ("han", 0x20000, 0x2FA1F),
    ("kana", 0x3040, 0x30FF),
    ("kana", 0x31F0, 0x31FF),
    ("hangul", 0x1100, 0x11FF),
    ("hangul", 0x3130, 0x318F),
    ("hangul", 0xAC00, 0xD7AF),
    ("arabic", 0x0600, 0x06FF),
    ("arabic", 0x0750, 0x077F),
    ("arabic", 0x08A0, 0x08FF),
    ("arabic", 0xFB50, 0xFDFF),
    ("arabic", 0xFE70, 0xFEFF),
    ("hebrew", 0x0590, 0x05FF),
    ("cyrillic", 0x0400, 0x052F),
    ("greek", 0x0370, 0x03FF),
    ("devanagari", 0x0900, 0x097F),
    ("thai", 0x0E00, 0x0E7F),
    # Scripts this copy has no language for. They are named so that text in
    # them is reported as needing a linguist, never passed over as nothing.
    ("armenian", 0x0530, 0x058F),
    ("syriac", 0x0700, 0x074F),
    ("thaana", 0x0780, 0x07BF),
    ("bengali", 0x0980, 0x09FF),
    ("gurmukhi", 0x0A00, 0x0A7F),
    ("gujarati", 0x0A80, 0x0AFF),
    ("tamil", 0x0B80, 0x0BFF),
    ("telugu", 0x0C00, 0x0C7F),
    ("kannada", 0x0C80, 0x0CFF),
    ("malayalam", 0x0D00, 0x0D7F),
    ("sinhala", 0x0D80, 0x0DFF),
    ("lao", 0x0E80, 0x0EFF),
    ("tibetan", 0x0F00, 0x0FFF),
    ("myanmar", 0x1000, 0x109F),
    ("georgian", 0x10A0, 0x10FF),
    ("ethiopic", 0x1200, 0x139F),
    ("khmer", 0x1780, 0x17FF),
    ("mongolian", 0x1800, 0x18AF),
)
# Scripts written without spaces between words: one character carries about
# as much as a short word, so it is weighed as several letters.
_DENSE = {"han", "kana", "hangul", "thai", "lao", "khmer", "myanmar"}
_DENSE_WEIGHT = 3
# Of those, the ones whose lines join without a space (Korean has spaces).
_NO_SPACES = {"thai", "lao", "khmer", "myanmar"}
# The languages each script is used for, most likely first, as Argos codes.
SCRIPT_LANGUAGES: Dict[str, Tuple[str, ...]] = {
    "han": ("zh", "zt"),
    "kana": ("ja",),
    "hangul": ("ko",),
    "arabic": ("ar", "fa", "ur", "ps"),
    "hebrew": ("he",),
    "cyrillic": ("ru", "uk", "bg", "sr"),
    "greek": ("el",),
    "devanagari": ("hi",),
    "thai": ("th",),
}
# Scripts read right to left, for laying out a Word document.
RIGHT_TO_LEFT = {"arabic", "hebrew", "syriac", "thaana"}
# Names for languages that may be found without a pack installed to name them.
LANGUAGE_NAMES: Dict[str, str] = {
    "ar": "Arabic",
    "bg": "Bulgarian",
    "de": "German",
    "el": "Greek",
    "es": "Spanish",
    "fa": "Persian",
    "fr": "French",
    "he": "Hebrew",
    "hi": "Hindi",
    "id": "Indonesian",
    "it": "Italian",
    "ja": "Japanese",
    "ko": "Korean",
    "nl": "Dutch",
    "pl": "Polish",
    "ps": "Pashto",
    "pt": "Portuguese",
    "ru": "Russian",
    "so": "Somali",
    "sr": "Serbian",
    "th": "Thai",
    "tl": "Tagalog",
    "tr": "Turkish",
    "uk": "Ukrainian",
    "ur": "Urdu",
    "vi": "Vietnamese",
    "zh": "Chinese",
    "zt": "Chinese (Traditional)",
    "af": "Afrikaans",
    "bn": "Bengali",
    "ca": "Catalan",
    "cs": "Czech",
    "cy": "Welsh",
    "da": "Danish",
    "et": "Estonian",
    "fi": "Finnish",
    "hr": "Croatian",
    "hu": "Hungarian",
    "lt": "Lithuanian",
    "lv": "Latvian",
    "mk": "Macedonian",
    "ms": "Malay",
    "no": "Norwegian",
    "ro": "Romanian",
    "sk": "Slovak",
    "sl": "Slovenian",
    "sq": "Albanian",
    "sv": "Swedish",
    "sw": "Swahili",
    # Text in a script with no language to name: the script is named instead.
    "armenian": "Armenian script",
    "syriac": "Syriac script",
    "thaana": "Thaana script (Dhivehi)",
    "bengali": "Bengali script",
    "gurmukhi": "Gurmukhi script (Punjabi)",
    "gujarati": "Gujarati script",
    "tamil": "Tamil script",
    "telugu": "Telugu script",
    "kannada": "Kannada script",
    "malayalam": "Malayalam script",
    "sinhala": "Sinhala script",
    "lao": "Lao script",
    "tibetan": "Tibetan script",
    "myanmar": "Burmese script",
    "georgian": "Georgian script",
    "ethiopic": "Ethiopic script (Amharic, Tigrinya)",
    "khmer": "Khmer script",
    "mongolian": "Mongolian script",
    "other": "A script not recognised",
}


def char_script(ch: str) -> Optional[str]:
    """The script of one letter (``"latin"`` for Latin letters), or None."""
    code = ord(ch)
    for name, low, high in _RANGES:
        if low <= code <= high:
            return name
    if ch.isalpha():
        if code < 0x0250 or 0x1E00 <= code <= 0x1EFF:
            return "latin"
        # Full-width and other extended Latin letters are still Latin.
        return "latin" if "LATIN" in unicodedata.name(ch, "") else "other"
    return None


def script_weights(text: str) -> Dict[str, int]:
    """How much of ``text`` is in each script (dense scripts weighed up)."""
    weights: Counter = Counter()
    for ch in text:
        name = char_script(ch)
        if name is not None:
            weights[name] += _DENSE_WEIGHT if name in _DENSE else 1
    return dict(weights)


def dominant_script(text: str) -> Optional[str]:
    """The script most of ``text`` is written in, or None when it has no letters."""
    weights = script_weights(text)
    if not weights:
        return None
    if "kana" in weights and "han" in weights:
        # Japanese writes with both; kana is what marks it as Japanese.
        weights["kana"] += weights.pop("han")
    return max(weights, key=lambda name: weights[name])


# Written in Traditional print in Hong Kong although the character set used
# to tell the two kinds apart has it as Simplified only.
_EITHER_PRINT = frozenset("着")


@lru_cache(maxsize=None)
def _han_print(ch: str) -> int:
    """1 for a character only Simplified print has, -1 only Traditional, else 0.

    The two national character sets say which: 们 is in the mainland's and
    not in Taiwan's, 們 the other way round, and 人 is in both. A character
    that is the Simplified form of one word and an old character in its own
    right (后, 里, 面) is in both, so it counts for neither.
    """
    if ch in _EITHER_PRINT:
        return 0
    found = []
    for name in ("gb2312", "big5"):
        try:
            ch.encode(name)
        except UnicodeEncodeError:
            found.append(False)
        except LookupError:  # a copy built without the character sets
            return 0
        else:
            found.append(True)
    return int(found[0]) - int(found[1])


def han_variant(text: str) -> Optional[str]:
    """The kind of Chinese ``text`` is printed in, as the code of its pack.

    "zh" for Simplified characters, "zt" for Traditional, and None where the
    text shows neither (most short lines use only characters the two share)
    or as much of one as of the other.
    """
    score = sum(_han_print(ch) for ch in text if "㐀" <= ch <= "鿿")
    if score == 0:
        return None
    return "zh" if score > 0 else "zt"


# -- Paragraphs ----------------------------------------------------------------

_TERMINAL = tuple(".!?:;。！？：；…؟»\"')]”’")
_BULLET = re.compile(r"^\s*(?:[•●▪◦\-*–]|\(?\d{1,3}[.)]|\(?[a-zA-Z][.)])\s+")


def _width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def _tight(last: str, first: str) -> bool:
    """Whether a line break between ``last`` and ``first`` stands for no space.

    Chinese and Japanese, with their full-width punctuation, and Thai are
    written without spaces between words; Korean is written with them.
    """
    scripts = {char_script(last), char_script(first)}
    if len(scripts) == 1 and scripts <= _NO_SPACES:
        return True
    wide = all(unicodedata.east_asian_width(ch) in "WF" for ch in (last, first))
    return wide and "hangul" not in scripts


def join_wrapped(previous: str, line: str) -> str:
    """Two pieces of one wrapped paragraph put back together.

    Chinese and Japanese join without a space; a word hyphenated at a line
    end joins without its hyphen.
    """
    if previous.endswith("-") and line[:1].islower():
        return previous[:-1] + line
    if previous and line and _tight(previous[-1], line[0]):
        return previous + line
    return previous + " " + line


def _wraps(previous: str, line: str, wrap_width: int) -> bool:
    """Whether ``line`` carries on the paragraph ``previous`` ended with.

    A printed line that fills most of the width and stops mid-sentence ran on;
    a short one, one that ends a sentence, a bullet, or a change of script
    (English commentary, then the foreign original) starts afresh.
    """
    last_line = previous.rsplit("\n", 1)[-1]
    if not last_line or last_line.rstrip().endswith(_TERMINAL):
        return False
    if _BULLET.match(line) or field_label(line) is not None:
        return False
    if field_label(last_line) is not None:
        return False
    if _width(last_line) < 0.7 * wrap_width:
        return False
    return dominant_script(last_line) == dominant_script(line)


def _paragraphs(lines: Sequence[str], wrap_width: int) -> List[str]:
    paragraphs: List[str] = []
    current = ""
    previous_line = ""
    for raw in lines:
        line = raw.strip()
        if not line:
            if current:
                paragraphs.append(current)
            current, previous_line = "", ""
            continue
        if current and _wraps(previous_line, line, wrap_width):
            current = join_wrapped(current, line)
        else:
            if current:
                paragraphs.append(current)
            current = line
        previous_line = line
    if current:
        paragraphs.append(current)
    return paragraphs


def _wrap_width(lines: Iterable[str]) -> int:
    """The width text was wrapped at: the 90th percentile of line widths."""
    widths = sorted(_width(line.strip()) for line in lines if line.strip())
    if not widths:
        return 0
    return widths[min(len(widths) - 1, int(0.9 * len(widths)))]


@dataclass
class Section:
    """A run of a document: an email (header fields, then body) or plain text."""

    # (English field name, value as written), in the order printed. Empty for
    # text that is not an email. Only the fields an email is shown with: who
    # sent it, to whom, when, its subject and the names of its attachments.
    fields: List[Tuple[str, str]] = field(default_factory=list)
    paragraphs: List[str] = field(default_factory=list)
    # The page the email starts on, from 1, where the pages are known.
    page: Optional[int] = None
    # The headers and report fields round the email that are not shown: each
    # name, and how many lines it took.
    left_out: Dict[str, int] = field(default_factory=dict)

    @property
    def is_email(self) -> bool:
        return bool(self.fields)

    def value(self, label: str) -> str:
        return next((value for name, value in self.fields if name == label), "")


def _body_label(line: str) -> Optional[str]:
    """What follows the label on a line like "Body: ...", or None."""
    match = _LABELLED.match(line)
    if match and match.group(1).strip().lower() in _BODY_LABELS:
        return match.group(2).strip()
    return None


@dataclass
class _Header:
    """An email's header block as read from the lines of a document."""

    fields: List[Tuple[str, str]]
    left_out: Dict[str, int]
    # The line after the block, and any text on the "Body:" line that ended it.
    end: int
    first: str = ""

    @property
    def is_email(self) -> bool:
        """Whether this is an email's header: it says who, and one thing more."""
        names = {name for name, _ in self.fields}
        return bool(names & {"From", "To"}) and len(names & _CORE) >= 2


# A report's "Headers:" block is looked through for its "Body:" label at most
# this many lines ahead.
_HEADERS_BLOCK = 3000


def _headers_block_end(lines: Sequence[str], start: int) -> Optional[int]:
    """Where the "Headers:" block from ``start`` ends: the next field of the report.

    A report that prints a message's own headers under a "Headers:" label
    follows them with another of its fields: "Body:", or "Priority:" where
    the body came first. Both ends of the block are then marked, and
    everything between is header, however it wraps: "designates
    220.181.12.11 as permitted sender)" reads like words, and is half of a
    header. None where no such field follows, or where the block holds text
    in another script that is not a field, which headers do not.
    """
    for index in range(start, min(len(lines), start + _HEADERS_BLOCK)):
        line = lines[index]
        if _body_label(line) is not None:
            return index
        name = (_left_out_name(line) or "").lower()
        if name in _REPORT and name != "headers":
            return index
        if _field_match(line) is None and any(
            char_script(ch) not in (None, "latin") for ch in line
        ):
            return None
    return None


def _read_header(
    lines: Sequence[str], start: int, pages: Optional[Sequence[Optional[int]]] = None
) -> _Header:
    """The header block that starts at ``lines[start]``.

    A block is field lines one after another: the fields an email is shown
    with, and among them the transport headers and report fields that are
    left out. A long address list or a long header may run onto the lines
    after it. The block ends at a "Body:" label, at the first line that
    reads as what the email says, or where a field comes round again: the
    next email, following one with nothing in it. Inside a copy of the
    message's own headers, From, To and Subject come round as a matter of
    course, and those repeats are left out with the rest.
    """
    fields: List[Tuple[str, str]] = []
    left_out: Counter = Counter()
    raw = False
    # Inside a "Headers:" block that a "Body:" label ends: up to that line.
    block_end = 0
    # What a line that is not a field would carry on: "field", "left out".
    follows: Optional[str] = None
    index = start
    first = ""
    while index < len(lines):
        line = lines[index]
        found = _field_match(line)
        if found is not None:
            label, value = found
            if label in {name for name, _ in fields}:
                if label in _CORE and not raw:
                    break
                left_out[label] += 1
                follows = "left out"
            else:
                fields.append((label, _decoded(value)))
                follows = "field"
        elif _body_label(line) is not None:
            first = _body_label(line) or ""
            index += 1
            break
        elif _left_out_name(line, raw) is not None:
            name = _left_out_name(line, raw) or ""
            lower = name.lower()
            if lower == "#" and (fields or left_out):
                break  # the number of the next record
            if block_end and index >= block_end:
                # Past the message's own headers: back among the report's
                # fields, where a field that comes round again is the next
                # email's, not a copy.
                raw, block_end = False, 0
            left_out[name] += 1
            if lower == "headers":
                block_end = _headers_block_end(lines, index + 1) or 0
            if lower == "headers" or (
                lower not in _REPORT
                and (
                    lower in _TRANSPORT
                    or name == "X-…"
                    or lower.startswith(_TRANSPORT_PREFIXES)
                )
            ):
                raw = True
            follows = "left out"
        elif index < block_end:
            pass
        elif not line.strip():
            # A blank line ends what a header could run onto, unless it is
            # only where one page was joined to the next.
            joined = (
                pages is not None and index > 0 and pages[index] != pages[index - 1]
            )
            if not joined:
                follows = None
        elif (
            follows == "field"
            and fields[-1][0] in _LISTS
            and (";" in line or "@" in line or line[:1].isspace())
        ):
            label, value = fields[-1]
            fields[-1] = (label, f"{value} {line.strip()}".strip())
        elif follows == "left out" and _technical(line):
            pass
        else:
            break
        index += 1
    return _Header(fields, dict(left_out), index, first)


def _parse(lines: Sequence[str], pages: Sequence[Optional[int]]) -> List[Section]:
    wrap_width = _wrap_width(lines)
    sections: List[Section] = []
    current = Section()
    body: List[str] = []
    # Where the lines are: "text" before any email, then an email's "body",
    # and "after" it once a report field has ended it.
    state = "text"
    # Header lines quoted inside a message stay part of it up to here.
    quoted_until = 0

    def close() -> None:
        current.paragraphs = _paragraphs(body, wrap_width)
        order = {name: place for place, name in enumerate(_SHOWN_ORDER)}
        current.fields.sort(key=lambda item: order.get(item[0], len(order)))
        if current.fields or current.paragraphs:
            sections.append(current)

    def trailer(line: str) -> bool:
        """Whether ``line`` is a field a report prints under an email's body.

        The names of its attachments, and the fields nobody writes in a
        message (the source file, a hash). Once one has ended the body, the
        report's other fields count too. "#" does not: it numbers the next.
        """
        if not current.is_email or state == "text":
            return False
        found = _field_match(line)
        if found is not None:
            return found[0] == "Attachments"
        name = (_left_out_name(line) or "").lower()
        if not name or name == "#":
            return False
        return name in _AFTER_BODY or (state == "after" and name in _REPORT)

    # The report fields met so far in an email's header block, in lower case.
    heading_fields: Set[str] = set()

    def starts_email(index: int, end: int) -> bool:
        """Whether the email whose header runs to ``end`` starts at ``index``.

        One of its own fields starts it, or a transport header, or the "#"
        a report numbers it with. A report field ("Status:") starts it only
        if this document has shown that field heading an email before, and
        nothing between it and the email's own fields belongs under the one
        before: otherwise it is a line of what that one says, and stays.
        """
        if state == "text":
            return True
        lead: List[str] = []
        for line in lines[index:end]:
            found = _field_match(line)
            if found is not None:
                if found[0] == "Attachments":
                    return False
                break
            name = (_left_out_name(line) or "").lower()
            if not name:
                continue
            if name not in _REPORT:
                break
            if name == "#":
                return not lead
            if name in _AFTER_BODY:
                return False
            lead.append(name)
        return len(set(lead)) == len(lead) and set(lead) <= heading_fields

    index = 0
    while index < len(lines):
        line = lines[index]
        labelled = field_label(line) is not None or _left_out_name(line) is not None
        if labelled and index >= quoted_until and trailer(line):
            found = _field_match(line)
            name = _left_out_name(line) or "Attachments"
            state = "after"
            if found is None and name.lower() == "headers":
                # The message's own headers, printed under what it says: they
                # are this email's, whatever fields they repeat. Anything they
                # hold that the report did not give is taken from them.
                own = _read_header(lines, index, pages)
                for label, value in own.fields:
                    have = {shown for shown, _ in current.fields}
                    timed = have & {"Date", "Sent"}
                    if label not in have and not (label in ("Date", "Sent") and timed):
                        current.fields.append((label, value))
                    else:
                        own.left_out[label] = own.left_out.get(label, 0) + 1
                for label, count in own.left_out.items():
                    current.left_out[label] = current.left_out.get(label, 0) + count
                index = own.end
                continue
            if found is not None and not current.value("Attachments"):
                current.fields.append(found)
            else:
                current.left_out[name] = current.left_out.get(name, 0) + 1
            index += 1
            continue
        if labelled and index >= quoted_until:
            header = _read_header(lines, index, pages)
            if header.is_email and starts_email(index, header.end):
                last = next((text for text in reversed(body) if text.strip()), "")
                if state == "body" and _QUOTED.search(last):
                    quoted_until = header.end
                else:
                    heading_fields.update(name.lower() for name in header.left_out)
                    close()
                    current = Section(
                        fields=header.fields,
                        page=pages[index],
                        left_out=header.left_out,
                    )
                    body = [header.first] if header.first else []
                    state = "body"
                    index = header.end
                    continue
        if state == "after" and line.strip():
            # Under a body's last fields: the rest of a wrapped one is left
            # out with it; anything that reads as words is the body again.
            if not labelled and _technical(line):
                index += 1
                continue
            state = "body"
        body.append(line)
        index += 1
    close()
    return sections


def parse(text: str) -> List[Section]:
    """``text`` as sections: an email for each header block, plain text otherwise.

    Lines are joined back into the paragraphs they were wrapped from. Text
    before the first email (a cover page, the mailbox name) is a section of its
    own. Of an email, the sender, recipients, date, subject and attachment
    names are kept, with what it says; the transport headers and the fields a
    forensic report prints round it are counted and left out (see
    :func:`_read_header`).
    """
    lines = clean(text).split("\n")
    return _parse(lines, [None] * len(lines))


def parse_pages(pages: Sequence[str]) -> List[Section]:
    """As :func:`parse`, for a document's pages: each email knows its page."""
    lines: List[str] = []
    numbers: List[Optional[int]] = []
    for number, page in enumerate(pages, 1):
        if lines:
            # As the pages are joined for reading: a blank line between them.
            lines.append("")
            numbers.append(number)
        for line in clean(page).split("\n"):
            lines.append(line)
            numbers.append(number)
    return _parse(lines, numbers)


# -- Which language to translate from -----------------------------------------

# A detector gives the likely languages of a text, most likely first, each
# with its probability. Given ``among``, it weighs only those languages
# against one another.
Detector = Callable[..., Sequence[Tuple[str, float]]]
# A Latin-script paragraph is taken for a foreign language on its own
# evidence only when it is at least this long and the detector is at least
# this sure: short lines (names, codes, "OK") are where detection guesses.
_LATIN_MIN_LETTERS = 40
_LATIN_MIN_CONFIDENCE = 0.9
# Short lines are judged together instead. A chat is mostly short messages:
# taken one at a time they cannot be told from English, taken together they
# can. This many letters of them are needed, and a language needs this share.
_SHORT_TOGETHER_LETTERS = 200
_SHORT_SHARE = 0.25


def _latin_letters(text: str) -> int:
    return sum(1 for ch in text if char_script(ch) == "latin")


def _accented(text: str) -> bool:
    """Whether ``text`` has a Latin letter English does not use (ñ, é, ş, đ)."""
    return any(ord(ch) > 0x7F and char_script(ch) == "latin" for ch in text)


def _latin_language(code: str) -> bool:
    """Whether ``code`` is a language written in Latin letters, English aside."""
    return code != "en" and not any(
        code in languages for languages in SCRIPT_LANGUAGES.values()
    )


_WORD = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*")
_WORD_EDGES = ".,;:!?¡¿\"'“”‘’()[]{}«»…"
# A long Latin-script passage is put to the detector only if at least this
# many of its words are plain lower-case ones, and words are at least this
# share of what it holds.
_MIN_PLAIN_WORDS = 4
_MIN_WORD_SHARE = 0.5


def _plain_words(text: str) -> Tuple[List[str], int]:
    """The words in ``text`` written as words are, and how many pieces it has.

    Letters only, in lower case or with a capital first: "mañana", "Treffen",
    "O'Brien". Not an address, a number, an identifier ("X-MS-Exchange-
    AuthAs") or a run of encoded data ("RXhhbXBsZURh").
    """
    pieces = text.split()
    words = []
    for piece in pieces:
        core = piece.strip(_WORD_EDGES)
        if (
            core
            and len(core) <= 24
            and _WORD.fullmatch(core)
            and (core.islower() or core.istitle())
        ):
            words.append(core)
    return words, len(pieces)


def _reads_as_language(text: str) -> bool:
    """Whether a Latin-script passage reads as sentences in some language.

    A detector names a language for anything in Latin letters. Asked about
    the transport headers of an email it called "RXhhbXBsZURhdGFPbmx5Tm90"
    Croatian and "ucf:0;jmr:0;auth:0;dest:I;ENG:(100001)" German, and a
    report's column of names and addresses German too. Sentences have
    ordinary lower-case words in them, and mostly words.
    """
    words, pieces = _plain_words(text)
    lower = sum(1 for word in words if word.islower())
    return lower >= _MIN_PLAIN_WORDS and len(words) >= _MIN_WORD_SHARE * pieces


def _without_names(text: str) -> str:
    """``text`` without the capitalised words after its first: its names.

    A name says nothing about the language of the words round it, and a
    detector goes by it all the same: with German found elsewhere in a
    document, "Seen by" beside a German surname was taken for German. The
    first word is kept, since a sentence starts with a capital.
    """
    kept = []
    for place, piece in enumerate(text.split()):
        core = piece.strip(_WORD_EDGES)
        named = place > 0 and _WORD.fullmatch(core) and core.istitle()
        if not named:
            kept.append(piece)
    return " ".join(kept)


def _reads_as_text(text: str) -> bool:
    """Whether a short Latin-script line is worth asking the detector about.

    One word is not, unless it has a letter English does not use. Nor is a
    line with every word capitalised (a name, or the label of a field), or
    one that is mostly not words at all (see :func:`_plain_words`).
    """
    words, pieces = _plain_words(text)
    if not words or len(words) < _MIN_WORD_SHARE * pieces:
        return False
    if len(words) == 1:
        return _accented(words[0])
    return not all(word[:1].isupper() for word in words)


def latin_languages(
    texts: Iterable[str],
    *,
    forced: Optional[str] = None,
    detect: Optional[Detector] = None,
) -> Set[str]:
    """The languages written in Latin letters, English aside, found in ``texts``.

    What a document as a whole shows, for judging its short lines by (see
    :func:`choose_language`). A language is taken to be there when:

    * it was chosen under From;
    * a long passage is plainly in it;
    * the short lines, taken together, are in it to a fair share; or
    * the short lines with letters English does not use, taken together,
      are plainly in it (a few Spanish messages in a long English chat).
    """
    present: Set[str] = set()
    if forced is not None and _latin_language(forced):
        present.add(forced)
    if detect is None:
        return present

    def plainly(text: str) -> Optional[str]:
        guesses = list(detect(text))
        if guesses and guesses[0][1] >= _LATIN_MIN_CONFIDENCE:
            return guesses[0][0]
        return None

    short: List[str] = []
    for text in dict.fromkeys(texts):
        if dominant_script(text) != "latin":
            continue
        if _latin_letters(text) >= _LATIN_MIN_LETTERS:
            code = plainly(text) if _reads_as_language(text) else None
            if code is not None:
                present.add(code)
        elif _reads_as_text(_without_names(text)):
            short.append(_without_names(text))
    together = ". ".join(short)
    if _latin_letters(together) >= _SHORT_TOGETHER_LETTERS:
        present |= {code for code, share in detect(together) if share >= _SHORT_SHARE}
    accented = ". ".join(text for text in short if _accented(text))
    if _latin_letters(accented) >= _LATIN_MIN_LETTERS:
        code = plainly(accented)
        if code is not None:
            present.add(code)
    return {code for code in present if _latin_language(code)}


def foreign_runs(text: str) -> List[Tuple[int, int, str]]:
    """Runs of another script inside ``text``, each as (start, end, script).

    For a passage that is mostly English but holds a name or a phrase in
    another script ("Transfer the money to 王建国 tomorrow"). A run carries on
    over spaces, digits and punctuation until a Latin letter or a third
    script. One character of a script written without spaces is a word; one
    letter of an alphabet (a Greek letter in a formula) is not a run.
    """
    runs: List[Tuple[int, int, str]] = []
    start = end = letters = 0
    script: Optional[str] = None

    def close() -> None:
        nonlocal script
        if script is not None and letters >= (1 if script in _DENSE else 2):
            runs.append((start, end, script))
        script = None

    for index, ch in enumerate(text):
        name = char_script(ch)
        if name is None:
            continue
        both_cjk = name in ("han", "kana") and script in ("han", "kana")
        if name == "latin" or (script is not None and name != script and not both_cjk):
            close()
        if name == "latin":
            continue
        if script is None:
            start, letters, script = index, 0, name
        elif name == "kana":
            script = "kana"  # Japanese writes with both; kana marks it.
        end, letters = index + 1, letters + 1
    close()
    return runs


def choose_language(
    text: str,
    *,
    forced: Optional[str],
    installed: Set[str],
    detect: Optional[Detector] = None,
    present: Optional[Set[str]] = None,
    chinese: Optional[str] = None,
) -> Tuple[Optional[str], str]:
    """The language to translate ``text`` from, or None to leave it as it is.

    Returns ``(code, note)``. ``code`` is an installed source language; None
    means the paragraph is English (or has nothing to translate), or is in a
    language this copy has no pack for, which ``note`` then names.

    The script decides first, because it is certain: Han characters are
    Chinese, Hangul Korean. Within a script used by several languages (Arabic
    script for Arabic, Farsi, Urdu, Pashto), the language chosen under From
    wins, then the detector. Text in a script this copy has no language for
    is named by its script.

    Simplified and Traditional Chinese are told apart by the characters
    themselves (see :func:`han_variant`), never by the detector: it took 116
    of the 436 lines of a made-up Simplified chat for Traditional. A line
    whose characters the two share goes with ``chinese``, the kind the
    document as a whole is printed in, and with Simplified where that is not
    known either.

    Latin-script text is taken for a foreign language when it is long and
    plainly not English. A short line is judged against ``present``, the
    Latin-script languages the document as a whole shows (see
    :func:`latin_languages`): the detector weighs only English and those,
    which it can do on a few words where an open question cannot be answered.
    """
    script = dominant_script(text)
    if script is None:
        return None, ""
    if script == "latin":
        if detect is None:
            return None, ""
        code: Optional[str] = None
        if _latin_letters(text) >= _LATIN_MIN_LETTERS and _reads_as_language(text):
            guesses = list(detect(text))
            if guesses and guesses[0][1] >= _LATIN_MIN_CONFIDENCE:
                code = guesses[0][0]
        words = _without_names(text)
        if code is None and present and _reads_as_text(words):
            guesses = list(detect(words, sorted(present | {"en"})))
            if guesses and guesses[0][1] >= _LATIN_MIN_CONFIDENCE:
                code = guesses[0][0]
        if code is None or code == "en":
            return None, ""
        return (code, "") if code in installed else (None, code)
    candidates = SCRIPT_LANGUAGES.get(script, ())
    if forced is not None and forced in candidates and forced in installed:
        return forced, ""
    available = [code for code in candidates if code in installed]
    if script == "han":
        kind = han_variant(text) or chinese
        if kind in available:
            return kind, ""
    elif len(available) > 1 and detect is not None:
        # Weighed against one another only: asked an open question, a
        # detector takes Traditional Chinese for Korean.
        guessed = next(
            (code for code, _ in detect(text, available) if code in available), None
        )
        if guessed is not None:
            return guessed, ""
    if available:
        return available[0], ""
    return None, candidates[0] if candidates else script
