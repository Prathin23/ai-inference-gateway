import re
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer
import tiktoken

codec = tiktoken.get_encoding("cl100k_base")


def count(text):
    return len(codec.encode(text, disallowed_special=()))


options = ort.SessionOptions()
options.intra_op_num_threads = 2
encoder = ort.InferenceSession(
    "model/model.onnx", options, providers=["CPUExecutionProvider"]
)
tokenizer = Tokenizer.from_file("model/tokenizer.json")


def embedding(text):
    encoded = tokenizer.encode(text)
    if len(encoded.ids) > 240:
        return None
    features = {
        "input_ids": [encoded.ids],
        "attention_mask": [encoded.attention_mask],
        "token_type_ids": [encoded.type_ids],
    }
    batch = {
        x.name: np.array(features[x.name], dtype=np.int64) for x in encoder.get_inputs()
    }
    pooled = encoder.run(None, batch)[0][0].mean(axis=0)
    return (pooled / np.linalg.norm(pooled)).tolist()


def guard(text):
    # Avoid obvious false hits on differing quantities, operators or negation.
    return re.findall(
        r"[0-9.]+|[+*/<>=-]|\b(?:never|not|no|without|except|exclude|don't)\b",
        text.lower().rstrip(".?!"),
    )
