import os
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./calculator.db")
BUILD_VERSION = os.getenv("BUILD_VERSION", "1.0.0-dev")
COMMIT_SHA = os.getenv("COMMIT_SHA", "local")
ENVIRONMENT = os.getenv("APP_ENV", "development")
HISTORY_LIMIT = int(os.getenv("HISTORY_LIMIT", "100"))
AI_PROVIDER = os.getenv("AI_PROVIDER", "rules")
# Agentic calculator. The API key itself is read only where the provider is built.
AGENT_MAX_PROMPT_CHARS = int(os.getenv("AGENT_MAX_PROMPT_CHARS", "500"))
AGENT_MAX_STEPS = int(os.getenv("AGENT_MAX_STEPS", "6"))
AGENT_MAX_TOOL_CALLS = int(os.getenv("AGENT_MAX_TOOL_CALLS", "10"))
AGENT_MAX_TOKENS = int(os.getenv("AGENT_MAX_TOKENS", "20000"))
