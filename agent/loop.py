"""LangGraph agent: observe -> propose -> policy -> execute; interrupt for approval (owner: shyam-1905)."""
from typing import TypedDict

from langgraph.graph import END, START, StateGraph


class State(TypedDict, total=False):
    request_id: str
    observation: str
    proposed: dict
    decision: str


def observe(s: State) -> State:
    return {"observation": ""}  # TODO: browser.observe()


def propose(s: State) -> State:
    return {"proposed": {}}  # TODO: model call (MODEL_LOOP)


def policy(s: State) -> State:
    return {"decision": "allow"}  # TODO: agent.policy.check


def build(checkpointer=None):
    g = StateGraph(State)
    for n, f in [("observe", observe), ("propose", propose), ("policy", policy)]:
        g.add_node(n, f)
    g.add_edge(START, "observe")
    g.add_edge("observe", "propose")
    g.add_edge("propose", "policy")
    g.add_edge("policy", END)
    return g.compile(checkpointer=checkpointer)
