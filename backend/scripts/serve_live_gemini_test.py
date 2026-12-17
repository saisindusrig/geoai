"""Local user-authorized $10 Google AI Studio (Gemini) test. Other AI/cloud services remain disabled."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import settings
from app.services.ai.gemini_config import DEFAULT_BASE_URL

credential = settings.effective_gemini_api_key
import serve_phase1_local
settings.GEMINI_API_KEY = credential
settings.ENGINEERING_AI_MODE = "gemini"
settings.ENGINEERING_AI_BUDGET_APPROVED = True
settings.ENGINEERING_AI_BUDGET_USD = 10
settings.GEMINI_ENFORCE_AGENT_BUDGET = True
settings.GEMINI_BASE_URL = DEFAULT_BASE_URL
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="127.0.0.1", port=8001)
