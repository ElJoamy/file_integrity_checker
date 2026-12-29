from contextvars import ContextVar

run_id_context: ContextVar[str] = ContextVar("run_id", default="-")
"""Short id that every log line of one run shares."""
