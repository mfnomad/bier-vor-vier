"""Head agent -> radius subagent -> CSV filtering tool.

Each request owns its tools and result state. Never trust an LLM to supply venue records.
Run from the command line: python -m app.orchestrator --provider ollama
"""

import argparse
import asyncio
import json
from time import perf_counter
from uuid import uuid4

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langchain_core.tools import tool

from app.catalog import load_and_filter
from app.config import CENTER_LAT, CENTER_LON, RADIUS_KM, Provider, Settings
from app.models import build_model
from app.schemas import Area, FilterResult, RunEvent, RunResult, SearchArea


class AgentExecutionError(RuntimeError):
    pass


async def run_orchestration(
    settings: Settings,
    provider: Provider | None = None,
    *,
    area: SearchArea | None = None,
    model: BaseChatModel | None = None,
) -> RunResult:
    provider = provider or settings.llm_provider
    selected_area = Area.from_search(area or SearchArea())
    area_description = (
        f"{selected_area.radius_km:g} km of {selected_area.name} "
        f"({selected_area.latitude:.6f}, {selected_area.longitude:.6f})"
    )
    started = perf_counter()
    events: list[RunEvent] = []
    filtered: FilterResult | None = None
    radius_finished = False

    def record(agent: str, action: str) -> None:
        # Log public actions only. No prompts, private reasoning, or credentials.
        events.append(
            RunEvent(agent=agent, action=action, elapsed_ms=int((perf_counter() - started) * 1000))
        )

    @tool
    def read_csv_and_filter() -> str:
        """Read the CSV and filter to this request's selected center and radius.

        The application supplies validated coordinates and a radius up to 30 km.
        This tool performs all distance calculations in Python. No arguments needed.
        """
        nonlocal filtered
        if filtered is None:
            filtered = load_and_filter(settings, selected_area)
            record(
                "radius_agent",
                (
                    f"Read {filtered.total_entries} CSV rows; kept {len(filtered.venues)} within "
                    f"{area_description}; excluded {len(filtered.excluded)}."
                ),
            )
        # Send only small, authoritative counts to the model to keep token usage low.
        return json.dumps(
            {
                "total": filtered.total_entries,
                "included": len(filtered.venues),
                "excluded": len(filtered.excluded),
                "radius_km": selected_area.radius_km,
                "center": [selected_area.latitude, selected_area.longitude],
            }
        )

    async def invoke_required(agent, prompt: str, completed, label: str):
        result = await agent.ainvoke(
            {"messages": [HumanMessage(content=prompt)]}, {"recursion_limit": 10}
        )
        if not completed():
            # Tiny local models occasionally answer without calling a tool. One bounded
            # corrective attempt; never pretend the model delegated when it did not.
            result = await agent.ainvoke(
                {
                    "messages": [
                        *result["messages"],
                        HumanMessage(
                            content="You must call the required tool now before finishing."
                        ),
                    ]
                },
                {"recursion_limit": 10},
            )
        if not completed():
            raise AgentExecutionError(f"{label} did not call its required tool. Try rerunning.")
        return result

    async def execute() -> tuple[str, str]:
        nonlocal radius_finished
        if provider == "demo":
            record("head_agent", "Demo: dispatching the radius tool without an LLM.")
            await read_csv_and_filter.ainvoke({})
            record("head_agent", "Demo workflow complete. No model was called.")
            return "No LLM was used. The same Python radius tool produced these results.", ""

        llm = model if model is not None else build_model(settings, provider)
        radius_agent = create_agent(
            llm,
            tools=[read_csv_and_filter],
            system_prompt=(
                "You are the radius filtering subagent. You MUST call read_csv_and_filter "
                "before answering. The tool reads the CSV and performs all geography. "
                "Report its included/excluded counts in one short sentence. "
                "Do not invent locations, prices, or distances. Do not output reasoning."
            ),
            name="radius_agent",
        )

        @tool
        async def run_radius_agent() -> str:
            """Delegate CSV filtering for the application's selected search area.

            Always run this subagent before providing the final result. No arguments needed.
            """
            nonlocal radius_finished
            if radius_finished and filtered is not None:
                return json.dumps(
                    {"included": len(filtered.venues), "excluded": len(filtered.excluded)}
                )
            record("head_agent", "Started radius_agent.")
            await invoke_required(
                radius_agent,
                f"Read the CSV and keep entries within {area_description}.",
                lambda: filtered is not None,
                "Radius agent",
            )
            radius_finished = True
            record("radius_agent", "Returned the verified filter result to the head agent.")
            return json.dumps(
                {
                    "included": len(filtered.venues),
                    "excluded": len(filtered.excluded),
                    "total": filtered.total_entries,
                }
            )

        # EXTENSION POINT: implement additional specialist agents in app/extensions.py,
        # wrap each with @tool as above, and append the tool here. Update the head prompt
        # to describe when to use it. Keep the mandatory radius step and canonical data.
        from app.extensions import build_additional_agent_tools

        head_agent = create_agent(
            llm,
            tools=[run_radius_agent, *build_additional_agent_tools(llm, record)],
            system_prompt=(
                "You are the head agent for a Stuttgart venue map. You MUST call "
                "run_radius_agent to delegate CSV filtering before responding. "
                "Use the tool counts to give one short final sentence. The center and "
                "radius come from the validated request. Do not change them, do distance math, "
                "invent venue records, or output reasoning."
            ),
            name="head_agent",
        )
        record("head_agent", f"Started with {provider} / {settings.model_name(provider)}.")
        output = await invoke_required(
            head_agent,
            f"Find CSV venues within {area_description}. Start the subagent.",
            lambda: radius_finished,
            "Head agent",
        )
        record("head_agent", "Orchestration complete.")
        return "", output["messages"][-1].text

    async with asyncio.timeout(settings.run_timeout_seconds):
        demo_note, report = await execute()
    if filtered is None:
        raise AgentExecutionError("The CSV filtering tool did not produce a result")
    summary = (
        f"{len(filtered.venues)} of {filtered.total_entries} venues are within "
        f"{selected_area.radius_km:g} km of {selected_area.name}. "
        f"{len(filtered.excluded)} excluded."
    )
    if demo_note:
        summary += " " + demo_note
    return RunResult(
        **filtered.model_dump(),
        run_id=str(uuid4()),
        provider=provider,
        model=settings.model_name(provider),
        summary=summary,
        agent_report=report,
        events=events,
        duration_ms=int((perf_counter() - started) * 1000),
        llm_used=provider != "demo",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Stuttgart venue agent workflow")
    parser.add_argument("--provider", choices=["ollama", "openai", "demo"], default=None)
    parser.add_argument("--latitude", type=float, default=CENTER_LAT)
    parser.add_argument("--longitude", type=float, default=CENTER_LON)
    parser.add_argument("--radius-km", type=float, default=RADIUS_KM)
    args = parser.parse_args()
    try:
        area = SearchArea(
            latitude=args.latitude, longitude=args.longitude, radius_km=args.radius_km
        )
    except ValueError as exc:
        parser.error(str(exc))
    result = asyncio.run(run_orchestration(Settings(), args.provider, area=area))
    print(result.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
