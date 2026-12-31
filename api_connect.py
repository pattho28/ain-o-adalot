"""
api_connect.py — HuggingFace Spaces version
API keys come from:
  1. HF Secrets (os.environ)
  2. Streamlit secrets (secrets.toml)
  3. User input in sidebar
"""
import os

class _API:
    @property
    def gemini(self):
        return (os.environ.get("GEMINI_API_KEY","") or
                os.environ.get("GEMINI_API_KEYS","").split(",")[0].strip())
    @property
    def groq(self):
        return os.environ.get("GROQ_API_KEY","")
    @property
    def openrouter(self):
        return os.environ.get("OPENROUTER_API_KEY","")
    @property
    def gemini_model(self):
        return os.environ.get("GEMINI_MODEL","gemini-2.5-flash")
    @property
    def groq_model(self):
        return os.environ.get("GROQ_MODEL","llama-3.3-70b-versatile")
    def __getattr__(self, name):
        return os.environ.get(name.upper(),"")

API = _API()
