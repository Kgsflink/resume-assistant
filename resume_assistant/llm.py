"""Optional local LLM engine — akashps/Qwen3-4B-CyberSec (Hugging Face).

The optimizer always works with the deterministic rule engine; the LLM is a
strictly optional polish pass. Configure with:

    RESUME_LLM_MODEL=akashps/Qwen3-4B-CyberSec   # or a local folder / any HF id
    LLM_ENABLED=0                                # disable

Loading strategy on CPU: float16 first, then int8 dynamic quantization if
RAM is tight, then plain float32. If transformers/torch are missing or the
model fails to load, is_available() returns False and the app keeps working
with the rule engine only.
"""
from __future__ import annotations

import os
import threading

MODEL_ID = os.environ.get("RESUME_LLM_MODEL", "akashps/Qwen3-4B-CyberSec")

_load_lock = threading.Lock()
_gen_lock = threading.Lock()
_model = None
_tokenizer = None
_load_attempted = False
last_error: str | None = None


def enabled() -> bool:
    return os.environ.get("LLM_ENABLED", "1") != "0"


def _load():
    global _model, _tokenizer, _load_attempted, last_error
    with _load_lock:
        if _load_attempted:
            return _model is not None
        _load_attempted = True
        try:
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer

            _tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)
            try:
                _model = AutoModelForCausalLM.from_pretrained(
                    MODEL_ID, torch_dtype=torch.float16)
            except Exception:
                _model = None
            if _model is None:
                try:
                    _model = AutoModelForCausalLM.from_pretrained(
                        MODEL_ID, torch_dtype=torch.float32)
                    _model = torch.ao.quantization.quantize_dynamic(
                        _model, {torch.nn.Linear}, dtype=torch.qint8)
                except Exception:
                    _model = None
            if _model is not None:
                _model.eval()
        except Exception as exc:  # any failure means "rule engine only"
            _model = _tokenizer = None
            last_error = f"{type(exc).__name__}: {exc}"
    return _model is not None


def is_available() -> bool:
    return enabled() and _load()


def status() -> dict:
    return {
        "enabled": enabled(),
        "model_id": MODEL_ID,
        "loaded": _model is not None,
        "load_attempted": _load_attempted,
        "last_error": last_error,
    }


def generate(system: str, user: str, max_new_tokens: int = 400) -> str | None:
    """Return the model's reply, or None when unavailable/failed/empty."""
    if not is_available():
        return None
    import torch

    global last_error
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    try:
        prompt = _tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True)
    except Exception as exc:
        last_error = f"{type(exc).__name__}: {exc}"
        return None
    inputs = _tokenizer(prompt, return_tensors="pt")
    try:
        with _gen_lock, torch.inference_mode():
            output = _model.generate(
                **inputs,
                max_new_tokens=max_new_tokens,
                do_sample=False,
                temperature=None,
                top_p=None,
                repetition_penalty=1.1,
                pad_token_id=_tokenizer.eos_token_id,
            )
    except Exception as exc:
        last_error = f"{type(exc).__name__}: {exc}"
        return None
    new_tokens = output[0][inputs["input_ids"].shape[1]:]
    reply = _tokenizer.decode(new_tokens, skip_special_tokens=True).strip()
    reply = _strip_reasoning(reply)
    return reply or None


_T_OPEN = "<" + "think" + ">"
_T_CLOSE = "</" + "think" + ">"


def _strip_reasoning(text: str) -> str:
    """Qwen3 reasoning models emit a reasoning block before the answer — drop it."""
    import re
    open_tag = re.escape(_T_OPEN)
    close_tag = re.escape(_T_CLOSE)
    cleaned = re.sub(open_tag + r".*?" + close_tag, "", text, flags=re.S).strip()
    if cleaned:
        return cleaned
    # unterminated reasoning block: keep only text after the last closing tag
    if close_tag in text:
        return text.rsplit(close_tag, 1)[-1].strip()
    return text
