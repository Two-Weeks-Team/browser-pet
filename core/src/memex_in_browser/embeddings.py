"""Local EmbeddingGemma 2 text and image encoder using a prepared MLX snapshot."""

from __future__ import annotations

import os
from io import BytesIO
from pathlib import Path

DIMENSIONS = 256


class LocalEmbedder:
    def __init__(self, model_path: Path) -> None:
        if not (model_path / "model.safetensors").is_file() or not (model_path / "tokenizer.json").is_file():
            raise FileNotFoundError("local embedding model is incomplete")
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
