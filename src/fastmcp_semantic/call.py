"""A call of a tool as a client makes it: the target and the input checked against their types, the witness and the session's facts
given, the function run, and its output as structured content."""

import functools
import inspect
from collections.abc import Callable
from typing import Any

import anyio.to_thread
from pydantic import BaseModel, ConfigDict, ValidationError, create_model
from pydantic_core import PydanticUndefined

from .conditions import Fact
from .declaration import Declaration
from .errors import CallRefused, OutputError
from .facts import Declared, Facts, FactStore, Holds
from .schema import TARGET
from .terms import SESSION_KEY


class ToolCall:
    """Runs the tool of `declaration`, its facts kept in `store` under the tool set's `namespace`; `changed` is called after every
    run of a tool that is not read-only, whether or not the run succeeded."""

    def __init__(self, declaration: Declaration, store: FactStore, namespace: str, changed: Callable[[], None]) -> None:
        self.declaration = declaration
        self.store = store
        self.namespace = namespace
        self.changed = changed
        fields: dict[str, Any] = {
            i.name: (i.annotation, ... if i.default is PydanticUndefined else i.default) for i in declaration.inputs
        }
        self.inputs: type[BaseModel] = create_model(f"{declaration.name}_input", __config__=ConfigDict(extra="forbid"), **fields)

    async def run(self, arguments: dict[str, Any], key: str | None) -> dict[str, Any]:
        """The structured output of calling the tool with `arguments` under the session key `key`."""
        d = self.declaration
        given = dict(arguments)
        kwargs: dict[str, Any] = {}
        if d.target is not None:
            raw = given.pop(TARGET, None)
            if raw is None:
                raise CallRefused(d.name, TARGET, "the call names no object to call the tool on")
            kwargs[d.target.name] = self._validated(d.target.value, raw, TARGET)
        checked = self._validated(self.inputs, given, None)
        for i in d.inputs:
            kwargs[i.name] = getattr(checked, i.name)
        if d.witness is not None:
            kwargs[d.witness[0]] = Holds(d.witness[1])
        if d.facts is not None:
            if key is None:
                raise CallRefused(d.name, "_meta", f'the call carries no session key under _meta["{SESSION_KEY}"]')
            kwargs[d.facts] = Facts(self.store, key, self.namespace)
        try:
            result = await self._run(kwargs)
        finally:
            if not d.read_only:
                self.changed()
        return self._structured(result)

    async def _run(self, kwargs: dict[str, Any]) -> Any:
        function = self.declaration.function
        if inspect.iscoroutinefunction(function):
            return await function(**kwargs)
        return await anyio.to_thread.run_sync(functools.partial(function, **kwargs))

    def _validated(self, model: type[BaseModel], raw: Any, field: str | None) -> BaseModel:
        try:
            return model.model_validate(raw)
        except ValidationError as invalid:
            first = invalid.errors()[0]
            location = ".".join(str(part) for part in first["loc"])
            named = field if field is not None else location or "input"
            if field is not None and location:
                named = f"{field}.{location}"
            raise CallRefused(self.declaration.name, named, first["msg"]) from invalid

    def _structured(self, result: Any) -> dict[str, Any]:
        output = self.declaration.output
        if isinstance(output, Fact):
            if not isinstance(result, Declared) or result.fact is not output:
                raise OutputError(self.declaration.name, f"it declares {output.name}, so it returns facts.record({output.name})")
            return {}
        if not isinstance(result, output):
            raise OutputError(self.declaration.name, f"it returns {output.__name__}, and gave {type(result).__name__}")
        dumped: dict[str, Any] = result.model_dump(mode="json", by_alias=True, exclude_none=True)
        return dumped
