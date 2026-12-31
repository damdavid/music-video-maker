"""Lyrics to mouth shapes: a word's spelling becomes the sounds a face shows, spread over the time the word is sung. Only numpy.

Spelling is not pronunciation, so this aims at what can be seen: lips that close on m, b and p, teeth on the lip for f and v,
round lips for oo and w, and long vowels that hold the note. Letters from other languages fall back to their plain Latin ones.
"""

import re
import unicodedata

import numpy as np

# What each sound does to the face, as amounts of facial muscle (see assets.UNITS); "tongue" lifts its tip.
SHAPES: dict[str, dict[str, float]] = {
    "M": {"mouth-compression": 0.95},
    "F": {"mouth-elevation": 0.45, "mouth-compression": 0.25},
    "AA": {"mouth-open": 0.62},
    "AE": {"mouth-open": 0.42, "mouth-retraction": 0.4},
    "UH": {"mouth-open": 0.34},
    "EE": {"mouth-open": 0.08, "mouth-retraction": 0.55, "mouth-upward-retraction": 0.32},
    "IH": {"mouth-open": 0.17, "mouth-retraction": 0.3, "mouth-parling": 0.2},
    "OH": {"mouth-open": 0.4, "mouth-pursing": 0.5, "mouth-protusion": 0.1},
    "OO": {"mouth-open": 0.1, "mouth-pursing": 0.9},
    "R": {"mouth-open": 0.12, "mouth-pursing": 0.45},
    "L": {"mouth-open": 0.2, "mouth-parling": 0.15, "tongue": 1.0},
    "TH": {"mouth-open": 0.14, "mouth-parling": 0.2, "tongue": 0.8},
    "T": {"mouth-open": 0.1, "mouth-parling": 0.3, "tongue": 0.7},
    "S": {"mouth-parling": 0.42, "mouth-retraction": 0.2},
    "SH": {"mouth-parling": 0.2, "mouth-protusion": 0.32},
    "K": {"mouth-open": 0.2},
}
UNITS = tuple(dict.fromkeys(u for s in SHAPES.values() for u in s))
VOWELS = {"AA", "AE", "UH", "EE", "IH", "OH", "OO"}
# Common sung words that aren't said as they are spelled.
WORDS = {
    "i": "AA EE", "a": "UH", "the": "TH UH", "you": "OO", "your": "OH R", "are": "AA R", "our": "AA OO R", "to": "T OO", "too": "T OO", "two": "T OO", "do": "T OO",
    "who": "OO", "eye": "AA EE", "eyes": "AA EE S", "love": "L UH F", "loved": "L UH F T", "come": "K UH M", "some": "S UH M", "one": "OO UH T", "once": "OO UH S",
    "done": "T UH T", "gone": "K OH T", "of": "UH F", "was": "OO UH S", "what": "OO UH T", "were": "OO R", "where": "OO AE R", "there": "TH AE R", "their": "TH AE R",
    "they": "TH AE EE", "have": "AE F", "give": "K IH F", "live": "L IH F", "said": "S AE T", "says": "S AE S", "been": "M IH T", "be": "M EE", "me": "M EE", "he": "EE",
    "she": "SH EE", "we": "OO EE", "my": "M AA EE", "by": "M AA EE", "why": "OO AA EE", "cry": "K R AA EE", "fly": "F L AA EE", "sky": "S K AA EE", "try": "T R AA EE",
    "heart": "AA R T", "hearts": "AA R T S", "know": "T OH", "now": "T AA OO", "how": "AA OO", "down": "T AA OO T", "world": "OO R L T", "through": "TH R OO",
    "though": "TH OH", "enough": "IH T UH F", "again": "UH K AE T", "gonna": "K UH T UH", "wanna": "OO AA T UH", "oh": "OH", "ooh": "OO", "ah": "AA", "yeah": "EE AE",
    "la": "L AA", "na": "T AA", "hey": "AE EE", "no": "T OH", "so": "S OH", "go": "K OH", "only": "OH T L EE", "every": "AE F R EE", "people": "M EE M L",
    "blood": "M L UH T", "door": "T OH R", "could": "K OO T", "would": "OO OO T", "should": "SH OO T", "die": "T AA EE", "goodbye": "K OO T M AA EE", "body": "M AA T EE",
    "baby": "M AE EE M EE", "ever": "AE F R", "never": "T AE F R", "over": "OH F R", "forever": "F R AE F R", "alone": "UH L OH T", "all": "OH L", "always": "OH L OO AE EE S",
}
# Spellings to sounds, the longest first; "" is silent. `^` is the start of the word and `$` its end.
RULES = [
    ("^kn", "T"), ("^wr", "R"), ("^gh", "K"), ("^y", "EE"), ("^wh", "OO"), ("ire$", "AA EE R"), ("are$", "AE R"), ("ore$", "OH R"),
    ("eigh", "AE EE"), ("ough", "OH"), ("augh", "OH"), ("tion", "SH UH T"), ("sion", "SH UH T"), ("igh", "AA EE"), ("tch", "SH"), ("dge", "SH"), ("ing$", "IH T"),
    ("ture", "SH R"), ("ies$", "EE S"), ("ied$", "EE T"), ("les$", "UH L S"), ("le$", "UH L"), ("re$", "R"), ("ed$", "T"), ("ey$", "EE"), ("es$", "S"),
    ("ee", "EE"), ("ea", "EE"), ("oo", "OO"), ("ou", "AA OO"), ("ow$", "OH"), ("ow", "AA OO"), ("oa", "OH"), ("oi", "OH EE"), ("oy", "OH EE"), ("ai", "AE EE"),
    ("ay", "AE EE"), ("au", "OH"), ("aw", "OH"), ("ew", "OO"), ("ue", "OO"), ("ui", "OO"), ("ie", "EE"), ("ar", "AA R"), ("or", "OH R"), ("er", "R"), ("ir", "R"), ("ur", "R"),
    ("al", "OH L"), ("mb$", "M"), ("ph", "F"), ("sh", "SH"), ("ch", "SH"), ("th", "TH"), ("ck", "K"), ("qu", "K OO"), ("ng", "T"), ("nk", "T K"), ("gh", ""), ("wh", "OO"),
    ("y$", "EE"), ("e$", ""),
    ("b", "M"), ("p", "M"), ("m", "M"), ("f", "F"), ("v", "F"), ("w", "OO"), ("l", "L"), ("r", "R"), ("t", "T"), ("d", "T"), ("n", "T"), ("s", "S"), ("z", "S"), ("x", "K S"),
    ("c", "K"), ("k", "K"), ("g", "K"), ("q", "K"), ("j", "SH"), ("h", ""), ("y", "IH"), ("a", "AE"), ("e", "AE"), ("i", "IH"), ("o", "AA"), ("u", "UH"),
]
LONG = {"a": "AE EE", "i": "AA EE", "o": "OH", "u": "OO", "e": "EE", "y": "AA EE"}
CONSONANT_S = 0.085  # sung consonants stay short however long the note is


