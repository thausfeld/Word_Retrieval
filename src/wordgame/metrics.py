"""Pure calculations. No database and no screens."""
from statistics import mean, median

from . import rules

GO_TO_MIN_ROUNDS = 3
GO_TO_SHARE = 0.6


def score(heard, game, prompt):
    """heard: [(text, offset_seconds, confirmed)] in spoken order.

    Returns [(word, offset, position)] that count: confirmed, fits, not a repeat.
    """
    counted = []
    for position, (text, offset, confirmed) in enumerate(heard):
        word = rules.clean(text)
        if not confirmed or len(word) < 2 or not game.fits(word, prompt):
            continue
        if rules.find(word, [c[0] for c in counted]) is None:
            counted.append((word, offset, position))
    return counted


def timing(counted, duration_s):
    """Pauses are measured from the start of one counted word to the next."""
    gaps = [b[1] - a[1] for a, b in zip(counted, counted[1:])]
    return {
        "pauses": [(a[0], b[0], b[1] - a[1])
                   for a, b in zip(counted, counted[1:])],
        "count": len(counted),
        "per_minute": len(counted) * 60 / duration_s,
        "average_pause": mean(gaps) if gaps else None,
        "median_pause": median(gaps) if gaps else None,
        "longest_pause": max(gaps) if gaps else None,
    }


def trend(values, window=5):
    """(recent average, average of the rounds before them, how many before).

    None until there is at least one round before the recent window.
    """
    if len(values) <= window:
        return None
    previous = values[max(0, len(values) - 2 * window):len(values) - window]
    return mean(values[-window:]), mean(previous), len(previous)


def novelty(words, earlier_rounds):
    """Compare this round's words with earlier rounds of the same prompt."""
    seen = rules.unique(w for round_words in earlier_rounds for w in round_words)
    new = [w for w in words if rules.find(w, seen) is None]
    def times_said(word):
        return sum(rules.find(word, r) is not None for r in earlier_rounds)

    repeated = sorted(
        ((w, times_said(w)) for w in words if w not in new),
        key=lambda item: -item[1])
    go_to = []
    if len(earlier_rounds) >= GO_TO_MIN_ROUNDS:
        for word in seen:
            if times_said(word) / len(earlier_rounds) >= GO_TO_SHARE:
                go_to.append(word)
    compared = bool(earlier_rounds) and bool(words)
    return {
        "earlier_rounds": len(earlier_rounds),
        "new_words": new,
        "repeated_words": repeated,  # (word, earlier rounds that had it)
        "repeat_rate": (len(words) - len(new)) / len(words) if compared else None,
        "go_to_words": go_to,
        "lifetime_total": len(rules.unique(seen + list(words))),
    }
