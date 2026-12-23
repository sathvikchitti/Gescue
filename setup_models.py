from pathlib import Path
from urllib.request import urlopen
from zipfile import is_zipfile


MODELS = Path(__file__).resolve().parent / "models"
TASKS = ("hand_landmarker", "face_landmarker")


def download_models():
    MODELS.mkdir(exist_ok=True)
    for task in TASKS:
        target = MODELS / f"{task}.task"
        if is_zipfile(target):
            continue
        url = f"https://storage.googleapis.com/mediapipe-models/{task}/{task}/float16/1/{task}.task"
        partial = target.with_suffix(".partial")
        print(f"Downloading {task}…", flush=True)
        try:
            with urlopen(url, timeout=45) as response:
                partial.write_bytes(response.read())
            if not is_zipfile(partial):
                raise ValueError(f"Invalid model download: {task}")
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)


if __name__ == "__main__":
    download_models()
