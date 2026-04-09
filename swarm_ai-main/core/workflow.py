from __future__ import annotations
from langgraph.graph import StateGraph, START, END

from core.state import SwarmState
from core.nodes import (
    initialize_node,
    generate_node,
    score_node,
    evolve_node,
    synthesize_node,
    error_node,
)

from config import settings
import re
from langchain_groq import ChatGroq
from langchain_core.messages import HumanMessage

async def determine_num_agents(problem: str) -> int:
    """Uses a small, fast LLM to estimate how many agents this prompt needs."""
    try:
        # Use a fast free model from Groq
        llm = ChatGroq(
            model="llama-3.1-8b-instant", 
            api_key=settings.GROQ_API_KEY,
            temperature=0.1,
            max_tokens=20
        )
        prompt = (
            f"Analyze the complexity of this problem: '{problem}'.\n"
            "How many distinct micro-agent perspectives (between 3 and 20) are needed to solve it? "
            "For simple tasks, output 3. For very complex ambiguous tasks, output up to 20. "
            "Return ONLY a single integer. No text, no explanation."
        )
        response = await llm.ainvoke([HumanMessage(content=prompt)])
        
        match = re.search(r'\d+', response.content)
        if match:
            return max(3, min(20, int(match.group())))
    except Exception as e:
        print(f"Failed to determine agents dynamically: {e}")
    
    return settings.SWARM_NUM_AGENTS


def _route_after_scoring(state: SwarmState) -> str:
    if state.get("error"):
        return "error"

    current  = state.get("current_iteration", 0)
    max_iter = state.get("max_iterations", settings.SWARM_NUM_ITERATIONS)

    if current < max_iter:
        return "evolve"
    return "finish"


def build_graph():
    graph = StateGraph(SwarmState)

    graph.add_node("initialize", initialize_node)
    graph.add_node("generate",   generate_node)
    graph.add_node("score",      score_node)
    graph.add_node("evolve",     evolve_node)
    graph.add_node("synthesize", synthesize_node)
    graph.add_node("error",      error_node)

    graph.add_edge(START, "initialize")
    graph.add_edge("initialize", "generate")
    graph.add_edge("generate",   "score")

    graph.add_conditional_edges(
        "score",
        _route_after_scoring,
        {
            "evolve":  "evolve",
            "finish":  "synthesize",
            "error":   "error",
        },
    )

    graph.add_edge("evolve", "generate")
    graph.add_edge("synthesize", END)
    graph.add_edge("error",      END)

    return graph.compile()


async def run_swarm(
    problem: str,
    num_agents: int = None,
    num_iterations: int = None,
    batch_size: int = None,
) -> dict:

    graph = build_graph()

    if num_agents is None:
        dynamic_agents = await determine_num_agents(problem)
        print(f"[Swarm Engine] Small LLM analyzed the task and assigned {dynamic_agents} agents.")
    else:
        dynamic_agents = num_agents

    initial_state: SwarmState = {
        "problem": problem,
        "max_iterations": num_iterations or settings.SWARM_NUM_ITERATIONS,
        "batch_size": batch_size or settings.SWARM_BATCH_SIZE,
        "num_agents": dynamic_agents,
        "memory": None,
        "factory": None,
        "current_iteration": 0,
        "final_output": None,
        "error": None,
    }

    final_state = await graph.ainvoke(initial_state)
    return final_state