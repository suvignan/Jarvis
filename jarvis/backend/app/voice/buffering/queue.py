"""Bounded async queue wrappers with backpressure tracking.

This module exists so every voice stage can share the same queue semantics:
bounded capacity, explicit overflow strategy, timing metrics, and deterministic
shutdown behavior. The wrapper keeps cancellation handling local so producers
and consumers do not need to reimplement queue edge cases.
"""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import Enum
from time import perf_counter
from typing import AsyncIterator, Generic, TypeVar

from app.voice.coordination.primitives import CancellationToken, PipelineCancelledError

T = TypeVar("T")


def _utc_now() -> datetime:
	return datetime.now(tz=UTC)


class QueueOverflowStrategy(str, Enum):
	"""How the queue should react when it reaches capacity."""

	BLOCK = "block"
	DROP_NEWEST = "drop_newest"
	DROP_OLDEST = "drop_oldest"
	RAISE = "raise"


@dataclass(slots=True)
class QueueMetrics:
	"""Lightweight snapshot of queue health and backpressure."""

	maxsize: int
	current_size: int = 0
	enqueued_count: int = 0
	dequeued_count: int = 0
	dropped_count: int = 0
	backpressure_events: int = 0
	enqueue_wait_seconds_total: float = 0.0
	dequeue_wait_seconds_total: float = 0.0
	last_enqueue_at: datetime | None = None
	last_dequeue_at: datetime | None = None
	closed: bool = False
	overflow_strategy: QueueOverflowStrategy = QueueOverflowStrategy.BLOCK


class QueueClosedError(RuntimeError):
	"""Raised when a caller interacts with a queue after shutdown."""


class QueueOverflowError(RuntimeError):
	"""Raised when the queue is configured to fail on overflow."""


