from typing import Annotated, TypedDict
import operator

from langchain_core.messages import BaseMessage
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition
from sqlalchemy.ext.asyncio import AsyncSession

from assistant.services.llm_gateway import LLMGateway
from assistant.services.assistant_tools import build_assistant_tools


class LLMState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    assistant_type: str
    conversation_id: str | None
    model_id: int | None
    response: str
    usage_records: Annotated[list[dict], operator.add]


def build_llm_graph(session: AsyncSession):

    tools_by_type = build_assistant_tools(session)

    all_tools = [
        tool for assistant_tools in tools_by_type.values() for tool in assistant_tools
    ]

    async def call_llm(state: LLMState):

        assistant_type = state["assistant_type"]
        selected_tools = tools_by_type.get(assistant_type, [])

        result = await LLMGateway(session).invoke(
            messages=state["messages"],
            assistant_type=assistant_type,
            conversation_id=state["conversation_id"],
            model_id=state["model_id"],
            tools=selected_tools or None,
        )

        content = (
            result.content if isinstance(result.content, str) else str(result.content)
        )

        return {
            "messages": [result.message],
            "response": content,
            "usage_records": [
                {
                    "request_id": result.request_id,
                    "provider": result.provider,
                    "model_name": result.model_name,
                    "input_tokens": result.input_tokens,
                    "output_tokens": result.output_tokens,
                    "total_cost": result.total_cost,
                }
            ],
        }

    workflow = StateGraph(LLMState)

    workflow.add_node("llm", call_llm)
    workflow.add_node("tools", ToolNode(all_tools))

    workflow.add_edge(START, "llm")

    workflow.add_conditional_edges(
        "llm",
        tools_condition,
        {
            "tools": "tools",
            END: END,
        },
    )

    workflow.add_edge("tools", "llm")

    return workflow.compile()
