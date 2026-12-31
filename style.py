"""Prose checks that keep narration and dialogue apart. Advisory only."""
import argparse
from bisect import bisect_right
from collections import Counter
from pathlib import Path
import re

GAP = "\0"  # Stands in for speech and headings. Offsets and line breaks survive.

_SPEECH = re.compile(r'“[^”]*(?:”|\Z)|"[^"]*(?:"|\Z)')
_HEADING = re.compile(r"^(?:#{1,6} .*|[ \t]*(?:-{3,}|\*{3,}|\*(?: \*)+)[ \t]*)$", re.M)
_TAG = re.compile(r"\b(?:said|says|asked|asks|yelled|shouted|called|muttered|whispered|"
                  r"replied|answered|told|added|went on)\b", re.I)


def _blank(match):
    return re.sub(r"[^\n]", GAP, match.group())


def paragraphs(text):
    """Yield (offset, paragraph). A speech left open ends with its paragraph."""
    for match in re.finditer(r"\S(?:.|\n(?!\s*\n))*", text):
        yield match.start(), match.group()


def narration(text):
    """Same length as text, with every quoted speech and heading blanked out."""
    text = _HEADING.sub(_blank, text.replace("’", "'"))
    out, last = [], 0
    for start, block in paragraphs(text):
        out += [text[last:start], _SPEECH.sub(_blank, block)]
        last = start + len(block)
    return "".join(out) + text[last:]


def runs(masked):
    """Yield lists of (offset, words), one list per stretch unbroken by speech."""
    for stretch in re.finditer(r"[^\0]+", masked):
        found = []
        for part in re.finditer(r"[^.!?]+", stretch.group()):
            words = re.findall(r"[\w']+", part.group().lower())
            if words:
                lead = re.search(r"[\w']", part.group()).start()
                found.append((stretch.start() + part.start() + lead, words))
        # "Mark said." after a speech belongs to the speech.
        after_speech = stretch.start() and masked[stretch.start() - 1] == GAP
        if found and after_speech and len(found[0][1]) <= 6 and _TAG.search(" ".join(found[0][1])):
            found = found[1:]
        if found:
            yield found


_STOCK = (r"delv(?:e|es|ed|ing)|tapestry|tapestries|realms?|intricate(?:ly)?|pivotal|vibrant|"
          r"quietly|whispers|thoughtful|meaningful|dependable|"
          r"steady (?:voice|gaze|eyes?|hands?|breaths?|rhythm|hum|presence)|(?:voice|hands?) (?:was|were) steady|"
          r"unspoken|unreadable|unreadably|unbidden|unyielding|unwavering|unfathomable|"
          r"more than (?:just )?an?(?= \w+[.;,])|rather than simply|this matters")
_BODY = (r"(?:chest|stomach|throat|jaw|heart|pulse|gut|shoulders|spine|blood|breath)")
_REACT = (r"(?:tighten|clench|lurch|twist|knott?|churn|pound|hammer|"
          r"quicken|constrict|hitch|stiffen)(?:s|ed|ing|es)?|(?:drop|flip|skip)(?:s|ped|ping)?|"
          r"rac(?:e|es|ed|ing)|catch(?:es|ing)?|sink(?:s|ing)?|sank|caught|ran cold|went cold|turned to ice|clenched")

# Code, advice, pattern. All run on narration only.
RULES = [
    ("RF-19", "check contrast phrasing", 
     r"\bnot\b(?! much\b)[^.!?;()\0]{1,60}\bbut\b(?! (?:he|she|it|they|we|you|i|the|there|then|still)\b)"
     r"|\bless (?:an? )?\w+ than an?\b"),
    ("RF-19", "check contrast phrasing",
     r"\b(?:was|were|is|are)(?:n't| not)\b[^.!?;\0]{1,60}[.;,]\s+"
     r"(?:it|he|she|they|that|this)(?:'s| was| were| is| are)\b"),
    ("RF-19", "check contrast phrasing", r"\b\w+(?:n't| not)\b[^.!?\0]{0,60}[.!?]\s+No[,.]\s"),
    ("RF-19", "check contrast phrasing",
     r"\b(?:did|do|does)(?:n't| not) (\w{3,})\b[^.!?;\0]{0,60}[.;,]\s+(?:it|he|she|they|i|we) \1(?:s|d|ed)?\b"),
    ("RF-22", "echo fragment", r"\band now\?|\b(\w+)\?\s+\1\b"),
    ("RF-23", "vague simile",
     r"\bthe way (?:you|people|someone|a (?:man|woman|person|child)|men|women)\b"
     r"|\b(?:half[- ])?(?:second|moment|instant|heartbeat) before the\b"
     r"|\bthe way an? \w+ \w+s\b"
     r"|\blike a (?:promise|prayer|secret|question|wound|confession|memory|threat)\b"),
    ("RF-24", "list of three",
     r"\b[a-z']+(?: [a-z']+){0,2}, "
     r"(?!(?:and|or|but|which|who|past|as|then|he|she|it|they|i|we) )[a-z']+(?: [a-z']+){0,2}, "
     r"(?:and|or) (?!(?:he|she|it|they|i|we|she'd|he'd|put|then) )[a-z']+(?: [a-z']+){0,5}(?=[.;!?])"),
    ("RF-25", "stock word", rf"\b(?:{_STOCK})\b"),
    ("RF-26", "stock breath",
     r"\bexhal(?:e|es|ed|ing)\b|\bbreath (?:\w+ )?(?:he|she|they|I) (?:didn't|hadn't|did not|had not)"
     r" (?:know|known|realize|realized|realise|realised)\b"),
    ("RF-27", "'the kind of X that'", r"\b(?:the|a) (?:kind|sort|type) of [^.!?,\0]{1,40}? (?:that|who|where)\b"),
    ("RF-29", "emotion shown as a body sensation",
     rf"\b(?:his|her|their|my|\w+'s) {_BODY} (?:\w+ )?(?:{_REACT})\b"
     rf"|\b(?:something|\w+) (?:{_REACT}|settled|bloomed) in (?:his|her|their|my) {_BODY}\b"
     r"|\b(?:chill|shiver) (?:ran|went|crept|crawled) (?:down|up)\b"),
]
RULES = [(code, label, re.compile(pattern, re.I)) for code, label, pattern in RULES]


