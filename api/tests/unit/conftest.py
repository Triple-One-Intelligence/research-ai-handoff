# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import os

# Required by Settings() at import time — unit tests never connect to these services,
# but pydantic-settings raises at module load if they are absent.
os.environ.setdefault("REMOTE_NEO4J_URL", "bolt://test")
os.environ.setdefault("REMOTE_NEO4J_USER", "test")
os.environ.setdefault("REMOTE_NEO4J_PASS", "test")
os.environ.setdefault("AI_SERVICE_URL", "http://test")
os.environ.setdefault("CORS_ORIGINS", "http://test")
# Abuse protection off for the suite: hundreds of requests arrive from one
# TestClient "IP" in seconds, which is exactly what the limiter exists to stop.
# The middleware itself is covered by tests/unit/utils_tests/test_security.py.
os.environ.setdefault("RATE_LIMIT_GENERAL_PER_MINUTE", "0")
os.environ.setdefault("RATE_LIMIT_PIPELINE_PER_MINUTE", "0")
os.environ.setdefault("PIPELINE_MAX_CONCURRENT", "0")
