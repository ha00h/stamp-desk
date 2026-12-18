"""Operator agent package — chat router for shop domains.

`from app import operator_agent` keeps working. Attribute access falls through
to `.agent` so patches like `operator_agent.chat_json` should target
`operator_agent.agent` (see tests), or use module __getattr__ for reads.
"""
from . import agent
from .agent import create_write_plan, handle, iter_help_tokens, stream_events


def __getattr__(name: str):
    """Delegate attribute lookup to agent module (adapter, helpers, intents)."""
    return getattr(agent, name)


def __dir__():
    return sorted(set(globals()) | set(dir(agent)))


__all__ = [
    "agent",
    "handle",
    "create_write_plan",
    "iter_help_tokens",
    "stream_events",
]
