"""Central prompt management for the AI orchestration layer.

The goal of this file is simple: keep prompt text and prompt assembly in one
place. Beginner code often hard-codes system prompts directly inside routes or
service methods, which makes maintenance painful once the assistant grows.

By centralizing prompt creation here, the orchestrator can ask for a prompt
profile and a message list without caring how the text is assembled. That is a
small but important boundary: orchestration should coordinate work, not become
the home of prompt composition rules.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.ai.config import AISettings
from app.ai.schemas.ai_response import AIChatMessage, AIMessageRole
from app.core.logger import get_logger


class PromptProfile(BaseModel):
	"""Named prompt profile that can be reused by the orchestrator."""

	model_config = ConfigDict(extra="forbid")

	name: str
	system_prompt: str
	description: str | None = None
	metadata: dict[str, Any] = Field(default_factory=dict)


class PromptManager:
	"""Builds chat messages from a stable system prompt and optional context."""

	def __init__(self, settings: AISettings, logger=None) -> None:
		self._settings = settings
		self._logger = logger or get_logger(self.__class__.__name__)
		self._profiles: dict[str, PromptProfile] = {}
		self.register_profile(
			PromptProfile(
				name="default",
				system_prompt=settings.system_prompt,
				description="Default local assistant prompt",
				metadata={"source": "settings.system_prompt"},
			)
		)

	def register_profile(self, profile: PromptProfile) -> None:
		"""Store one reusable prompt profile.

		This keeps prompt definitions discoverable while still letting tests or
		future features swap the assistant style without touching orchestration.
		"""

		self._profiles[profile.name] = profile

	def get_profile(self, name: str | None = None) -> PromptProfile:
		"""Return the requested profile or the default profile if none is given."""

		profile_name = name or "default"
		if profile_name not in self._profiles:
			raise KeyError(f"Unknown prompt profile: {profile_name}")
		return self._profiles[profile_name]

	def build_system_prompt(
		self,
		*,
		profile_name: str | None = None,
		override: str | None = None,
		context_summary: str | None = None,
	) -> str:
		"""Assemble the final system prompt string.

		The order matters: explicit overrides win, then named profiles, then the
		default prompt from configuration. Optional context is appended as a
		separate section so the instruction text remains readable.
		"""

		if override and override.strip():
			base_prompt = override.strip()
		else:
			base_prompt = self.get_profile(profile_name).system_prompt.strip()

		if context_summary and context_summary.strip():
			return f"{base_prompt}\n\nContext:\n{context_summary.strip()}"
		return base_prompt

	def build_messages(
		self,
		user_text: str,
		*,
		history: list[AIChatMessage] | None = None,
		profile_name: str | None = None,
		override_system_prompt: str | None = None,
		context_summary: str | None = None,
	) -> list[AIChatMessage]:
		"""Create the full chat message list for the provider.

		The provider only wants a clean message list. This method is the place to
		apply prompt policy, add the system instruction, and trim history into a
		shape that Ollama can consume.
		"""

		messages: list[AIChatMessage] = []
		system_prompt = self.build_system_prompt(
			profile_name=profile_name,
			override=override_system_prompt,
			context_summary=context_summary,
		)
		if system_prompt:
			messages.append(AIChatMessage(role=AIMessageRole.SYSTEM, content=system_prompt))

		if history:
			messages.extend(self._normalize_history(history))

		clean_user_text = user_text.strip()
		if not clean_user_text:
			raise ValueError("user_text must not be empty")
		messages.append(AIChatMessage(role=AIMessageRole.USER, content=clean_user_text))
		self._logger.debug(
			"Prompt messages built",
			extra={"profile_name": profile_name or "default", "message_count": len(messages)},
		)
		return messages

	def _normalize_history(self, history: list[AIChatMessage]) -> list[AIChatMessage]:
		"""Keep history readable by dropping blank messages and duplicate system prompts."""

		normalized_messages: list[AIChatMessage] = []
		for message in history:
			content = message.content.strip()
			if not content:
				continue
			if message.role is AIMessageRole.SYSTEM:
				# The prompt manager owns the authoritative system prompt, so we do
				# not allow older system turns to compete with it here.
				continue
			normalized_messages.append(AIChatMessage(role=message.role, content=content))
		return normalized_messages
