"""CPU inference with a pinned Qwen2.5 Instruct ONNX export."""

import json
from dataclasses import dataclass
from functools import cache

import numpy as np
import onnxruntime as ort
from huggingface_hub import hf_hub_download
from tokenizers import Tokenizer

MODEL = "Qwen2.5-0.5B-Instruct"
REPO = f"onnx-community/{MODEL}"
REVISION = "22942cb7d7ba4cc81bb4673549ca4d4614469b5e"
SYSTEM = """You are a student assistant. Extract the course code from the user request.
Call fetch_deadlines by copying that exact code into course_id.
Return only JSON in this format: {"tool":"fetch_deadlines","course_id":"<code>"}."""


@dataclass(frozen=True)
class Completion:
    text: str
    input_tokens: int
    output_tokens: int


@cache
def load_model():
    def fetch(filename):
        return hf_hub_download(REPO, filename, revision=REVISION, token=False)

    tokenizer = Tokenizer.from_file(fetch("tokenizer.json"))
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(
        fetch("onnx/model_fp16.onnx"),
        sess_options=options,
        providers=["CPUExecutionProvider"],
    )
    return tokenizer, session


def allowed_sequences(tokenizer, courses):
    """Both course choices stay available. Never bias decoding to the requested ID."""
    end = tokenizer.token_to_id("<|im_end|>")
    return [
        tokenizer.encode(
            json.dumps(
                {"tool": "fetch_deadlines", "course_id": course}, separators=(",", ":")
            ),
            add_special_tokens=False,
        ).ids
        + [end]
        for course in courses
    ]


def generate(instruction: str, courses) -> Completion:
    tokenizer, session = load_model()
    prompt = (
        f"<|im_start|>system\n{SYSTEM}<|im_end|>\n"
        f"<|im_start|>user\n{instruction}<|im_end|>\n<|im_start|>assistant\n"
    )
    ids = tokenizer.encode(prompt, add_special_tokens=False).ids
    inputs = np.array([ids], dtype=np.int64)
    past = {
        spec.name: np.empty(
            (1, spec.shape[1], 0, spec.shape[3]),
            dtype=np.float16 if spec.type == "tensor(float16)" else np.float32,
        )
        for spec in session.get_inputs()
        if spec.name.startswith("past_key_values.")
    }
    generated = []
    # Grammar-constrained greedy decoding keeps the model on the tool schema.
    # The model selects the course from all options. The caller checks intent.
    candidates = allowed_sequences(tokenizer, courses)
    end = tokenizer.token_to_id("<|im_end|>")
    for _ in range(64):
        length = len(ids) + len(generated)
        logits, *present = session.run(
            None,
            {
                "input_ids": inputs,
                "attention_mask": np.ones((1, length), dtype=np.int64),
                "position_ids": np.arange(
                    length - inputs.shape[1], length, dtype=np.int64
                )[None, :],
                **past,
            },
        )
        index = len(generated)
        choices = {seq[index] for seq in candidates}
        token = max(choices, key=lambda t: logits[0, -1, t])
        candidates = [seq for seq in candidates if seq[index] == token]
        generated.append(token)
        if token == end:
            return Completion(
                tokenizer.decode(generated[:-1]), len(ids), len(generated)
            )
        inputs = np.array([[token]], dtype=np.int64)
        past = dict(zip(past, present, strict=True))
    raise ValueError("No complete plan within 64 tokens")
