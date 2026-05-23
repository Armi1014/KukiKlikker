from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, MutableMapping


@dataclass(slots=True)
class GameContext:
    state: MutableMapping[str, Any] = field(default_factory=dict)
    callbacks: Mapping[str, Callable[..., Any]] = field(default_factory=dict)

    def get(self, key: str, default: Any = None) -> Any:
        return self.state.get(key, default)

    def set(self, key: str, value: Any) -> Any:
        self.state[key] = value
        return value

    def update(self, values: Mapping[str, Any]) -> None:
        self.state.update(values)

    def call(self, name: str, *args: Any, **kwargs: Any) -> Any:
        fn = self.callbacks.get(name)
        if not callable(fn):
            raise KeyError(f"Missing callback: {name}")
        return fn(*args, **kwargs)
