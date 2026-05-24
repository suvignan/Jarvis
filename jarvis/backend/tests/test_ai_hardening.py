from __future__ import annotations

import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path

from app.ai.config import AISettings
from app.ai.context.context_manager import ConversationContextManager
from app.ai.orchestration.ai_orchestrator import AIOrchestrationService, AIRequestLifecycle
from app.ai.parsers.response_parser import ResponseParser
from app.ai.prompts.prompt_manager import PromptManager
from app.ai.providers.ollama_provider import OllamaProvider
from app.ai.schemas.ai_response import AIChatMessage, AIMessageRole, AIRequestContext, AIResponse, AIStreamChunk
from app.ai.streaming.stream_handler import StreamHandler
from app.core.config import AppSettings


def build_app_settings(base_dir: Path) -> AppSettings:
	return AppSettings(
		app_name="Jarvis",
		app_version="0.1.0",
		environment="test",
		debug=True,
		api_prefix="/api",
		backend_root=base_dir,
		project_root=base_dir,
		logs_dir=base_dir / "logs",
		runtime_dir=base_dir / "runtime",
		audio_input_dir=base_dir / "runtime" / "audio" / "input",
		audio_output_dir=base_dir / "runtime" / "audio" / "output",
		temp_dir=base_dir / "runtime" / "tmp",
		models_dir=base_dir / "models",
	)


class FakeObservability:
	def __init__(self) -> None:
		self.started: list[str] = []
		self.finished: list[str] = []
		self.failed: list[str] = []
		self.chunks: list[tuple[int, int]] = []

	def log_request_started(self, lifecycle) -> None:
		self.started.append(lifecycle.request_id)

	def log_request_finished(self, lifecycle, *, response_length=None, finish_reason=None) -> None:
		self.finished.append(lifecycle.request_id)

	def log_request_failed(self, lifecycle, error: Exception) -> None:
		self.failed.append(str(error))

	def log_stream_chunk(self, lifecycle, chunk_index: int, chunk_length: int) -> None:
		self.chunks.append((chunk_index, chunk_length))

	@asynccontextmanager
	async def track_operation(self, operation_name: str):
		yield


class FakeProvider:
	provider_name = "ollama"

	def __init__(self, response_text: str = "assistant reply") -> None:
		self.default_model = "fake-model"
		self.response_text = response_text
		self.generate_calls: list[list[AIChatMessage]] = []
		self.stream_calls: list[list[AIChatMessage]] = []

	async def generate(self, messages, *, request_context=None):
		self.generate_calls.append(list(messages))
		return {
			"model": request_context.model if request_context and request_context.model else self.default_model,
			"message": {"content": self.response_text},
			"done_reason": "stop",
		}

	async def stream(self, messages, *, request_context=None):
		self.stream_calls.append(list(messages))
		yield {
			"provider": self.provider_name,
			"model": self.default_model,
			"delta": "hel",
			"accumulated_text": "hel",
			"done": False,
		}
		yield {
			"provider": self.provider_name,
			"model": self.default_model,
			"delta": "lo",
			"accumulated_text": "hello",
			"done": True,
		}


class FakeAsyncStream:
	def __init__(self, chunks):
		self._chunks = list(chunks)

	def __aiter__(self):
		self._iterator = iter(self._chunks)
		return self

	async def __anext__(self):
		try:
			return next(self._iterator)
		except StopIteration as exc:
			raise StopAsyncIteration from exc


class TestAIResponseParsing(unittest.TestCase):
	def setUp(self) -> None:
		self.temp_dir = tempfile.TemporaryDirectory()
		self.addCleanup(self.temp_dir.cleanup)
		self.app_settings = build_app_settings(Path(self.temp_dir.name))
		self.ai_settings = AISettings.from_app_settings(self.app_settings)

	def test_parser_normalizes_response(self) -> None:
		parser = ResponseParser()
		lifecycle = AIRequestLifecycle(request_id="req-1", provider="ollama", model="fake-model")
		result = parser.parse_response(
			{
				"model": "fake-model",
				"message": {"content": '{"answer": "ok"}'},
				"done_reason": "stop",
				"prompt_eval_count": 2,
				"eval_count": 3,
				"extra": "value",
			},
			request_context=AIRequestContext(request_id="req-1", provider="ollama", model="fake-model"),
			lifecycle=lifecycle,
		)
		self.assertEqual(result.content, '{"answer": "ok"}')
		self.assertEqual(result.parsed_content, {"answer": "ok"})
		self.assertEqual(result.finish_reason, "stop")
		self.assertEqual(result.usage.total_tokens, 5)
		self.assertEqual(result.metadata["extra"], "value")

	def test_parser_normalizes_stream_chunk(self) -> None:
		parser = ResponseParser()
		chunk = parser.parse_stream_chunk(
			{
				"provider": "ollama",
				"model": "fake-model",
				"delta": "hel",
				"accumulated_text": "hel",
				"done": False,
			},
			request_context=AIRequestContext(request_id="req-2", provider="ollama", model="fake-model"),
			chunk_index=0,
			accumulated_text="",
		)
		self.assertEqual(chunk.delta, "hel")
		self.assertFalse(chunk.done)
		self.assertEqual(chunk.accumulated_text, "hel")


