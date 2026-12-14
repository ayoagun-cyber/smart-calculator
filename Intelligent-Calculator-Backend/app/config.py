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
# Rate limits for the agent (each question costs money).
AGENT_RATE_PER_MINUTE = int(os.getenv("AGENT_RATE_PER_MINUTE", "5"))
AGENT_RATE_PER_DAY = int(os.getenv("AGENT_RATE_PER_DAY", "50"))
AGENT_RATE_GLOBAL_PER_DAY = int(os.getenv("AGENT_RATE_GLOBAL_PER_DAY", "500"))
# Chat: how much earlier conversation the browser may send with each question.
AGENT_MAX_HISTORY_MESSAGES = int(os.getenv("AGENT_MAX_HISTORY_MESSAGES", "20"))
AGENT_MAX_HISTORY_CHARS = int(os.getenv("AGENT_MAX_HISTORY_CHARS", "8000"))
