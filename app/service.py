from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.agent.llm import ChatModel, LLMConfigurationError, OpenAIChatModel
from app.agent.loop import AgentLoopError, AgentRunner
from app.agent.prompts import build_system_prompt, build_task_prompt
from app.agent.tools import ToolRegistry
from app.config import Settings
from app.db import Repository
from app.models import Briefing


class AgentService:
    def __init__(
        self,
        settings: Settings,
        repository: Repository,
        model_factory: Callable[[], ChatModel] | None = None,
    ):
        self.settings = settings
        self.repository = repository
        self._model_factory = model_factory

    @property
    def model_available(self) -> bool:
        return self._model_factory is not None or self.settings.model_configured

    def _build_model(self) -> ChatModel:
        if self._model_factory is not None:
            return self._model_factory()
        if self.settings.llm_provider == "deepseek":
            return OpenAIChatModel(
                self.settings,
                api_key=self.settings.deepseek_api_key,
                base_url=self.settings.deepseek_base_url,
                model=self.settings.deepseek_model,
            )
        return OpenAIChatModel(self.settings)

    def create_run(self, subscription_id: int) -> Briefing | None:
        if self.repository.get_subscription(subscription_id) is None:
            return None
        return self.repository.create_briefing(subscription_id)

    async def run_new(self, subscription_id: int) -> Briefing | None:
        briefing = self.create_run(subscription_id)
        if briefing is None:
            return None
        return await self.run_briefing(briefing.id)

    async def run_briefing(self, briefing_id: int) -> Briefing | None:
        briefing = self.repository.get_briefing(briefing_id)
        if briefing is None:
            return None
        subscription = self.repository.get_subscription(briefing.subscription_id)
        if subscription is None:
            self.repository.fail_briefing(briefing_id, "Subscription no longer exists", [])
            return self.repository.get_briefing(briefing_id)

        trace: list[dict[str, Any]] = []
        try:
            model = self._build_model()
            tools = ToolRegistry(
                self.settings,
                repository=self.repository,
                subscription=subscription,
                briefing_id=briefing_id,
            )
            runner = AgentRunner(
                model,
                tools,
                max_steps=self.settings.agent_max_steps,
                required_tools={"save_briefing", "send_notification"},
            )
            result = await runner.run(
                [
                    {
                        "role": "system",
                        "content": build_system_prompt(subscription, self.settings.agent_max_steps),
                    },
                    {"role": "user", "content": build_task_prompt(subscription)},
                ]
            )
            trace = result.trace
            self.repository.update_briefing_trace(briefing_id, trace)
            current = self.repository.get_briefing(briefing_id)
            if current is None:
                return None
            if current.status == "saved":
                self.repository.mark_completed(briefing_id, trace)
                current = self.repository.get_briefing(briefing_id)
            if current.status != "completed":
                self.repository.fail_briefing(
                    briefing_id,
                    "Agent stopped without calling save_briefing.",
                    trace,
                )
            return self.repository.get_briefing(briefing_id)
        except LLMConfigurationError as exc:
            self.repository.fail_briefing(briefing_id, str(exc), trace)
            return self.repository.get_briefing(briefing_id)
        except AgentLoopError as exc:
            self.repository.fail_briefing(briefing_id, str(exc), exc.trace)
            return self.repository.get_briefing(briefing_id)
        except Exception as exc:
            self.repository.fail_briefing(briefing_id, f"{type(exc).__name__}: {exc}", trace)
            return self.repository.get_briefing(briefing_id)