def sounds(word: str) -> list[str]:
    """The visible sounds of a word, in order."""
    plain = unicodedata.normalize("NFKD", word.lower())
    w = re.sub(r"[^a-z]", "", plain)
    if not w:
        # A script this can't read still moves the mouth, once per letter up to a few.
        n = min(sum(c.isalpha() for c in word), 6)
        return [("AA", "T", "IH", "M", "OH", "T")[i] for i in range(n)]
    if w in WORDS:
        return WORDS[w].split()
    if re.fullmatch(r"(.)\1+", w):  # "mmm"
        w = w[0]
        return _letter(w) or ["UH"]
    w = re.sub(r"(.)\1{2,}", r"\1", w)
    out, i = [], 0
    while i < len(w):
        magic = re.match(r"([aiouey])([bcdfgklmnpstvz])e(s?)$", w[i:])  # time, home, takes
        if magic:
            out += LONG[magic[1]].split() + (["S"] if magic[2] == "c" else _letter(magic[2])) + (["S"] if magic[3] else [])
            break
        for spelt, said in RULES:
            body = spelt.strip("^$")
            if w.startswith(body, i) and (spelt[0] != "^" or i == 0) and (spelt[-1] != "$" or i + len(body) == len(w)):
                out += said.split()
                i += len(body)
                break
        else:
            i += 1
    if not VOWELS & set(out) and "R" not in out:
        out = out[:1] + ["UH"] + out[1:]
    return [s for k, s in enumerate(out) if k == 0 or s != out[k - 1]]


