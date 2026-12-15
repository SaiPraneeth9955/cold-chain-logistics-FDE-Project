"""Shared LangGraph runtime for the command line and dispatch console."""

import os
import uuid
from pathlib import Path
from typing import Annotated, TypedDict

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition

from src.agent_tools import fetch_corridor_conditions, query_telemetry_db, search_compliance_sop

AGENT_LLM_SETTING = os.getenv("Agent_llm", "OLLAMA").strip().upper()
SYSTEM_PROMPT = SystemMessage(
    content=(Path(__file__).resolve().parent / "prompts/system_prompt.txt").read_text(encoding="utf-8")
)
FDE_TOOLS = [query_telemetry_db, fetch_corridor_conditions, search_compliance_sop]


def build_reasoner():
    if AGENT_LLM_SETTING == "OLLAMA":
        from langchain_ollama import ChatOllama

        model = ChatOllama(model="qwen2.5:7b", temperature=0, num_predict=1024)
    elif AGENT_LLM_SETTING == "OPENAI":
        from langchain_openai import ChatOpenAI

        key = os.getenv("OPENAI_API_KEY")
        if not key:
            raise ValueError("OPENAI_API_KEY is required for the OPENAI profile.")
        model = ChatOpenAI(model="gpt-5-mini", api_key=key, timeout=45, max_retries=1)
    elif AGENT_LLM_SETTING == "DEEPSEEK":
        from langchain_openai import ChatOpenAI

        key = os.getenv("DEEPSEEK_API_KEY")
        if not key:
            raise ValueError("DEEPSEEK_API_KEY is required for the DEEPSEEK profile.")
        model = ChatOpenAI(
            model="deepseek-flash", api_key=key, base_url="https://api.deepseek.com",
            extra_body={"thinking": {"type": "disabled"}}, timeout=45, max_retries=1,
        )
    else:
        raise ValueError("Agent_llm must be OLLAMA, OPENAI or DEEPSEEK.")
    return model.bind_tools(FDE_TOOLS)


class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]


def build_agent(reasoner):
    def reasoning_node(state: AgentState):
        response = reasoner.invoke([SYSTEM_PROMPT, *state["messages"]])
        return {"messages": [response]}

    graph = StateGraph(AgentState)
    graph.add_node("reasoner", reasoning_node)
    graph.add_node("tools", ToolNode(FDE_TOOLS))
    graph.add_edge(START, "reasoner")
    graph.add_conditional_edges("reasoner", tools_condition)
    graph.add_edge("tools", "reasoner")
    return graph.compile(checkpointer=MemorySaver())


def run_cli():
    agent = build_agent(build_reasoner())
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    print(f"Cold-chain dispatch assistant ({AGENT_LLM_SETTING}). Enter 'exit' to quit.")
    while True:
        try:
            user_input = input("\nDispatcher > ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if user_input.lower() in {"exit", "quit"}:
            break
        if not user_input:
            continue
        try:
            for event in agent.stream(
                {"messages": [HumanMessage(content=user_input)]}, config=config, stream_mode="updates",
            ):
                if "tools" in event:
                    print("  [Tools returned results]")
                if "reasoner" in event:
                    latest = event["reasoner"]["messages"][-1]
                    if latest.content and not latest.tool_calls:
                        print(latest.content)
        except Exception:
            print("Agent execution failed. Check the configured model and services.")
            config = {"configurable": {"thread_id": str(uuid.uuid4())}}


if __name__ == "__main__":
    run_cli()
