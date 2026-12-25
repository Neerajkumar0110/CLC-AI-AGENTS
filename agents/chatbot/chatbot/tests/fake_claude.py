"""A stand-in for the Anthropic client, so tests run offline with no API key.

`FakeClaude(script)` answers `client.beta.messages.create(**params)` by calling
`script(n, params)`, where n counts calls from 0. The script returns a response
built with `reply(...)`, or an exception to raise.
"""

import itertools
import json
from types import SimpleNamespace

import anthropic
import httpx

_ids = itertools.count(1)
_REQUEST = httpx.Request("POST", "https://api.anthropic.com/v1/messages")


def text(t: str):
    return SimpleNamespace(type="text", text=t)


def tool(tool_name: str, /, **arguments):
    return SimpleNamespace(type="tool_use", id=f"toolu_{next(_ids)}", name=tool_name, input=arguments)


def reply(*blocks, stop: str | None = None, model: str = "fake-model"):
    if stop is None:
        stop = "tool_use" if any(b.type == "tool_use" for b in blocks) else "end_turn"
    return SimpleNamespace(content=list(blocks), stop_reason=stop, model=model)


def tool_results(params) -> list[dict]:
    """The tool results the agent sent back in the last message, decoded."""
    last = params["messages"][-1]["content"]
    if not isinstance(last, list):
        return []
    return [{**r, "content": json.loads(r["content"])} for r in last if r.get("type") == "tool_result"]


def status_error(cls, status: int, message: str = "error"):
    return cls(message, response=httpx.Response(status, request=_REQUEST), body=None)


def timeout_error():
    return anthropic.APITimeoutError(request=_REQUEST)


class FakeClaude:
    def __init__(self, script):
        self.script = script
        self.calls: list[dict] = []

    @property
    def beta(self):
        return self

    @property
    def messages(self):
        return self

    def create(self, **params):
        # Copy the message list: the agent keeps appending to it after the call.
        self.calls.append({**params, "messages": list(params.get("messages", []))})
        result = self.script(len(self.calls) - 1, self.calls[-1])
        if isinstance(result, Exception):
            raise result
        return result
