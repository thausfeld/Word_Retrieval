"""What the screens call. Screens should not use storage or metrics directly."""
import random
from statistics import mean

from . import metrics, rules
from .games import DURATIONS, GAMES, INPUT_METHODS

AVOID_RECENT = 5


class GameService:
    def __init__(self, storage, rng=None):
        self.storage = storage
        self.rng = rng or random.Random()

    def pick_prompt(self, game_key):
        recent = set(self.storage.recent_prompts(game_key, AVOID_RECENT))
        return self.rng.choice(
            [p for p in GAMES[game_key].prompts if p not in recent])

    def save_round(self, game_key, prompt, duration_s, input_method, heard):
        if game_key not in GAMES:
            raise ValueError(f"Unknown game: {game_key}")
        if duration_s not in DURATIONS:
            raise ValueError(f"Duration must be one of {DURATIONS}")
        if input_method not in INPUT_METHODS:
            raise ValueError(f"Input must be one of {INPUT_METHODS}")
        return self.storage.add_round(
            game_key, prompt, duration_s, input_method, heard)

    def confirm_round(self, round_id, rejected_positions=()):
        self.storage.confirm(round_id, rejected_positions)
        self._store_stats(round_id)

    def export_backup(self):
        return self.storage.export_bytes()

    def import_backup(self, data):
        rounds = self.storage.import_bytes(data)
        self.recalculate()
        return rounds

    def recalculate(self):
        """Rebuild stored metrics, e.g. after the scoring rules change."""
        for game_key in GAMES:
            for round_id in self.storage.reviewed_round_ids(game_key):
                self._store_stats(round_id)

    def _store_stats(self, round_id):
        report = self.report(round_id)
        counted = self._counted(round_id)
        new = set(report["new_words"])
        self.storage.save_stats(
            round_id, report, [p for _, _, p in counted],
            {p for w, _, p in counted if w in new})

    def _counted(self, round_id):
        game_key, prompt, *_ = self.storage.round(round_id)
        return metrics.score(
            self.storage.words(round_id), GAMES[game_key], prompt)

    def report(self, round_id):
        game_key, prompt, duration_s, _, reviewed = self.storage.round(round_id)
        if not reviewed:
            raise ValueError("Confirm the words before running the report.")
        counted = self._counted(round_id)
        words = [w for w, *_ in counted]
        earlier = [
            [w for w, *_ in self._counted(i)]
            for i in self.storage.reviewed_round_ids(game_key, prompt, round_id)
        ]
        return {"words": words,
                **metrics.timing(counted, duration_s),
                **metrics.novelty(words, earlier)}

    def trends(self, game_key):
        """Stored metrics grouped by duration and input method (never mixed)."""
        groups = {}
        for row in self.storage.progress_rows(game_key):
            groups.setdefault(
                (row["duration_s"], row["input_method"]), []).append(row)
        result = []
        for (duration, method), rows in sorted(groups.items()):
            by_prompt = {}
            for row in rows:
                by_prompt.setdefault(row["prompt"], []).append(row)
            prompts = []
            for prompt, items in by_prompt.items():
                pauses = [r["median_pause"] for r in items
                          if r["median_pause"] is not None]
                prompts.append((prompt, len(items),
                                mean(r["word_count"] for r in items),
                                mean(pauses) if pauses else None))
            prompts.sort(key=lambda item: item[2])
            pauses = [r["median_pause"] for r in rows
                      if r["median_pause"] is not None]
            result.append({
                "pause_trend": metrics.trend(pauses),
                "duration_s": duration, "input_method": method, "rounds": rows,
                "trend": metrics.trend([r["word_count"] for r in rows]),
                "prompts": prompts})
        return result

    def repeated_words(self, game_key, limit=15):
        """Words said in two or more rounds of the same prompt.

        Returns [(word, prompt, rounds_with_word, rounds_for_prompt)], the
        words you return to most often first.
        """
        per_prompt = {}
        for round_id in self.storage.reviewed_round_ids(game_key):
            prompt = self.storage.round(round_id)[1]
            per_prompt.setdefault(prompt, []).append(
                [w for w, *_ in self._counted(round_id)])
        found = []
        for prompt, rounds in per_prompt.items():
            for word in rules.unique(w for r in rounds for w in r):
                hits = sum(rules.find(word, r) is not None for r in rounds)
                if hits >= 2:
                    found.append((word, prompt, hits, len(rounds)))
        found.sort(key=lambda f: (-f[2] / f[3], -f[2], f[1], f[0]))
        return found[:limit]

    def history(self, game_key, duration_s, input_method):
        """Timing results over time, for one duration and input method only."""
        results = []
        for round_id in self.storage.reviewed_round_ids(game_key):
            _, prompt, duration, method, _ = self.storage.round(round_id)
            if (duration, method) == (duration_s, input_method):
                results.append({
                    "round_id": round_id, "prompt": prompt,
                    **metrics.timing(self._counted(round_id), duration)})
        return results
