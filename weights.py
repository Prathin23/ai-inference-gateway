"""Fetch the pinned MiniLM encoder during the image build, never at request time."""

from pathlib import Path
from urllib.request import urlopen
import shutil
import time
import tiktoken

ROOT = "https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/1110a243fdf4706b3f48f1d95db1a4f5529b4d41/"
if __name__ == "__main__":
    Path("model").mkdir(exist_ok=True)
    for name in ("tokenizer.json", "onnx/model.onnx"):
        for attempt in range(4):
            try:
                with (
                    urlopen(ROOT + name, timeout=120) as r,
                    open("model/" + Path(name).name, "wb") as out,
                ):
                    shutil.copyfileobj(r, out)
                break
            except OSError:
                if attempt == 3:
                    raise
                time.sleep(3)
    tiktoken.get_encoding("cl100k_base")
