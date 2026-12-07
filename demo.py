"""Try the logic on your PC by typing. Run: python demo.py"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from wordgame.service import GameService
from wordgame.storage import Storage


def main():
    storage = Storage("demo.db")
    service = GameService(storage)
    prompt = service.pick_prompt("letter")
    input(f"Letter {prompt}, 30 seconds. One word per line. Press Enter to start.")
    start, heard = time.monotonic(), []
    while time.monotonic() - start < 30:
        word = input("> ").strip()
        offset = time.monotonic() - start
        if word and offset <= 30:
            heard.append((word, offset))
    print("Time!")
    round_id = service.save_round("letter", prompt, 30, "typed", heard)
    for number, (word, _) in enumerate(heard, 1):
        print(f"{number}. {word}")
    answer = input("Numbers to reject, separated by spaces (Enter for none): ")
    service.confirm_round(round_id, [int(n) - 1 for n in answer.split() if n.isdigit()])
    for key, value in service.report(round_id).items():
        print(f"{key}: {round(value, 2) if isinstance(value, float) else value}")
    storage.close()


if __name__ == "__main__":
    main()