def style_flags(text):
    masked = narration(text)
    starts = [0] + [m.end() for m in re.finditer("\n", text)]

    def line(offset):
        return bisect_right(starts, offset)

    found = []

    def add(offset, code, label, quote=""):
        quote = " ".join(quote.split())
        if len(quote) > 60:
            quote = quote[:57] + "..."
        found.append((offset, f"{code} {label} on line {line(offset)}" + (f" ({quote})" if quote else "")))

    for code, label, pattern in RULES:
        for match in pattern.finditer(masked):
            add(match.start(), code, label, match.group())

    phrases = {}
    for stretch in runs(masked):
        short = 0
        for i, (offset, words) in enumerate(stretch):
            trio = stretch[max(0, i - 2):i + 1]
            if len(trio) == 3 and len({w[0] for _, w in trio}) == 1:
                add(offset, "RF-01", "repeated opening")
            short = short + 1 if len(words) <= 4 else 0
            if short == 3:  # One flag per run, however long.
                add(trio[0][0], "RF-02", "short sentence run", masked[trio[0][0]:offset + 30])
            for n in range(len(words) - 4):
                phrase = tuple(words[n:n + 5])
                if sum(len(w) >= 5 for w in phrase) >= 3:
                    phrases.setdefault(phrase, []).append(offset)
    reported = set()
    for phrase, places in phrases.items():
        if len(places) > 1 and places[1] not in reported:
            reported.add(places[1])
            add(places[1], "RF-31", f"description reused from line {line(places[0])}", " ".join(phrase))

    clipped = []
    stacked = []

    def close():
        if len(clipped) >= 8:
            add(clipped[0], "RF-16", f"{len(clipped)} clipped lines of dialogue in a row")
        clipped.clear()

    blocks = [(at, p, masked[at:at + len(p)]) for at, p in paragraphs(text)]
    for at, block, plain in blocks:
        size = len(block.split())
        speech = GAP in plain and not _HEADING.fullmatch(block)
        if speech and size <= 5:
            clipped.append(at)
        else:
            close()
        stacked = stacked + [at] if not speech and size <= 5 and GAP not in plain else []
        if len(stacked) == 3:
            add(stacked[0], "RF-15", "stacked short paragraphs")
    close()

    words = len(text.split())
    dashes = [m.start() for m in re.finditer(r"—|(?<=\s)--(?=\s)", text)]
    if len(dashes) >= 3 and len(dashes) * 150 > words:
        add(dashes[0], "RF-28", f"{len(dashes)} em dashes in {words} words, first")

    # The last paragraph before a chapter heading or the end of the text.
    for i, (at, block, plain) in enumerate(blocks):
        last = i + 1 == len(blocks) or bool(_HEADING.match(blocks[i + 1][1]))
        if (last and i and GAP not in plain and len(block.split()) <= 6
                and not _HEADING.match(blocks[i - 1][1])):
            add(at, "RF-30", "curt closing line", block)
    return [flag for _, flag in sorted(found)]


def main():
    from engine import review
    parser = argparse.ArgumentParser(description="Check any prose file. Nothing is changed or saved.")
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    try:
        flags = review(args.file.read_text(encoding="utf8"))
    except (OSError, UnicodeError) as error:
        parser.error(str(error))
    print("\n".join(flags) or "No flags.")
    totals = Counter(flag.split()[0] for flag in flags)
    print(f"\n{len(flags)} flags. " + ", ".join(f"{k} x{n}" for k, n in sorted(totals.items())))


if __name__ == "__main__":
    main()