class BoundedAsyncQueue(Generic[T]):
	"""A small bounded queue with explicit overflow and shutdown behavior.

	This implementation improves fairness and reduces wake-up stalls by
	notifying all waiters (`notify_all`) and publishing queue depth to an
	observability sink when available.
	"""

	def __init__(self, maxsize: int = 0, *, overflow_strategy: QueueOverflowStrategy = QueueOverflowStrategy.BLOCK, name: str = "voice_queue", observability: "VoiceObservabilitySink" | None = None) -> None:
		if maxsize < 0:
			raise ValueError("maxsize must be greater than or equal to zero")
		self._maxsize = maxsize
		self._overflow_strategy = overflow_strategy
		self._items: deque[T] = deque()
		self._condition = asyncio.Condition()
		self._closed = False
		self._metrics = QueueMetrics(maxsize=maxsize, overflow_strategy=overflow_strategy)
		self._name = name
		# lightweight observability hook; Noop if omitted
		try:
			from app.voice.observability.interfaces import NoopVoiceObservability

			self._observability = observability or NoopVoiceObservability()
		except Exception:
			self._observability = None

	@property
	def maxsize(self) -> int:
		return self._maxsize

	@property
	def is_closed(self) -> bool:
		return self._closed

	@property
	def current_size(self) -> int:
		return len(self._items)

	@property
	def metrics(self) -> QueueMetrics:
		return replace(self._metrics, current_size=len(self._items))

	def __len__(self) -> int:
		return len(self._items)

	def _is_full(self) -> bool:
		return self._maxsize > 0 and len(self._items) >= self._maxsize

	def _raise_if_closed(self) -> None:
		if self._closed:
			raise QueueClosedError("queue is closed")

	async def enqueue(self, item: T, *, cancellation_token: CancellationToken | None = None) -> bool:
		"""Insert an item while respecting the configured overflow policy."""

		start_time = perf_counter()
		async with self._condition:
			# Fast-fail if cancellation already requested for this pipeline
			if cancellation_token is not None and cancellation_token.is_cancelled:
				raise PipelineCancelledError(cancellation_token.reason or "pipeline cancelled")
			self._raise_if_closed()
			while self._is_full():
				self._metrics.backpressure_events += 1
				if self._overflow_strategy == QueueOverflowStrategy.BLOCK:
					# Poll the condition with a short timeout so cancellation remains responsive.
					try:
						await asyncio.wait_for(self._condition.wait(), timeout=0.05)
					except asyncio.TimeoutError:
						if cancellation_token is not None and cancellation_token.is_cancelled:
							raise PipelineCancelledError(cancellation_token.reason or "pipeline cancelled")
					self._raise_if_closed()
					continue
				if self._overflow_strategy == QueueOverflowStrategy.DROP_NEWEST:
					self._metrics.dropped_count += 1
					self._metrics.enqueue_wait_seconds_total += perf_counter() - start_time
					# observability: report dropped newest
					if self._observability:
						try:
							self._observability.record_dropped_chunks(self._name, 1, reason="drop_newest")
							self._observability.record_overflow_event(self._name, strategy=self._overflow_strategy.value, dropped_count=1, size=len(self._items), reason="drop_newest")
						except Exception:
							pass
					return False
				if self._overflow_strategy == QueueOverflowStrategy.DROP_OLDEST:
					self._items.popleft()
					self._metrics.dropped_count += 1
					if self._observability:
						try:
							self._observability.record_dropped_chunks(self._name, 1, reason="drop_oldest")
							self._observability.record_overflow_event(self._name, strategy=self._overflow_strategy.value, dropped_count=1, size=len(self._items), reason="drop_oldest")
						except Exception:
							pass
					break
				raise QueueOverflowError("queue is full")

			self._items.append(item)
			self._metrics.enqueued_count += 1
			self._metrics.current_size = len(self._items)
			self._metrics.last_enqueue_at = _utc_now()
			self._metrics.enqueue_wait_seconds_total += perf_counter() - start_time
			# Notify all waiters to avoid unfair wakeups under contention.
			self._condition.notify_all()
			if self._observability:
				try:
					self._observability.record_queue_depth(self._name, len(self._items), maxsize=self._maxsize)
				except Exception:
					pass
			return True

	async def put(self, item: T, *, cancellation_token: CancellationToken | None = None) -> bool:
		"""Alias for enqueue to keep the wrapper familiar to asyncio users."""

		return await self.enqueue(item, cancellation_token=cancellation_token)

	async def dequeue(self, *, cancellation_token: CancellationToken | None = None) -> T:
		"""Remove and return one item, waiting if necessary."""

		start_time = perf_counter()
		async with self._condition:
			while not self._items:
				if self._closed:
					raise QueueClosedError("queue is closed and empty")
				# Fast-fail on pipeline cancellation
				if cancellation_token is not None and cancellation_token.is_cancelled:
					raise PipelineCancelledError(cancellation_token.reason or "pipeline cancelled")
				self._metrics.backpressure_events += 1
				try:
					await asyncio.wait_for(self._condition.wait(), timeout=0.05)
				except asyncio.TimeoutError:
					if cancellation_token is not None and cancellation_token.is_cancelled:
						raise PipelineCancelledError(cancellation_token.reason or "pipeline cancelled")

			item = self._items.popleft()
			self._metrics.dequeued_count += 1
			self._metrics.current_size = len(self._items)
			self._metrics.last_dequeue_at = _utc_now()
			self._metrics.dequeue_wait_seconds_total += perf_counter() - start_time
			# Ensure all producers are awakened when an item is removed.
			self._condition.notify_all()
			if self._observability:
				try:
					self._observability.record_queue_depth(self._name, len(self._items), maxsize=self._maxsize)
				except Exception:
					pass
			return item

	async def get(self, *, cancellation_token: CancellationToken | None = None) -> T:
		"""Alias for dequeue to keep the wrapper familiar to asyncio users."""

		return await self.dequeue(cancellation_token=cancellation_token)

	async def close(self) -> None:
		"""Signal that no more items will be accepted or produced."""

		async with self._condition:
			self._closed = True
			self._metrics.closed = True
			# Notify all to release waiters promptly
			self._condition.notify_all()
			if self._observability:
				try:
					self._observability.record_pipeline_timing(self._name, None, 0.0)
				except Exception:
					pass

	async def flush(self) -> list[T]:
		"""Drain all currently buffered items immediately.

		This is used during shutdown so the queue can hand off or discard its
		remaining contents before the close step runs.
		"""

		async with self._condition:
			items = list(self._items)
			self._items.clear()
			self._metrics.current_size = 0
			self._metrics.dequeued_count += len(items)
			self._metrics.dequeue_wait_seconds_total += 0.0
			self._condition.notify_all()
			if self._observability:
				try:
					self._observability.record_queue_depth(self._name, 0, maxsize=self._maxsize)
				except Exception:
					pass
		return items

	async def aclose(self) -> None:
		"""Async close hook used by the pipeline scope."""

		await self.close()

	async def drain(self) -> AsyncIterator[T]:
		"""Yield items until the queue is closed and empty."""

		while True:
			try:
				yield await self.dequeue()
			except QueueClosedError:
				break
