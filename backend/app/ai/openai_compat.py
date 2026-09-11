"""OpenAI-compatible vision provider (vLLM / Ollama /v1 / DashScope / LM Studio...).

Any endpoint speaking POST {base_url}/chat/completions with image_url content
works. The local default is a vLLM server running qwen3.8-27b.
"""

import base64
import json
import logging

import httpx

from ..schemas import Behavior, Detection

logger = logging.getLogger(__name__)

CROP_PROMPT = (
    "你是游泳池安全监控 AI。这张裁剪图里是泳池中的一名人员。请先客观描述画面内容，再判断有无危险迹象。\n"
    "重要：绝大多数画面是正常的——游泳、踩水、站立、行走、跳水、转身、嬉水都判 normal。\n"
    "只有画面明确呈现危险迹象（身体失控下沉、剧烈挣扎无法前进、明显蜷缩痛苦）才判 danger，拿不准就报 normal。\n"
    "输出严格 JSON（不要任何其他文字、不要 markdown）：\n"
    '{"observation": "一句话中文描述你看到的内容", "behavior": "normal|danger", '
    '"confidence": 0.0-1.0, "reason": "中文判断依据"}'
)


def parse_verdict(text: str, bbox: list[float] | None) -> Detection | None:
    """Extract the JSON verdict from a VLM reply; None when unusable.

    The system only consumes "normal" (veto) verdicts; anything abnormal maps
    to a non-normal marker so it breaks the consecutive-normal vote streak.
    """
    if "{" not in text:
        logger.warning("VLM verdict without JSON: %.200s", text)
        return None
    try:
        data = json.loads(text[text.index("{") : text.rindex("}") + 1])
        behavior = Behavior.NORMAL if data.get("behavior") == "normal" else Behavior.SUSPICIOUS
        return Detection(
            bbox=bbox or [0, 0, 0, 0],
            behavior=behavior,
            confidence=max(0.0, min(1.0, float(data.get("confidence", 0.5)))),
            reason=str(data.get("reason", ""))[:120],
        )
    except (json.JSONDecodeError, ValueError, TypeError):
        logger.warning("VLM verdict unparseable: %.200s", text)
        return None


class OpenAICompatProvider:
    name = "openai"

    def __init__(self, base_url: str, api_key: str, model: str, timeout: float = 45.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout = timeout

    def classify_crop(self, jpeg: bytes, bbox: list[float] | None) -> Detection | None:
        payload = {
            "model": self._model,
            "temperature": 0.1,
            "max_tokens": 160,  # keep the verdict short; reasoning models burn time otherwise
            "chat_template_kwargs": {"enable_thinking": False},  # Qwen3: no thinking in the hot path
            "messages": [
                {"role": "system", "content": CROP_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "判断图中人的行为状态。"},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{base64.b64encode(jpeg).decode()}"}},
                    ],
                },
            ],
        }
        resp = self._post(payload)
        text = resp.json()["choices"][0]["message"]["content"]
        return parse_verdict(text, bbox)

    def _post(self, payload: dict) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}
        try:
            resp = httpx.post(f"{self._base_url}/chat/completions", json=payload, headers=headers, timeout=self._timeout)
            resp.raise_for_status()
            return resp
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 400 and "chat_template_kwargs" in exc.response.text:
                # older vLLM builds reject unknown fields: retry without it
                payload.pop("chat_template_kwargs", None)
                resp = httpx.post(f"{self._base_url}/chat/completions", json=payload, headers=headers, timeout=self._timeout)
                resp.raise_for_status()
                return resp
            raise

    def health(self) -> bool:
        try:
            resp = httpx.get(f"{self._base_url}/models", timeout=3.0)
            return resp.status_code == 200
        except Exception:
            return False
