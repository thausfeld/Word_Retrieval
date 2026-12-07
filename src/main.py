"""Screens only. Rules and data go through wordgame.service."""
import asyncio
import os
import time
import traceback
from datetime import date
from pathlib import Path

import flet as ft
import flet_audio_recorder as far

import speech
from wordgame.games import DEFAULT_DURATION, DURATIONS, GAMES
from wordgame.service import GameService
from wordgame.storage import Storage

RANDOM = "Random"


def seconds_text(value):
    return "n/a" if value is None else f"{value:.1f} s"


class App:
    def __init__(self, page):
        self.page = page
        folder = Path(os.getenv("FLET_APP_STORAGE_DATA", "."))
        self.service = GameService(Storage(folder / "words.db"))
        self.audio = bytearray()
        self.recorder = far.AudioRecorder(
            on_stream=lambda e: self.audio.extend(e.chunk))
        self.recognizer = None
        self.game_key = "letter"
        page.scroll = ft.ScrollMode.AUTO

    def show(self, *controls):
        self.page.controls.clear()
        self.page.add(ft.SafeArea(content=ft.Column(list(controls))))
        self.page.update()

    def title(self, text):
        return ft.Text(text, size=26)

    def name(self, prompt):
        if self.game_key == "letter":
            return f"Letter {prompt}"
        return prompt.capitalize()

    def home(self, e=None, message=""):
        self.show(self.title("Word Retrieval"),
                  ft.Button("Letter game", on_click=self.letter_setup),
                  ft.Button("Category game", on_click=self.category_setup),
                  ft.Button("Insights", on_click=self.insights_home),
                  ft.Text(message),
                  ft.Button("Back up history", on_click=self.export),
                  ft.Button("Restore from backup", on_click=self.ask_restore))

    def letter_setup(self, e=None):
        self.setup("letter", "Letter", "ABCDEFGHIJKLMNOPQRSTUVWXYZ")

    def category_setup(self, e=None):
        self.setup("category", "Category", sorted(GAMES["category"].prompts))

    def setup(self, game_key, label, choices):
        self.game_key = game_key
        self.choice = ft.Dropdown(
            label=label, value=RANDOM,
            options=[ft.dropdown.Option(x) for x in [RANDOM, *choices]])
        self.duration = ft.RadioGroup(
            value=str(DEFAULT_DURATION),
            content=ft.Row([ft.Radio(value=str(d), label=f"{d} s")
                            for d in DURATIONS]))
        self.typing = ft.Switch(label="Type instead of speaking", value=False)
        self.show(self.title(GAMES[game_key].title), self.choice,
                  self.duration, self.typing,
                  ft.Button("Start", on_click=self.start),
                  ft.Button("Back", on_click=self.home))

    async def export(self, e):
        try:
            path = await ft.FilePicker().save_file(
                file_name=f"word-retrieval-{date.today()}.db",
                src_bytes=self.service.export_backup())
            self.home(message="Backup saved." if path else "Backup cancelled.")
        except Exception:
            self.error()

    def ask_restore(self, e):
        self.show(self.title("Restore from backup"),
                  ft.Text("This replaces ALL history on this phone with the "
                          "history in the file you choose."),
                  ft.Button("Choose backup file", on_click=self.restore),
                  ft.Button("Cancel", on_click=self.home))

    async def restore(self, e):
        try:
            files = await ft.FilePicker().pick_files(with_data=True)
            if not files or not files[0].bytes:
                self.home(message="Nothing was restored.")
                return
            rounds = self.service.import_backup(files[0].bytes)
            self.home(message=f"Restored {rounds} rounds.")
        except ValueError as problem:
            self.home(message=str(problem))
        except Exception:
            self.error()

    def insights_home(self, e=None):
        self.show(self.title("Insights"),
                  ft.Button("Letter game insights",
                            on_click=lambda e: self.insights("letter")),
                  ft.Button("Category game insights",
                            on_click=lambda e: self.insights("category")),
                  ft.Button("Back", on_click=self.home))

    def bar(self, label, value, biggest, note, label_width=90, color=None):
        width = 4 + 160 * value / biggest if biggest else 4
        return ft.Row([ft.Text(label, width=label_width),
                       ft.Container(width=width, height=12,
                                    bgcolor=color or ft.Colors.BLUE),
                       ft.Text(note)])

    def pause_bars(self, pauses):
        """One bar per pause. Pauses run from the start of one word to the next."""
        if not pauses:
            return []
        longest = max(gap for *_, gap in pauses)
        items = [ft.Text("Pauses between words (start to start):", size=18)]
        for before, after, gap in pauses:
            items.append(self.bar(
                f"{before[:8]} > {after[:8]}", gap, longest, f"{gap:.1f} s",
                label_width=150,
                color=ft.Colors.RED if gap == longest else None))
        return items

    def insights(self, game_key):
        try:
            groups = self.service.trends(game_key)
            repeated = self.service.repeated_words(game_key)
        except Exception:
            self.error()
            return
        items = [self.title(f"{game_key.capitalize()} game insights")]
        if not groups:
            items.append(ft.Text("No confirmed rounds yet."))
        for g in groups:
            how = "speaking" if g["input_method"] == "speech" else "typing"
            rounds = g["rounds"]
            items.append(ft.Text(
                f"{g['duration_s']} seconds, {how}: {len(rounds)} rounds",
                size=20))
            if g["trend"]:
                recent, before, n = g["trend"]
                items.append(ft.Text(
                    f"Words per round: {recent:.1f} in the last 5, "
                    f"{before:.1f} in the {n} before."))
            else:
                items.append(ft.Text("Trend appears after 6 rounds."))
            last = rounds[-10:]
            biggest = max(r["word_count"] for r in last)
            items.append(ft.Text("Recent rounds (oldest first):"))
            for r in last:
                repeat = ("" if r["repeat_rate"] is None
                          else f", {r['repeat_rate']:.0%} repeats")
                items.append(self.bar(r["prompt"][:12], r["word_count"],
                                      biggest, f"{r['word_count']} words{repeat}"))
            paused = [r for r in last if r["median_pause"] is not None]
            if paused:
                if g["pause_trend"]:
                    recent, before, n = g["pause_trend"]
                    items.append(ft.Text(
                        f"Median pause: {recent:.1f} s in the last 5, "
                        f"{before:.1f} s in the {n} before (lower is faster)."))
                items.append(ft.Text("Typical pause per round (median):"))
                biggest_pause = max(r["median_pause"] for r in paused)
                for r in paused:
                    items.append(self.bar(
                        r["prompt"][:12], r["median_pause"], biggest_pause,
                        f"{r['median_pause']:.1f} s, longest "
                        f"{r['longest_pause']:.1f} s"))
            items.append(ft.Text("By " + ("letter" if game_key == "letter"
                                          else "category") + " (fewest words first):"))
            for prompt, count, average, pause in g["prompts"][:10]:
                pause_text = "" if pause is None else f", pause {pause:.1f} s"
                items.append(ft.Text(
                    f"   {prompt}: {average:.1f} words over {count} "
                    f"rounds{pause_text}"))
        items.append(ft.Text("Words you keep coming back to", size=20))
        if repeated:
            items += [ft.Text(f"   {word} ({prompt}): {hits} of {total} rounds")
                      for word, prompt, hits, total in repeated]
        else:
            items.append(ft.Text("None yet. Words appear once said in 2 rounds."))
        items.append(ft.Button("Back", on_click=self.insights_home))
        self.show(*items)

    def error(self):
        details = traceback.format_exc()
        self.show(self.title("Something went wrong"),
                  ft.Text(details, selectable=True),
                  ft.Button("Back", on_click=self.home))

    async def start(self, e):
        prompt = self.choice.value
        if not prompt or prompt == RANDOM:
            prompt = self.service.pick_prompt(self.game_key)
        duration = int(self.duration.value)
        try:
            if self.typing.value:
                heard, method = await self.typed_round(prompt, duration), "typed"
            else:
                heard, method = await self.spoken_round(prompt, duration), "speech"
            if heard is None:
                return
            if not heard:
                self.home(message="No words were captured, so nothing was saved.")
                return
            round_id = self.service.save_round(
                self.game_key, prompt, duration, method, heard)
            self.review(round_id, prompt, heard)
        except Exception:
            self.error()

    async def countdown(self, label, duration):
        end = time.monotonic() + duration
        while (left := end - time.monotonic()) > 0:
            label.value = f"{int(left) + 1} seconds left"
            self.page.update()
            await asyncio.sleep(min(left, 0.2))

    async def spoken_round(self, prompt, duration):
        if not await self.recorder.has_permission():
            self.home(message="Microphone permission is required to speak.")
            return None
        status = ft.Text("Getting ready...", size=20)
        self.show(self.title(self.name(prompt)), status)
        loop = asyncio.get_running_loop()

        def progress(text):
            status.value = text
            self.page.update()

        if not speech.model_ready():
            progress("Downloading the speech model. Keep the app open.")
            await asyncio.to_thread(
                speech.download_model,
                lambda text: loop.call_soon_threadsafe(progress, text))
        if self.recognizer is None:
            progress("Loading the speech model...")
            self.recognizer = await asyncio.to_thread(speech.load_recognizer)
        self.audio.clear()
        await self.recorder.start_recording(
            configuration=far.AudioRecorderConfiguration(
                encoder=far.AudioEncoder.PCM16BITS,
                sample_rate=speech.SAMPLE_RATE, channels=1))
        await self.countdown(status, duration)
        await self.recorder.stop_recording()
        await asyncio.sleep(0.5)  # let the last audio chunks arrive
        progress("Transcribing...")
        samples = speech.pcm16_to_floats(bytes(self.audio))
        self.audio.clear()  # audio is never saved
        return await asyncio.to_thread(
            speech.transcribe, self.recognizer, samples)

    async def typed_round(self, prompt, duration):
        heard = []
        status = ft.Text(size=20)
        said = ft.Text()
        began = time.monotonic()

        async def add(e):
            word = (field.value or "").strip()
            offset = time.monotonic() - began
            if word and offset <= duration:
                heard.append((word, offset))
                said.value = ", ".join(w for w, _ in heard)
            field.value = ""
            self.page.update()
            await field.focus()

        field = ft.TextField(label="Type a word, then press Enter",
                             autofocus=True, on_submit=add)
        self.show(self.title(self.name(prompt)), status, field, said)
        await self.countdown(status, duration)
        return heard

    def review(self, round_id, prompt, heard):
        game = GAMES[self.game_key]
        boxes = []
        for word, offset in heard:
            word_ok = len(word) > 1 and game.fits(word.lower(), prompt)
            note = "" if word_ok else "  (won't count)"
            boxes.append(ft.Checkbox(label=f"{word}{note}", value=True))

        def done(e):
            try:
                self.service.confirm_round(
                    round_id, [i for i, box in enumerate(boxes) if not box.value])
                self.report(round_id, prompt)
            except Exception:
                self.error()

        self.show(self.title("Check the words"),
                  ft.Text("Untick any word you did not say."
                          if self.game_key == "letter" else
                          "Untick any word you did not say, or that does "
                          f"not belong in {prompt}."),
                  *boxes, ft.Button("Confirm", on_click=done))

    def report(self, round_id, prompt):
        r = self.service.report(round_id)
        lines = [
            f"Words counted: {r['count']}",
            f"Words per minute: {r['per_minute']:.1f}",
            f"Average pause: {seconds_text(r['average_pause'])}",
            f"Median pause: {seconds_text(r['median_pause'])}",
            f"Longest pause: {seconds_text(r['longest_pause'])}",
        ]
        if r["earlier_rounds"]:
            lines.append(f"New words: {len(r['new_words'])} of {r['count']}")
            if r["repeat_rate"] is not None:
                lines.append(f"Repeat rate: {r['repeat_rate']:.0%}")
        else:
            lines.append("First round for this one, nothing to compare yet.")
        lines.append(f"Different words ever for {prompt}: {r['lifetime_total']}")
        if r["repeated_words"]:
            lines.append("Repeated words (earlier rounds that had each):")
            lines += [f"   {word}: {times} of {r['earlier_rounds']}"
                      for word, times in r["repeated_words"]]
        if r["go_to_words"]:
            lines.append("Go-to words: " + ", ".join(r["go_to_words"]))
        self.show(self.title(f"{self.name(prompt)} report"),
                  *[ft.Text(line, size=18) for line in lines],
                  *self.pause_bars(r["pauses"]),
                  ft.Text("Counted: " + ", ".join(r["words"])),
                  ft.Text("New: " + ", ".join(r["new_words"])),
                  ft.Button("Play again", on_click=self.home))


def main(page: ft.Page):
    page.title = "Word Retrieval"
    App(page).home()


if __name__ == "__main__":
    ft.run(main)
