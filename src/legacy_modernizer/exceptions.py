"""Typed errors for operator-visible failures."""


class GuardrailError(ValueError):
    """Raised when an action violates configured guardrails (paths, limits, etc.)."""
