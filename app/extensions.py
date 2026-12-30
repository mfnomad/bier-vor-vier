"""Reserved for more specialist agents: budget, opening hours, or recommendations."""

from collections.abc import Callable

from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool


def build_additional_agent_tools(
    model: BaseChatModel,
    record: Callable[[str, str], None],
) -> list[BaseTool]:
    """Return @tool-wrapped subagents to expose to the head agent.

    Example implementation:
        specialist = create_agent(model, tools=[your_tool], system_prompt="...")
        @tool
        async def run_specialist() -> str:
            '''Delegate to the new specialist.'''
            record("head_agent", "Started specialist")
            result = await specialist.ainvoke({"messages": [...]})
            return result["messages"][-1].text
        return [run_specialist]

    No placeholder agents are executed or represented as completed work.
    """
    return []
