"""Offline test environment: production .env keys are never used by this suite."""

import os


def test_environment():
    settings = {
        "MCP_URL": "https://example.invalid/mcp",
        "MCP_API_KEY": "offline-test-only",
        "OPENAI_BASE_URL": "https://example.invalid/v1",
        "OPENAI_API_KEY": "offline-test-only",
        "MODEL": "offline-test",
        "FIREBASE_API_KEY": "offline-test",
        "FIREBASE_AUTH_DOMAIN": "example.invalid",
        "FIREBASE_PROJECT_ID": "outfit-offline-test",
        "FIREBASE_STORAGE_BUCKET": "offline-test",
        "FIREBASE_MESSAGING_SENDER_ID": "offline-test",
        "FIREBASE_APP_ID": "offline-test",
    }
    os.environ.update(settings)
