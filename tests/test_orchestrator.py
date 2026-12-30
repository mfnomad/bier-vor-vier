from typing import Any

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from app.config import Settings
from app.orchestrator import AgentExecutionError, run_orchestration


class ToolCallingModel(BaseChatModel):
    tools_available: list[str] = Field(default_factory=list)
    calls: list[str] = Field(default_factory=list)
    skip_tools: bool = False

    @property
    def _llm_type(self):
        return "test-tool-calling-model"

    def bind_tools(self, tools, **kwargs):
        return self.model_copy(update={"tools_available": [t.name for t in tools]})

    def _generate(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs: Any):
        if self.skip_tools or isinstance(messages[-1], ToolMessage):
            # Even an incorrect model summary cannot alter authoritative records/counts.
            message = AIMessage(content="There are 9999 venues.")
        else:
            name = self.tools_available[0]
            self.calls.append(name)
            message = AIMessage(
                content="",
                tool_calls=[
                    {"name": name, "args": {}, "id": f"tool-{len(self.calls)}", "type": "tool_call"}
                ],
            )
        return ChatResult(generations=[ChatGeneration(message=message)])


async def test_real_langchain_agents_delegate_and_call_csv_tool():
    model = ToolCallingModel()
    result = await run_orchestration(Settings(_env_file=None), "ollama", model=model)
    assert model.calls == ["run_radius_agent", "read_csv_and_filter"]
    assert result.llm_used is True
    assert len(result.venues) == 10
    assert result.summary.startswith("10 of 10")
    assert "9999" not in result.summary
    assert [event.agent for event in result.events] == [
        "head_agent",
        "head_agent",
        "radius_agent",
        "radius_agent",
        "head_agent",
    ]


async def test_no_delegation_fails_visibly_instead_of_fake_success():
    with pytest.raises(AgentExecutionError, match="Head agent"):
        await run_orchestration(
            Settings(_env_file=None), "ollama", model=ToolCallingModel(skip_tools=True)
        )


async def test_demo_is_explicit_and_runs_identical_filter():
    result = await run_orchestration(Settings(_env_file=None), "demo")
    assert result.llm_used is False
    assert result.model == "no LLM"
    assert result.provider == "demo"
    assert "No LLM was used" in result.summary
    assert len(result.venues) == 10
    assert result.events[1].agent == "radius_agent"


async def test_per_run_state_is_not_shared():
    import asyncio

    first, second = await asyncio.gather(
        run_orchestration(Settings(_env_file=None), "demo"),
        run_orchestration(Settings(_env_file=None), "demo"),
    )
    assert first.run_id != second.run_id
    assert len(first.events) == len(second.events) == 3
    first.venues.clear()
    assert len(second.venues) == 10


async def test_llm_agents_use_requested_radius():
    from app.schemas import SearchArea

    model = ToolCallingModel()
    result = await run_orchestration(
        Settings(_env_file=None), "ollama", area=SearchArea(radius_km=0.5), model=model
    )
    assert model.calls == ["run_radius_agent", "read_csv_and_filter"]
    assert [v.name for v in result.venues] == ["Jigger & Spoon"]
    assert result.area.radius_km == 0.5
    assert "0.5 km" in result.summary
    assert any("0.5 km" in event.action for event in result.events)


async def test_concurrent_selected_centers_remain_isolated():
    import asyncio

    from app.schemas import SearchArea

    near, far = await asyncio.gather(
        run_orchestration(Settings(_env_file=None), "demo", area=SearchArea(radius_km=30)),
        run_orchestration(
            Settings(_env_file=None),
            "demo",
            area=SearchArea(latitude=52.52, longitude=13.405, radius_km=30),
        ),
    )
    assert len(near.venues) == 10
    assert len(far.venues) == 0
    assert far.area.name == "Custom center"
    assert near.area.name == "HFT Stuttgart"
    assert len(far.excluded) == 10
    assert "Custom center" in far.summary
