"""Local EmbeddingGemma 2 text and image encoder using a prepared MLX snapshot."""

from __future__ import annotations

import hashlib
import os
from io import BytesIO
from pathlib import Path

DIMENSIONS = 256
MODEL_REVISION = "7505ef2f8ddef45efef6d060865f27989b3c9cec"
_MODEL_HASHES = {
    "config.json": "35e55812554bf172f9321f5c6a25d58810432db9eeeb38094723a04e8d3dd9af",
    "tokenizer.json": "4d777ef5bdc1aa36227abdfb77c3e49e7b9c892d16e1b6bda41c393504828be4",
    "tokenizer_config.json": "17bd5d6e9364ca49a534e1502076593317c298d4a663623091ed45388f004874",
    "model.safetensors": "6b7e97f9687ad422ab3625a1cdf6002892187d7dd04d01b2a09253fa1e5d4cfd",
}


class LocalEmbedder:
    def __init__(self, model_path: Path) -> None:
        for name, expected in _MODEL_HASHES.items():
            with (model_path / name).open("rb") as asset:
                actual = hashlib.file_digest(asset, "sha256").hexdigest()
            if actual != expected:
                raise ValueError(f"local embedding asset checksum mismatch: {name}")
        # Imports and model setup happen here so a keyword-only core does not load MLX.
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        from mlx import core as mx
        from mlx_vlm.embedding_loader import load_embedding_model
        from mlx_vlm.utils import load_config
        from transformers import AutoTokenizer
        from transformers.models.gemma4.image_processing_pil_gemma4 import Gemma4ImageProcessorPil

        mx.set_cache_limit(0)
        config = dict(load_config(model_path))
        config["audio_config"] = None
        self._mx = mx
        self._model = load_embedding_model(model_path, config=config)
        self._tokenizer = AutoTokenizer.from_pretrained(str(model_path), local_files_only=True)
        self._image_processor = Gemma4ImageProcessorPil(max_soft_tokens=70)

    def document(self, title: str, body: str) -> list[float]:
        return self._embed(f"title: {title} | text: {body}")

    def query(self, text: str) -> list[float]:
        return self._embed(f"task: search result | query: {text}")

    def image(self, thumbnail: bytes) -> list[float]:
        from PIL import Image

        with Image.open(BytesIO(thumbnail)) as image:
            pixels = self._image_processor(images=[image], return_tensors="np")
        tokenizer = self._tokenizer
        count = int(pixels.pop("num_soft_tokens_per_image")[0])
        prompt = tokenizer.boi_token + tokenizer.image_token * count + tokenizer.eoi_token
        return self._embed(prompt, **pixels)

    def _embed(self, text: str, **media) -> list[float]:
        mx = self._mx
        inputs = self._tokenizer([text], max_length=2048, truncation=True, return_tensors="np")
        inputs.update(media)
        result = self._model(**{name: mx.array(value) for name, value in inputs.items()}).text_embeds
        vector = result[0, :DIMENSIONS].astype(mx.float32)
        vector = vector / mx.linalg.norm(vector)
        return vector.tolist()
