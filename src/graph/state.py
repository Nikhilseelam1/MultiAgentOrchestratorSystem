"""Typed shared graph state definitions for LangGraph workflows.

Defines the durable and working execution context schemas, explicit state
boundaries (InputState, OutputState, AgentState), reducers, and serialization
guarantees for the multi-agent orchestration graph.
"""

import enum
import sys
import uuid
from typing import Annotated, Any

if sys.version_info >= (3, 11):
    from typing import NotRequired, TypedDict
else:
    from typing_extensions import NotRequired, TypedDict

DEFAULT_MAX_RETRIES: int = 3


class GraphStatus(str, enum.Enum):
    """Lifecycle and execution status of the graph workflow.

    Aligned with RunStatus and TaskStatus in src/db/models.py.
    """

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    ESCALATED = "ESCALATED"
    CANCELLED = "CANCELLED"


class ExecutionRoute(str, enum.Enum):
    """Designated routing targets within the agent graph."""

    ROUTER = "router"
    RESEARCHER = "researcher"
    EXECUTOR = "executor"
    CRITIC = "critic"
    ESCALATE = "escalate"
    FINALIZE = "finalize"


def append_list(existing: list[Any] | None, new_items: list[Any] | None) -> list[Any]:
    """Reducer that immutably appends new items to an existing list.

    Handles None safely and returns a new list instance to preserve reducer purity.
    """
    result = list(existing) if existing is not None else []
    if new_items is not None:
        result.extend(new_items)
    return result


def merge_dict(
    existing: dict[str, Any] | None, new_data: dict[str, Any] | None
) -> dict[str, Any]:
    """Reducer that immutably merges new key-value pairs into an existing dict.

    Handles None safely and returns a new dict instance.
    """
    result = dict(existing) if existing is not None else {}
    if new_data is not None:
        result.update(new_data)
    return result


class MessagePayload(TypedDict, total=False):
    """Episodic message record within the graph state."""

    role: str
    content: str
    agent_role: str | None
    metadata: dict[str, Any]


class ToolCallRecord(TypedDict, total=False):
    """Record of a tool invocation planned or executed during graph run."""

    id: str
    tool_name: str
    input_arguments: dict[str, Any]
    output_result: dict[str, Any] | None
    status: str
    error_message: str | None
    duration_ms: float | None


class RetrievedDoc(TypedDict, total=False):
    """Context document retrieved by the researcher agent."""

    doc_id: str
    content: str
    source: str | None
    score: float | None
    metadata: dict[str, Any]


class HITLContext(TypedDict, total=False):
    """Human-in-the-loop escalation request and decision context."""

    request_id: str | None
    reason: str
    status: str
    decision: str | None
    decision_payload: dict[str, Any] | None


class InputState(TypedDict):
    """Public input state schema accepted when starting the graph."""

    task_id: str
    run_id: str
    input_data: dict[str, Any]
    max_retries: NotRequired[int]
    metadata: NotRequired[dict[str, Any]]


class OutputState(TypedDict):
    """Public output state schema produced when the graph run concludes."""

    task_id: str
    run_id: str
    status: str
    result: NotRequired[dict[str, Any] | None]
    error_message: NotRequired[str | None]
    retry_count: NotRequired[int]


class AgentState(TypedDict):
    """Shared working graph state representing complete execution context.

    All fields are plain JSON-serializable types with zero live connections,
    sessions, or callables to guarantee checkpointing and persistence compatibility.
    """

    # Identifiers & original task input
    task_id: str
    run_id: str
    input_data: dict[str, Any]

    # Node execution & flow control
    current_node: str | None
    step_count: int
    route: str | None
    plan: list[str]
    status: str

    # Accumulated data with explicit reducers
    messages: Annotated[list[MessagePayload], append_list]
    retrieved_context: Annotated[list[RetrievedDoc], append_list]
    tool_calls: Annotated[list[ToolCallRecord], append_list]
    metadata: Annotated[dict[str, Any], merge_dict]

    # Evaluation & reflection
    confidence_score: float | None
    critic_feedback: str | None

    # Result & Human-in-the-loop
    result: dict[str, Any] | None
    hitl_context: HITLContext | None

    # Error handling & retries
    retry_count: int
    max_retries: int
    error_message: str | None


def create_initial_state(
    task_id: str | uuid.UUID,
    run_id: str | uuid.UUID,
    input_data: dict[str, Any] | None = None,
    *,
    max_retries: int = DEFAULT_MAX_RETRIES,
    metadata: dict[str, Any] | None = None,
) -> AgentState:
    """Construct a fully populated AgentState with clean default values.

    Args:
        task_id: Durable task identifier (string or UUID).
        run_id: Execution run identifier (string or UUID).
        input_data: Original input payload submitted with the task.
        max_retries: Maximum permitted retries before failure/escalation.
        metadata: Initial task/run metadata.

    Returns:
        A complete AgentState dictionary ready for graph execution.
    """
    return {
        "task_id": str(task_id),
        "run_id": str(run_id),
        "input_data": dict(input_data) if input_data is not None else {},
        "current_node": None,
        "step_count": 0,
        "route": None,
        "plan": [],
        "status": GraphStatus.PENDING.value,
        "messages": [],
        "retrieved_context": [],
        "tool_calls": [],
        "metadata": dict(metadata) if metadata is not None else {},
        "confidence_score": None,
        "critic_feedback": None,
        "result": None,
        "hitl_context": None,
        "retry_count": 0,
        "max_retries": max_retries,
        "error_message": None,
    }


def extract_output_state(state: AgentState) -> OutputState:
    """Extract public OutputState fields from an AgentState.

    Args:
        state: The final or current AgentState.

    Returns:
        An OutputState containing only the public terminal fields.
    """
    return {
        "task_id": state["task_id"],
        "run_id": state["run_id"],
        "status": state.get("status", GraphStatus.PENDING.value),
        "result": state.get("result"),
        "error_message": state.get("error_message"),
        "retry_count": state.get("retry_count", 0),
    }