class TestConversationContextManager(unittest.TestCase):
	def test_records_and_trims_history(self) -> None:
		manager = ConversationContextManager(max_messages=4)
		request_context = AIRequestContext(request_id="req-1", conversation_id="conv-1", metadata={"source": "test"})
		for index in range(3):
			manager.record_turn(
				"conv-1",
				user_message=AIChatMessage(role=AIMessageRole.USER, content=f"user {index}"),
				assistant_message=AIChatMessage(role=AIMessageRole.ASSISTANT, content=f"assistant {index}"),
				request_context=request_context,
			)
		history = manager.get_history("conv-1")
		self.assertEqual(len(history), 4)
		self.assertEqual(history[0].content, "user 1")
		manager.set_context_summary("conv-1", "short summary")
		self.assertEqual(manager.get_context_summary("conv-1"), "short summary")


class TestOllamaProvider(unittest.TestCase):
	def setUp(self) -> None:
		self.temp_dir = tempfile.TemporaryDirectory()
		self.addCleanup(self.temp_dir.cleanup)
		self.app_settings = build_app_settings(Path(self.temp_dir.name))
		self.ai_settings = AISettings.from_app_settings(self.app_settings)

	def test_build_payload_uses_request_context(self) -> None:
		provider = OllamaProvider(self.ai_settings)
		payload = provider._build_payload(
			[AIChatMessage(role=AIMessageRole.USER, content="hello")],
			stream=True,
			request_context=AIRequestContext(model="override-model", metadata={"options": {"temperature": 0.2}}),
		)
		self.assertEqual(payload["model"], "override-model")
		self.assertTrue(payload["stream"])
		self.assertEqual(payload["options"]["temperature"], 0.2)


class TestAIOrchestration(unittest.IsolatedAsyncioTestCase):
	async def asyncSetUp(self) -> None:
		self.temp_dir = tempfile.TemporaryDirectory()
		self.addAsyncCleanup(self.temp_dir.cleanup)
		self.app_settings = build_app_settings(Path(self.temp_dir.name))
		self.ai_settings = AISettings.from_app_settings(self.app_settings)

	async def test_generate_response_records_turn_and_returns_response(self) -> None:
		provider = FakeProvider("assistant reply")
		prompt_manager = PromptManager(self.ai_settings)
		parser = ResponseParser()
		context_manager = ConversationContextManager(max_messages=self.ai_settings.max_context_messages)
		observability = FakeObservability()
		service = AIOrchestrationService(
			settings=self.ai_settings,
			provider=provider,
			prompt_manager=prompt_manager,
			response_parser=parser,
			observability=observability,
			context_manager=context_manager,
		)

		response = await service.generate_response("Hello", conversation_id="conv-1")

		self.assertEqual(response.content, "assistant reply")
		self.assertEqual(len(context_manager.get_history("conv-1")), 2)
		self.assertEqual(observability.started, [response.request_id])
		self.assertEqual(observability.finished, [response.request_id])

	async def test_stream_response_yields_chunks(self) -> None:
		provider = FakeProvider("assistant reply")
		prompt_manager = PromptManager(self.ai_settings)
		parser = ResponseParser()
		context_manager = ConversationContextManager(max_messages=self.ai_settings.max_context_messages)
		observability = FakeObservability()
		service = AIOrchestrationService(
			settings=self.ai_settings,
			provider=provider,
			prompt_manager=prompt_manager,
			response_parser=parser,
			observability=observability,
			context_manager=context_manager,
		)

		chunks = []
		async for chunk in service.stream_response("Hello", conversation_id="conv-1"):
			chunks.append(chunk)

		self.assertEqual([chunk.delta for chunk in chunks], ["hel", "lo"])
		self.assertEqual(chunks[-1].accumulated_text, "hello")
		self.assertEqual(len(context_manager.get_history("conv-1")), 2)
		self.assertGreaterEqual(len(observability.chunks), 2)


class TestStreamingHelpers(unittest.IsolatedAsyncioTestCase):
	async def test_stream_handler_collects_final_text(self) -> None:
		handler = StreamHandler()
		parser = ResponseParser()
		request_context = AIRequestContext(request_id="req-1", provider="ollama", model="fake-model")
		text = await handler.collect_text(
			FakeAsyncStream(
				[
					{"provider": "ollama", "model": "fake-model", "delta": "hel", "accumulated_text": "hel", "done": False},
					{"provider": "ollama", "model": "fake-model", "delta": "lo", "accumulated_text": "hello", "done": True},
				]
			),
			request_context=request_context,
			parser=parser,
		)
		self.assertEqual(text, "hello")
