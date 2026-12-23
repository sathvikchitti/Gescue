from dataclasses import dataclass
from math import ceil, dist
from statistics import median

import numpy as np


# Each pair of digits is a point on a 5-by-7 grid. Slashes mark pen lifts.
GLYPHS = {
    "A": ("062046/1444", "0610203046/1343"),
    "B": ("06004041423202/024344453606", "06001030413203/033344453606"),
    "C": ("401001051646", "4130000105163544"), "D": ("06002041452506", "0006/0010304145341606"),
    "E": ("40000646/0333", "0040/0006/0333/0646"), "F": ("060040/0333",),
    "G": ("4010010516464323", "41300001051635444323"), "H": ("0006/4046/0343",),
    "I": ("0040/2026/0646", "2026"), "J": ("4045351605", "0040/4045351605"),
    "K": ("0006/400346",), "L": ("000646",),
    "M": ("0600234046", "0600214046"), "N": ("06004640",),
    "O": ("103041453616050110", "2030414435261504011020"),
    "P": ("06003041423303", "0006/003041423303", "06003041433202"),
    "Q": ("103041453616050110/2446", "2030414435261504011020/3546"),
    "R": ("06003041423303/2346", "0006/003041423303/2346", "06003041433202/2246"),
    "S": ("401001123345361606", "401001022334453606"), "T": ("0040/2026",),
    "U": ("000516364540", "00041526354440"), "V": ("002640",),
    "W": ("0016233640", "0016213640"), "X": ("0046/4006",),
    "Y": ("002340/2326", "002240/2226"), "Z": ("00400646", "00400646/1333"),
}
DIGITS_AND_SYMBOLS = {
    "0": ("103041453616050110", "103041453616050110/4105"),
    "1": ("112026", "112026/0646", "2026"),
    "2": ("01103142430446", "0110314233050646"),
    "3": ("00304142233344453616",),
    "4": ("300343/4046", "300343434046"),
    "5": ("400002324344351606",),
    "6": ("4010010405364544331304",),
    "7": ("004026", "004026/1343"),
    "8": ("103041422313021110/13233344453616050413",),
    "9": ("441313020110304144352606",),
    "-": ("0343",), "_": ("0646",), "/": ("4006",),
    "+": ("0343/2026",), "?": ("01103142432324/2626",),
    "!": ("2024/2626",), ",": ("2516",),
}


@dataclass(frozen=True)
class Match:
    choices: tuple[str, ...]
    needs_review: bool = False


def sample(strokes, stretch=1.0, slant=0.0):
    if slant:
        strokes = [[(x + slant * y, y) for x, y in stroke] for stroke in strokes]
    points = [point for stroke in strokes for point in stroke]
    if not points:
        return ()
    left = min(point[0] for point in points)
    top = min(point[1] for point in points)
    width = max(point[0] for point in points) - left
    height = max(point[1] for point in points) - top
    scale = max(width * stretch, height)
    if scale <= 0:
        return ()
    sampled = []
    for stroke in strokes:
        if not stroke:
            continue
        normalized = [
            ((x - left - width / 2) * stretch / scale, (y - top - height / 2) / scale)
            for x, y in stroke
        ]
        sampled.append(normalized[0])
        for start, end in zip(normalized, normalized[1:]):
            steps = max(1, ceil(dist(start, end) / 0.07))
            sampled.extend((start[0] + (end[0] - start[0]) * i / steps,
                            start[1] + (end[1] - start[1]) * i / steps)
                           for i in range(1, steps + 1))
    return tuple({(round(x, 2), round(y, 2)) for x, y in sampled})


def decode(glyph):
    return [[(int(stroke[i]), int(stroke[i + 1])) for i in range(0, len(stroke), 2)]
            for stroke in glyph.split("/")]


TEMPLATES = {
    letter: [(np.asarray(sample(decode(glyph), stretch, slant)), penalty)
             for glyph in variants
             for stretch, slant, penalty in (
                 (1.0, 0.0, 0.0), (0.72, 0.0, 0.003), (1.42, 0.0, 0.003),
                 (1.0, -0.19, 0.002), (1.0, 0.19, 0.002))]
    for letter, variants in (GLYPHS | DIGITS_AND_SYMBOLS).items()
}


def recognize(strokes, aspect=1.0, numeric=False):
    match = match_character(strokes, aspect, numeric)
    return list(match.choices) if match else []


def match_character(strokes, aspect, numeric):
    points = [(x, y) for stroke in strokes for x, y in stroke]
    if not points:
        return None
    if max(max(p[i] for p in points) - min(p[i] for p in points)
           for i in (0, 1)) < 0.035:
        return Match((".",)) if numeric and len(strokes) == 1 else None
    trace = np.asarray(sample([[(x * aspect, y) for x, y in stroke] for stroke in strokes]))

    def distance(target):
        delta = trace[:, None, :] - target[None, :, :]
        squared = np.sum(delta * delta, axis=2)
        missing = squared.min(axis=0)
        added = squared.min(axis=1)
        # Keep a missing bar or tail visible in the score despite a large matching outline.
        return float(missing.mean() + added.mean() + 0.12 * missing.max())

    scores = {
        letter: min(distance(shape) + penalty for shape, penalty in TEMPLATES[letter])
        for letter in (DIGITS_AND_SYMBOLS if numeric else GLYPHS)
    }
    choices = tuple(sorted(scores, key=scores.get)[:3])
    best, second = (scores[letter] for letter in choices[:2])
    if best > 0.065:
        return None
    return Match(choices, best > 0.022 or second - best < max(0.0035, best * 0.30))


def recognize_line(strokes, aspect, numeric=False):
    return [list(match.choices) for match in scan_line(strokes, aspect, numeric)]


def scan_line(strokes, aspect, numeric=False):
    """Group overlapping strokes into letters, then read the line left to right."""
    spans = []
    for stroke in strokes:
        if not stroke:
            continue
        xs = [point[0] for point in stroke]
        ys = [point[1] for point in stroke]
        if not numeric and max((max(xs) - min(xs)) * aspect, max(ys) - min(ys)) < 0.023:
            continue
        spans.append((min(xs), max(xs), stroke))
    groups = []
    for left, right, stroke in sorted(spans, key=lambda span: span[0]):
        if groups and (groups[-1][1] - left
                       >= min(0.012, min(groups[-1][1] - groups[-1][0], right - left) * 0.17)):
            start, end, grouped = groups[-1]
            groups[-1] = (start, max(end, right), grouped + [stroke])
        else:
            groups.append((left, right, [stroke]))

    if not groups:
        return []
    word_gap = max(0.055, median(right - left for left, right, _ in groups) * 0.9)
    line = []
    previous_right = None
    for left, right, grouped in groups:
        match = match_character(grouped, aspect, numeric)
        if match is None:
            return []
        if previous_right is not None and left - previous_right > word_gap:
            line.append(Match((" ",)))
        line.append(match)
        previous_right = right
    return line
