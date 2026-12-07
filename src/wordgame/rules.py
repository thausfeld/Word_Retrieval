"""Word rules: cleaning, and deciding when two words count as the same.

Only the raw words are stored, so improving these rules also re-scores history.
"""

IRREGULAR = {
    "children": "child", "feet": "foot", "geese": "goose", "men": "man",
    "mice": "mouse", "teeth": "tooth", "women": "woman", "knives": "knife",
    "leaves": "leaf", "wolves": "wolf", "ran": "run",
}
VOWELS = "aeiou"


def clean(word):
    return " ".join(word.lower().split()).strip(".,!?;:\"'-")


def forms(word):
    """The word plus its likely base forms (singular, or without -ing)."""
    word = clean(word)
    found = {word}
    if word in IRREGULAR:
        found.add(IRREGULAR[word])
    if word.endswith("ies") and len(word) > 4:
        found.add(word[:-3] + "y")                      # berries -> berry
    if word.endswith("es") and word[:-2].endswith(("s", "x", "z", "ch", "sh", "o")):
        if len(word) > 4:
            found.add(word[:-2])                        # boxes -> box
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        found.add(word[:-1])                            # dogs -> dog
    if word.endswith("ing"):
        stem = word[:-3]
        if len(stem) >= 3 and any(c in VOWELS + "y" for c in stem):
            if stem[-1] == stem[-2] and stem[-1] not in VOWELS:
                found.update({stem, stem[:-1]})         # running -> run
            elif (stem[-1] not in VOWELS + "wxy" and stem[-2] in VOWELS
                    and stem[-3] not in VOWELS):
                found.add(stem + "e")                   # baking -> bake
            else:
                found.update({stem, stem + "e"})        # eating -> eat
    return found


def same_word(first, second):
    return bool(forms(first) & forms(second))


def find(word, known):
    """Return the first entry of known that is the same word, else None."""
    return next((k for k in known if same_word(word, k)), None)


def unique(words):
    kept = []
    for word in words:
        if find(word, kept) is None:
            kept.append(word)
    return kept
