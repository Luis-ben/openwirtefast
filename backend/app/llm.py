from typing import Any, Dict, List, Optional

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from .config import get_settings


class LLMClient:
    def __init__(self) -> None:
        self.settings = get_settings()

    @property
    def available(self) -> bool:
        return bool(self.settings.openai_api_key)

    async def chat_json(
        self,
        system: str,
        user: str,
        fallback: Dict[str, Any],
        temperature: float = 0.3,
    ) -> Dict[str, Any]:
        from .utils import safe_json_loads

        if not self.available and self.settings.allow_fake_llm:
            return fallback

        content = await self.chat(system, user, temperature=temperature, response_format="json_object")
        return safe_json_loads(content, fallback)

    async def chat_structured(
        self,
        system: str,
        user: str,
        schema: type,
        fallback: Dict[str, Any],
        temperature: float = 0.3,
    ) -> Dict[str, Any]:
        """Get a JSON response validated against a Pydantic ``schema``.

        Uses the ``instructor`` library (validation + automatic retries) when it is
        installed and an API key is configured. Otherwise it falls back to the plain
        ``chat_json`` path and validates the result with Pydantic by hand. Either way,
        a validation/transport failure degrades to ``fallback`` so demo mode and
        offline runs keep working.
        """
        if not self.available:
            # Demo/offline mode: validate the fallback so the caller still gets a clean shape.
            return self._coerce_with_schema(fallback, schema, fallback)

        instructed = await self._chat_structured_instructor(system, user, schema, temperature)
        if instructed is not None:
            return instructed

        # Fallback path: reuse the existing httpx JSON call, then validate by hand.
        data = await self.chat_json(system, user, fallback=fallback, temperature=temperature)
        return self._coerce_with_schema(data, schema, fallback)

    async def _chat_structured_instructor(
        self,
        system: str,
        user: str,
        schema: type,
        temperature: float,
    ) -> Optional[Dict[str, Any]]:
        try:
            import instructor  # type: ignore
            from openai import AsyncOpenAI  # type: ignore
        except Exception:
            return None
        try:
            client = instructor.from_openai(
                AsyncOpenAI(
                    api_key=self.settings.openai_api_key,
                    base_url=self.settings.openai_base_url.rstrip("/"),
                )
            )
            result = await client.chat.completions.create(
                model=self.settings.chat_model,
                response_model=schema,
                temperature=temperature,
                max_retries=2,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            )
            return result.model_dump()
        except Exception:
            return None

    @staticmethod
    def _coerce_with_schema(data: Dict[str, Any], schema: type, fallback: Dict[str, Any]) -> Dict[str, Any]:
        try:
            return schema.model_validate(data).model_dump()
        except Exception:
            try:
                return schema.model_validate(fallback).model_dump()
            except Exception:
                return fallback

    async def chat(
        self,
        system: str,
        user: str,
        temperature: float = 0.5,
        response_format: Optional[str] = None,
    ) -> str:
        if not self.available:
            if self.settings.allow_fake_llm:
                return self._fake_response(user, response_format=response_format)
            raise RuntimeError("OPENAI_API_KEY is not configured.")

        payload: Dict[str, Any] = {
            "model": self.settings.chat_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": temperature,
        }
        if response_format:
            payload["response_format"] = {"type": response_format}

        return await self._post_chat(payload)

    def status(self) -> Dict[str, Any]:
        return {
            "configured": self.available,
            "mode": "api" if self.available else ("demo" if self.settings.allow_fake_llm else "disabled"),
            "base_url": self.settings.openai_base_url,
            "chat_model": self.settings.chat_model,
            "embedding_model": self.settings.embedding_model,
            "allow_fake_llm": self.settings.allow_fake_llm,
        }

    async def smoke_test(self) -> Dict[str, Any]:
        info = self.status()
        if not self.available:
            info.update({"ok": self.settings.allow_fake_llm, "message": "当前为演示模式，未配置 OPENAI_API_KEY。"})
            return info
        try:
            content = await self.chat(
                "你是连接测试助手，只回答 OK。",
                "请回答 OK。",
                temperature=0,
            )
            info.update({"ok": True, "message": content[:120]})
        except Exception as exc:
            info.update({"ok": False, "message": str(exc)})
        return info

    @retry(wait=wait_exponential(min=1, max=8), stop=stop_after_attempt(3))
    async def _post_chat(self, payload: Dict[str, Any]) -> str:
        headers = {"Authorization": f"Bearer {self.settings.openai_api_key}"}
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(
                f"{self.settings.openai_base_url.rstrip('/')}/chat/completions",
                headers=headers,
                json=payload,
            )
            response.raise_for_status()
            data = response.json()
            return data["choices"][0]["message"]["content"]

    async def embed(self, texts: List[str]) -> List[List[float]]:
        if not self.available:
            return [self._hash_embedding(text) for text in texts]
        headers = {"Authorization": f"Bearer {self.settings.openai_api_key}"}
        payload = {"model": self.settings.embedding_model, "input": texts}
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(
                f"{self.settings.openai_base_url.rstrip('/')}/embeddings",
                headers=headers,
                json=payload,
            )
            response.raise_for_status()
            data = response.json()
            return [item["embedding"] for item in data["data"]]

    def _fake_response(self, user: str, response_format: Optional[str] = None) -> str:
        if response_format == "json_object":
            return """{
  "summary": "演示模式摘要：系统已根据输入内容提炼主要冲突、人物动机和后续写作线索。",
  "style": {
    "tone": "节奏明快，冲突密集，信息逐层揭露",
    "pacing": "短场景推进，章节末尾保留悬念",
    "sentence": "中短句为主，动作和心理交替",
    "dialogue_ratio": "中等偏高",
    "description_ratio": "适中，服务情节"
  },
  "characters": [],
  "relations": [],
  "facts": [],
  "clues": [],
  "bible": "演示模式创作圣经：主角在高压开局中获得核心线索，围绕身份秘密、阶段升级、势力对抗和真相反转推进。每个大故事承担一次主题兑现，每个小故事完成目标、阻碍、反转和章末钩子。",
  "outline": "演示模式大纲：主角在压力事件中获得目标，围绕升级、误解、对抗和反转逐步推进。",
  "plot_arcs": [
    {
      "arc_type": "major",
      "title": "第一大故事：目标建立与压力升级",
      "chapter_start": 1,
      "chapter_end": 20,
      "goal": "主角获得核心线索并明确长期目标",
      "conflict": "身份秘密、外部追查与资源压力同时逼近",
      "payoff": "完成第一次阶段胜利，并揭开更大真相"
    },
    {
      "arc_type": "minor",
      "title": "旧街小故事：雨夜铜钱",
      "chapter_start": 1,
      "chapter_end": 5,
      "goal": "弄清铜钱为何发光",
      "conflict": "巡夜司搜查与青梅隐瞒",
      "payoff": "找到地宫入口线索"
    }
  ],
  "arc": "第一大故事：目标建立与压力升级",
  "title": "演示章节",
  "brief": "本章建立目标、制造阻碍，并在结尾留下新的选择。",
  "detailed": "开场承接前文压力，中段通过人物互动暴露矛盾，结尾用发现或危机推动下一章。",
  "scenes": [
    {
      "title": "雨夜醒来",
      "pov": "主角",
      "location": "旧街房间",
      "goal": "确认手中线索的来源",
      "obstacle": "外部搜查逼近",
      "conflict": "隐瞒线索与保护身边人的冲突",
      "turn": "铜钱星点亮起",
      "hook": "门外的人提前说出主角的秘密"
    }
  ],
  "content": "夜色压在城上，主角在最后一盏灯下重新整理线索。旧承诺、陌生人的提醒和刚刚出现的证据彼此咬合，让他意识到真正的危险并不在眼前。可门外脚步声已经停下，对方显然比他更早一步知道答案。\\n\\n他没有退路，只能把那封信收进怀里，推门迎上去。",
  "score": 78,
  "issues": ["演示模式未调用真实模型，细节深度有限"],
  "suggestions": ["配置 API Key 后可生成更完整的结构化内容"]
}"""
        preview = user[:240].replace("\n", " ")
        return f"演示模式输出：已接收需求“{preview}...”，请配置 API Key 获得完整 AI 生成结果。"

    def _hash_embedding(self, text: str, dims: int = 128) -> List[float]:
        vec = [0.0] * dims
        for idx, char in enumerate(text):
            vec[(ord(char) + idx) % dims] += 1.0
        norm = sum(value * value for value in vec) ** 0.5 or 1.0
        return [value / norm for value in vec]
