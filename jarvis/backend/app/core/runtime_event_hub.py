"""Process-local runtime event hub for realtime frontend subscriptions.

The backend already owns the authoritative runtime state. This hub only
fan-outs runtime events to websocket subscribers so the frontend can render a
live visualization layer without owning orchestration.
"""

from __future__ import annotations

from asyncio import Queue, QueueEmpty, QueueFull
from datetime import UTC, datetime
from typing import Any


def _utc_millis() -> int:
	return int(datetime.now(tz=UTC).timestamp() * 1000)


class RuntimeEventHub:
	"""Broadcast runtime events to connected websocket clients."""

	def __init__(self, *, max_queue_size: int = 256) -> None:
		self._max_queue_size = max_queue_size
		self._subscribers: set[Queue[dict[str, Any]]] = set()

	def subscribe(self, *, maxsize: int | None = None) -> Queue[dict[str, Any]]:
		queue: Queue[dict[str, Any]] = Queue(maxsize=maxsize or self._max_queue_size)
		self._subscribers.add(queue)
		return queue

	def unsubscribe(self, queue: Queue[dict[str, Any]]) -> None:
		self._subscribers.discard(queue)

	def publish(self, event_type: str, *, payload: dict[str, Any] | None = None, **extra: Any) -> dict[str, Any]:
		event: dict[str, Any] = {
			"type": event_type,
			"timestamp": _utc_millis(),
			"payload": payload or {},
		}
		if extra:
			event.update(extra)

		for queue in tuple(self._subscribers):
			try:
				queue.put_nowait(event)
			except QueueFull:
				try:
					queue.get_nowait()
				except QueueEmpty:
					pass
				try:
					queue.put_nowait(event)
				except QueueFull:
					pass
			except Exception:
				self._subscribers.discard(queue)

		return event


_runtime_event_hub: RuntimeEventHub | None = None


def get_runtime_event_hub() -> RuntimeEventHub:
	global _runtime_event_hub
	if _runtime_event_hub is None:
		_runtime_event_hub = RuntimeEventHub()
	return _runtime_event_hub


def reset_runtime_event_hub() -> None:
	global _runtime_event_hub
	_runtime_event_hub = None
