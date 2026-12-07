"""Game definitions. To add a game, add an entry to GAMES."""
from dataclasses import dataclass
from typing import Callable

DURATIONS = (30, 60, 90)
DEFAULT_DURATION = 60
INPUT_METHODS = ("speech", "typed")


@dataclass(frozen=True)
class Game:
    key: str                          # stored in the database; never rename
    title: str
    prompts: tuple
    fits: Callable[[str, str], bool]  # (word, prompt) -> automatic check


def _starts_with(word, prompt):
    return word.startswith(prompt.lower())


def _any_word(word, prompt):
    return True  # you judge category fit on the review screen


GAMES = {
    game.key: game
    for game in (
        # Q, X and Z are left out of random picks but can still be chosen.
        Game("letter", "Letters", tuple("ABCDEFGHIJKLMNOPRSTUVWY"), _starts_with),
        Game("category", "Categories", (
            "animals", "foods", "clothing", "furniture", "tools", "vehicles",
            "sports", "jobs", "fruits", "vegetables", "kitchen", "weather",
            "school", "music", "body", "cities", "countries", "drinks",
        ), _any_word),
    )
}
