"""Sentence embeddings for the private catalog: all-MiniLM-L6-v2 run with ONNX Runtime.

We pin the exact Hugging Face revision and check file hashes, so every machine
builds the same vectors. No PyTorch is needed for retrieval.
"""

import hashlib, os
from functools import lru_cache
from pathlib import Path
import numpy as np
from settings import ROOT

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
REPO = "Xenova/all-MiniLM-L6-v2"  # ONNX export of the same weights
REVISION = "751bff37182d3f1213fa05d7196b954e230abad9"
FILES = {
    "onnx/model.onnx": "759c3cd2b7fe7e93933ad23c4c9181b7396442a2ed746ec7c1d46192c469c46e",
    "tokenizer.json": "da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0",
}
MODEL_DIR = Path(os.getenv("EMBED_MODEL_DIR", ROOT / ".models/all-MiniLM-L6-v2"))


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def local_path(name):
    # Accept either the Hugging Face layout (onnx/model.onnx) or a flat folder.
    for candidate in (MODEL_DIR / name, MODEL_DIR / Path(name).name):
        if candidate.exists():
            return candidate
    return None


def fetch():
    """Download the pinned files once. Raises if a hash does not match."""
    for name, expected in FILES.items():
        path = local_path(name)
        if path is None:
            from huggingface_hub import hf_hub_download

            path = Path(
                hf_hub_download(REPO, name, revision=REVISION, local_dir=MODEL_DIR)
            )
        if sha256(path) != expected:
            raise ValueError(f"Unexpected embedding file: {path}")
    return MODEL_DIR


class MiniLM:
    def __init__(self):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        fetch()
        self.tok = Tokenizer.from_file(str(local_path("tokenizer.json")))
        self.tok.enable_truncation(256)
        self.tok.enable_padding(pad_id=0, pad_token="[PAD]")
        options = ort.SessionOptions()
        options.intra_op_num_threads = int(os.getenv("EMBED_THREADS", "2"))
        self.session = ort.InferenceSession(
            str(local_path("onnx/model.onnx")),
            options,
            providers=["CPUExecutionProvider"],
        )
        self.inputs = {i.name for i in self.session.get_inputs()}

    def encode(self, texts, batch=32):
        out = []
        for i in range(0, len(texts), batch):
            enc = self.tok.encode_batch(texts[i : i + batch])
            ids = np.array([e.ids for e in enc], dtype=np.int64)
            mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
            feed = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in self.inputs:
                feed["token_type_ids"] = np.zeros_like(ids)
            hidden = self.session.run(None, feed)[0]
            # Mean pooling over real tokens, then L2 normalisation (as in sentence-transformers).
            m = mask[..., None].astype(np.float32)
            pooled = (hidden * m).sum(1) / np.clip(m.sum(1), 1e-9, None)
            out.append(pooled / np.linalg.norm(pooled, axis=1, keepdims=True))
        return np.vstack(out).astype("float32")


@lru_cache(maxsize=1)
def encoder():
    return MiniLM()


if __name__ == "__main__":
    print("Embedding model ready in", fetch())
