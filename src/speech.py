"""Speech model download and transcription. No screen code in here."""
import os
import ssl
import tarfile
import urllib.request
from array import array
from pathlib import Path

SAMPLE_RATE = 16000
MODEL_NAME = "sherpa-onnx-streaming-zipformer-en-2023-06-26"
MODEL_URL = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
    f"asr-models/{MODEL_NAME}.tar.bz2"
)
DATA_DIR = Path(os.getenv("FLET_APP_STORAGE_DATA", "."))
MODEL_DIR = DATA_DIR / "model"
SUFFIX = "-epoch-99-avg-1-chunk-16-left-128"
# Only these files are kept, to save phone space.
FILES = {
    "tokens": "tokens.txt",
    "encoder": f"encoder{SUFFIX}.int8.onnx",
    "decoder": f"decoder{SUFFIX}.onnx",
    "joiner": f"joiner{SUFFIX}.int8.onnx",
}


def model_ready():
    return all((MODEL_DIR / name).exists() for name in FILES.values())


def download_model(progress):
    """Download once. progress(text) is called with status messages."""
    import certifi

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    archive = DATA_DIR / "model.tar.bz2"
    context = ssl.create_default_context(cafile=certifi.where())
    with urllib.request.urlopen(MODEL_URL, context=context, timeout=60) as response:
        done, shown = 0, 0
        with open(archive, "wb") as out:
            while block := response.read(1 << 20):
                out.write(block)
                done += len(block)
                if done - shown >= 10 << 20:
                    shown = done
                    progress(f"Downloading model: {done >> 20} MB")
    progress("Unpacking model (this can take a few minutes)...")
    wanted = set(FILES.values())
    with tarfile.open(archive, "r:bz2") as tar:
        for member in tar:
            name = Path(member.name).name
            if member.isfile() and name in wanted:
                part = MODEL_DIR / (name + ".part")
                part.write_bytes(tar.extractfile(member).read())
                part.replace(MODEL_DIR / name)
    archive.unlink()
    if not model_ready():
        raise RuntimeError("The download did not contain all the model files.")


def load_recognizer():
    import sherpa_onnx

    paths = {key: str(MODEL_DIR / name) for key, name in FILES.items()}
    return sherpa_onnx.OnlineRecognizer.from_transducer(
        **paths,
        num_threads=2,
        sample_rate=SAMPLE_RATE,
        feature_dim=80,
        decoding_method="greedy_search",
    )


def pcm16_to_floats(data):
    samples = array("h")
    samples.frombytes(data[: len(data) // 2 * 2])
    return [s / 32768.0 for s in samples]


def tokens_to_words(tokens, timestamps):
    """Join word pieces into (word, start_seconds) pairs."""
    words = []
    new_word, word_start = True, None
    for token, start in zip(tokens, timestamps):
        if token.startswith((" ", "▁")):
            new_word, word_start = True, start
        piece = token.replace("▁", "").strip().lower()
        if not piece:
            continue
        if new_word:
            words.append([piece, start if word_start is None else word_start])
            new_word = False
        else:
            words[-1][0] += piece
    return [(word, start) for word, start in words]


def transcribe(recognizer, samples):
    stream = recognizer.create_stream()
    stream.accept_waveform(SAMPLE_RATE, samples)
    stream.accept_waveform(SAMPLE_RATE, [0.0] * SAMPLE_RATE)
    stream.input_finished()
    while recognizer.is_ready(stream):
        recognizer.decode_stream(stream)
    return tokens_to_words(recognizer.tokens(stream), recognizer.timestamps(stream))
