# Quick test
from backend.app.analyzer_helpers import detect_model_context_window
from backend.app.llm import LLMClient

llm = LLMClient()
size = detect_model_context_window(llm)
print(f"Context size: {size}")
