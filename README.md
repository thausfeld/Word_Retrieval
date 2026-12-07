# Word Retrieval

## One-time setup (PowerShell, in this folder)

    python -m venv .venv
    .venv\Scripts\python -m pip install "flet[all]==1.1.4"

Create your signing key. First find keytool:

    $keytool = (Get-ChildItem "$env:USERPROFILE\java" -Recurse -Filter keytool.exe | Select-Object -First 1).FullName
    & $keytool -genkey -v -keystore "$env:USERPROFILE\wordretrieval.jks" -storetype JKS -keyalg RSA -keysize 2048 -validity 10000 -alias upload

Back up wordretrieval.jks and its password somewhere safe. Without both, you
cannot update the app without uninstalling it, which erases your history.
Never share them.

## Build

    powershell -ExecutionPolicy Bypass -File build.ps1

The app file is in build\apk. For each later update, raise `version` in
pyproject.toml.

## Checks

    python -m unittest

## Querying progress

Copy of the metrics per round is in the `progress` view:

    SELECT game, prompt, duration_s, input_method,
           COUNT(*) AS rounds, AVG(word_count), AVG(median_pause)
    FROM progress
    GROUP BY game, prompt, duration_s, input_method;

## Layout

- src/main.py        screens
- src/speech.py      speech model and transcription
- src/wordgame/      rules, metrics, SQL (no screen code)

## Backups

Use "Back up history" in the app, then copy the .db file to your PC.
"Restore from backup" replaces all history with the chosen file.

Insights screen: trends per duration and input method, per-letter/category
averages, and words you keep repeating.

Not built yet: line charts.
