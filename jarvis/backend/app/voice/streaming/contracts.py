"""Async contracts for streaming voice stages.

These protocols keep producer, consumer, and processor responsibilities
separate while still allowing the implementation to work with async generators
and bounded queues. The contracts are intentionally small so future stages can
compose them without carrying extra framework baggage.
"""

from __future__ import annotations

from collections.abc import AsyncIterable, AsyncIterator
from typing import Protocol, TypeVar

from app.voice.coordination.primitives import CancellationToken

InputT = TypeVar("InputT")
OutputT = TypeVar("OutputT")


class StreamingProducer(Protocol[OutputT]):
	"""Anything that can yield stream items incrementally."""

	async def stream(self, *, cancellation_token: CancellationToken | None = None) -> AsyncIterator[OutputT]:
		...

	async def aclose(self) -> None:
		"""Optional cleanup hook called when the pipeline is tearing down."""
		...


class StreamingConsumer(Protocol[InputT]):
	"""Anything that can accept stream items one at a time."""

	async def consume(self, item: InputT, *, cancellation_token: CancellationToken | None = None) -> None:
		...

	async def aclose(self) -> None:
		"""Optional cleanup hook for consumers that hold resources."""
		...


class StreamingProcessor(Protocol[InputT, OutputT]):
	"""A stage that reads one stream and yields another."""

	async def process_stream(self, source: AsyncIterable[InputT], *, cancellation_token: CancellationToken | None = None) -> AsyncIterator[OutputT]:
		...

	async def aclose(self) -> None:
		"""Cleanup hook for processors that hold resources (files, devices)."""
		...


class IncrementalStreamingProcessor(Protocol[InputT, OutputT]):
	"""A processor that can handle input items and later flush buffered output."""

	async def process_item(self, item: InputT, *, cancellation_token: CancellationToken | None = None) -> AsyncIterator[OutputT]:
		...

	async def flush(self, *, cancellation_token: CancellationToken | None = None) -> AsyncIterator[OutputT]:
		...

	async def aclose(self) -> None:
		"""Ensure any owned resources are released deterministically."""
		...