def _letter(letter: str) -> list[str]:
    return next(said.split() for spelt, said in RULES if spelt == letter)


def timed(word: str, start: float, end: float) -> list[tuple[float, float, str]]:
    """(from, to, sound) for a sung word: consonants are quick and the vowels hold the note."""
    said = sounds(word)
    if not said or end <= start:
        return []
    room = end - start
    share = {k: 1.0 for k, s in enumerate(said) if s in VOWELS} or {k: 1.0 for k, s in enumerate(said) if s in ("R", "M")} or {0: 1.0}
    for k in list(share):
        if k - 1 in share and share[k - 1] == 1.0:  # a glide such as "eye": most of the note is on its first half
            share[k] = 0.35
    quick = min(CONSONANT_S, 0.6 * room / len(said))
    long = room - quick * (len(said) - len(share))
    total = sum(share.values())
    out, t = [], start
    for k, s in enumerate(said):
        d = long * share[k] / total if k in share else quick
        out.append((t, t + d, s))
        t += d
    return out


def track(words: list[dict], t: np.ndarray, fps: float) -> dict[str, np.ndarray]:
    """Muscle amounts per frame for sung words ({text, start, end}, in seconds), blended as one sound runs into the next."""
    if not len(t):
        return {u: np.zeros(0) for u in UNITS}
    lead = 0.035  # lips are in place just before the sound
    fine = 4  # sampled finer than the frames, so a quick "p" between two frames still shows
    tt = (t[:, None] + np.arange(fine) / fine / fps + lead).ravel()
    grid = {u: np.zeros(len(tt)) for u in UNITS}
    shut = np.zeros(len(tt))
    for w in words:
        if w["end"] < tt[0] - 1 or w["start"] > tt[-1] + 1:
            continue
        for a, b, s in timed(w["text"], w["start"], w["end"]):
            i, j = np.searchsorted(tt, (a, b))
            if i == len(tt) or j == 0:
                continue
            j = max(j, i + 1)
            swell = 0.8 + 0.2 * np.sin(np.pi * np.clip((tt[i:j] - a) / max(b - a, 1e-3), 0, 1)) if s in VOWELS else 1.0
            for u in UNITS:
                grid[u][i:j] = SHAPES[s].get(u, 0.0) * swell
            shut[i:j] = s in ("M", "F")
    width = max(3, int(round(0.05 * fps * fine)) | 1)
    kernel = np.hanning(width + 2)[1:-1]
    kernel /= kernel.sum()
    blend = lambda x: np.convolve(np.pad(x, width // 2, mode="edge"), kernel, "valid")
    # Lips that must meet do meet: a closed sound is not averaged away by the open ones beside it.
    closed = np.clip(blend(shut) * 1.8, 0, 1)
    out = {}
    for u in UNITS:
        x = blend(grid[u])
        if u in ("mouth-compression", "mouth-elevation"):
            x = np.maximum(x, grid[u])
        elif u != "tongue":
            x = x * (1 - closed)
        out[u] = x.reshape(len(t), fine).mean(1)
    return out
