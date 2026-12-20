"""Unit tests for graph state definitions, reducers, serialization,
and StateGraph integration.
"""

import json
import uuid
from typing import Any

import pytest
from langgraph.graph import END, START, StateGraph

from src.graph import (
    DEFAULT_MAX_RETRIES,
    AgentState,
    ExecutionRoute,
    GraphStatus,
    HITLContext,
    InputState,
    MessagePayload,
    OutputState,
    RetrievedDoc,
    ToolCallRecord,
    append_list,
    create_initial_state,
    extract_output_state,
    merge_dict,
)


def _assert_is_serializable_primitive(obj: Any) -> None:
    """Recursively verify that an object contains only JSON-serializable primitives."""
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return
    if isinstance(obj, list):
        for item in obj:
            _assert_is_serializable_primitive(item)
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            assert isinstance(k, str), f"Dict key must be str, got {type(k)}"
            _assert_is_serializable_primitive(v)
        return
    pytest.fail(f"Non-serializable object found: {type(obj)} (value: {obj!r})")


class TestGraphStateDefinitions:
    """Tests for enums, constants, and typed structures."""

    def test_graph_status_enum(self) -> None:
        """GraphStatus enum should define expected statuses and behave as strings."""
        assert GraphStatus.PENDING == "PENDING"
        assert GraphStatus.RUNNING == "RUNNING"
        assert GraphStatus.COMPLETED == "COMPLETED"
        assert GraphStatus.FAILED == "FAILED"
        assert GraphStatus.ESCALATED == "ESCALATED"
        assert GraphStatus.CANCELLED == "CANCELLED"
        assert isinstance(GraphStatus.RUNNING, str)

    def test_execution_route_enum(self) -> None:
        """ExecutionRoute enum should define router paths and behave as strings."""
        assert ExecutionRoute.ROUTER == "router"
        assert ExecutionRoute.RESEARCHER == "researcher"
        assert ExecutionRoute.EXECUTOR == "executor"
        assert ExecutionRoute.CRITIC == "critic"
        assert ExecutionRoute.ESCALATE == "escalate"
        assert ExecutionRoute.FINALIZE == "finalize"
        assert isinstance(ExecutionRoute.EXECUTOR, str)

    def test_default_constants(self) -> None:
        """Default constants should be configured correctly."""
        assert DEFAULT_MAX_RETRIES == 3

    def test_typed_dict_substructures(self) -> None:
        """Substructures should instantiate with valid TypedDict keys."""
        msg: MessagePayload = {
            "role": "assistant",
            "content": "Plan formulated",
            "agent_role": "router",
            "metadata": {"tokens": 42},
        }
        assert msg["role"] == "assistant"

        tool: ToolCallRecord = {
            "id": "tc-123",
            "tool_name": "kb_retrieval_tool",
            "input_arguments": {"query": "auth specs"},
            "output_result": {"documents": []},
            "status": "SUCCESS",
            "duration_ms": 12.5,
            "error_message": None,
        }
        assert tool["tool_name"] == "kb_retrieval_tool"

        doc: RetrievedDoc = {
            "doc_id": "doc-001",
            "content": "OAuth2 specifications",
            "source": "kb",
            "score": 0.95,
            "metadata": {"author": "ops"},
        }
        assert doc["doc_id"] == "doc-001"

        hitl: HITLContext = {
            "request_id": "req-999",
            "reason": "Low confidence score",
            "status": "PENDING",
            "decision": None,
            "decision_payload": None,
        }
        assert hitl["status"] == "PENDING"

    def test_input_state_fields(self) -> None:
        """InputState must declare all required invocation input fields."""
        expected_fields = {"task_id", "run_id", "input_data", "max_retries", "metadata"}
        assert set(InputState.__annotations__.keys()) == expected_fields

    def test_output_state_fields(self) -> None:
        """OutputState must declare all public output fields."""
        expected_fields = {
            "task_id",
            "run_id",
            "status",
            "result",
            "error_message",
            "retry_count",
        }
        assert set(OutputState.__annotations__.keys()) == expected_fields

    def test_agent_state_fields(self) -> None:
        """AgentState must declare all working execution context fields."""
        expected_fields = {
            "task_id",
            "run_id",
            "input_data",
            "current_node",
            "step_count",
            "route",
            "plan",
            "status",
            "messages",
            "retrieved_context",
            "tool_calls",
            "metadata",
            "confidence_score",
            "critic_feedback",
            "result",
            "hitl_context",
            "retry_count",
            "max_retries",
            "error_message",
        }
        assert set(AgentState.__annotations__.keys()) == expected_fields


class TestReducers:
    """Tests for explicit reducer functions."""

    def test_append_list_basic(self) -> None:
        """append_list should concatenate items without mutating inputs."""
        orig = ["a", "b"]
        additions = ["c", "d"]
        result = append_list(orig, additions)

        assert result == ["a", "b", "c", "d"]
        # Immutability check
        assert orig == ["a", "b"]
        assert additions == ["c", "d"]

    def test_append_list_none_handling(self) -> None:
        """append_list should safely handle None arguments."""
        assert append_list(None, None) == []
        assert append_list(None, ["x"]) == ["x"]
        assert append_list(["y"], None) == ["y"]

    def test_merge_dict_basic(self) -> None:
        """merge_dict should merge new key-value pairs without mutating inputs."""
        orig = {"a": 1, "b": 2}
        new_data = {"b": 20, "c": 30}
        result = merge_dict(orig, new_data)

        assert result == {"a": 1, "b": 20, "c": 30}
        # Immutability check
        assert orig == {"a": 1, "b": 2}
        assert new_data == {"b": 20, "c": 30}

    def test_merge_dict_none_handling(self) -> None:
        """merge_dict should safely handle None arguments."""
        assert merge_dict(None, None) == {}
        assert merge_dict(None, {"k": "v"}) == {"k": "v"}
        assert merge_dict({"k": "v"}, None) == {"k": "v"}


class TestStateCreationAndExtraction:
    """Tests for create_initial_state and extract_output_state helpers."""

    def test_create_initial_state_defaults(self) -> None:
        """create_initial_state should populate all required fields with defaults."""
        task_id = "task-101"
        run_id = "run-202"
        input_data = {"query": "Deploy service"}

        state = create_initial_state(task_id, run_id, input_data)

        assert state["task_id"] == "task-101"
        assert state["run_id"] == "run-202"
        assert state["input_data"] == {"query": "Deploy service"}
        assert state["current_node"] is None
        assert state["step_count"] == 0
        assert state["route"] is None
        assert state["plan"] == []
        assert state["status"] == GraphStatus.PENDING.value
        assert state["messages"] == []
        assert state["retrieved_context"] == []
        assert state["tool_calls"] == []
        assert state["metadata"] == {}
        assert state["confidence_score"] is None
        assert state["critic_feedback"] is None
        assert state["result"] is None
        assert state["hitl_context"] is None
        assert state["retry_count"] == 0
        assert state["max_retries"] == DEFAULT_MAX_RETRIES
        assert state["error_message"] is None

    def test_create_initial_state_uuid_handling(self) -> None:
        """create_initial_state should cleanly convert UUID objects to string."""
        task_uuid = uuid.uuid4()
        run_uuid = uuid.uuid4()

        state = create_initial_state(task_uuid, run_uuid)

        assert state["task_id"] == str(task_uuid)
        assert state["run_id"] == str(run_uuid)
        assert isinstance(state["task_id"], str)
        assert isinstance(state["run_id"], str)

    def test_create_initial_state_custom_params(self) -> None:
        """create_initial_state should accept custom max_retries and metadata."""
        state = create_initial_state(
            "t1",
            "r1",
            max_retries=5,
            metadata={"correlation_id": "corr-123"},
        )
        assert state["max_retries"] == 5
        assert state["metadata"] == {"correlation_id": "corr-123"}

    def test_extract_output_state(self) -> None:
        """extract_output_state should extract only the terminal output fields."""
        state = create_initial_state("task-abc", "run-xyz")
        state["status"] = GraphStatus.COMPLETED.value
        state["result"] = {"outcome": "success"}
        state["retry_count"] = 1

        output = extract_output_state(state)

        assert output == {
            "task_id": "task-abc",
            "run_id": "run-xyz",
            "status": "COMPLETED",
            "result": {"outcome": "success"},
            "error_message": None,
            "retry_count": 1,
        }
        # Verify internal fields are excluded
        assert "messages" not in output
        assert "tool_calls" not in output
        assert "plan" not in output


class TestStateSerialization:
    """Tests ensuring graph state is strictly JSON-serializable and checkpoint-safe."""

    def test_initial_state_json_round_trip(self) -> None:
        """Initial state should serialize and deserialize identically via JSON."""
        state = create_initial_state("task-1", "run-1", {"prompt": "test"})

        _assert_is_serializable_primitive(state)

        serialized = json.dumps(state)
        deserialized = json.loads(serialized)
        assert deserialized == state

    def test_populated_state_json_round_trip(self) -> None:
        """Fully populated working state should be 100% JSON-serializable."""
        state = create_initial_state("task-1", "run-1", {"prompt": "analyze"})
        state["current_node"] = "executor"
        state["step_count"] = 3
        state["route"] = ExecutionRoute.EXECUTOR.value
        state["plan"] = ["research", "execute", "critic"]
        state["status"] = GraphStatus.RUNNING.value
        state["messages"].append(
            {
                "role": "user",
                "content": "run task",
                "agent_role": None,
                "metadata": {"client": "web"},
            }
        )
        state["retrieved_context"].append(
            {
                "doc_id": "doc-42",
                "content": "Context snippet",
                "source": "kb",
                "score": 0.88,
                "metadata": {},
            }
        )
        state["tool_calls"].append(
            {
                "id": "tc-1",
                "tool_name": "mock_tool",
                "input_arguments": {"action": "echo"},
                "output_result": {"status": "ok"},
                "status": "SUCCESS",
                "error_message": None,
                "duration_ms": 5.2,
            }
        )
        state["metadata"]["session_id"] = "sess-001"
        state["confidence_score"] = 0.92
        state["critic_feedback"] = "Output verified"
        state["result"] = {"summary": "Completed successfully"}
        state["hitl_context"] = {
            "request_id": None,
            "reason": "",
            "status": "NONE",
            "decision": None,
            "decision_payload": None,
        }
        state["retry_count"] = 1
        state["error_message"] = None

        _assert_is_serializable_primitive(state)

        serialized = json.dumps(state)
        deserialized = json.loads(serialized)
        assert deserialized == state

    def test_no_callables_or_live_connections_in_state(self) -> None:
        """Ensure no functions, objects, or connections pass serialization checks."""
        state = create_initial_state("task-1", "run-1")

        # Inject a callable to verify our detector catches it
        bad_state = dict(state)
        bad_state["tool_callable"] = lambda x: x  # type: ignore[assignment]
        with pytest.raises(pytest.fail.Exception):
            _assert_is_serializable_primitive(bad_state)


class TestStateGraphIntegration:
    """Tests verifying AgentState, InputState, and OutputState integrate
    with LangGraph.
    """

    def test_minimal_stategraph_compilation_and_execution(self) -> None:
        """StateGraph should compile and execute with input_schema and output_schema."""
        builder = StateGraph(
            AgentState,
            input_schema=InputState,
            output_schema=OutputState,
        )

        def mock_step(state: AgentState) -> dict[str, Any]:
            return {
                "current_node": "mock_step",
                "step_count": state.get("step_count", 0) + 1,
                "status": GraphStatus.COMPLETED.value,
                "result": {"message": f"Processed task {state['task_id']}"},
                "error_message": None,
                "retry_count": 0,
            }

        builder.add_node("step", mock_step)
        builder.add_edge(START, "step")
        builder.add_edge("step", END)

        graph = builder.compile()

        input_payload: InputState = {
            "task_id": "task-test-01",
            "run_id": "run-test-01",
            "input_data": {"action": "greet"},
        }

        output = graph.invoke(input_payload)

        # OutputState fields should be present
        assert output["task_id"] == "task-test-01"
        assert output["run_id"] == "run-test-01"
        assert output["status"] == "COMPLETED"
        assert output["result"] == {"message": "Processed task task-test-01"}
        assert output["error_message"] is None
        assert output["retry_count"] == 0

        # Internal working fields should be filtered out per OutputState
        assert "messages" not in output
        assert "tool_calls" not in output
        assert "current_node" not in output

    def test_stategraph_reducer_accumulation(self) -> None:
        """StateGraph should correctly accumulate list and dict fields via reducers."""
        builder = StateGraph(AgentState)

        def node_researcher(state: AgentState) -> dict[str, Any]:
            doc: RetrievedDoc = {
                "doc_id": "doc-1",
                "content": "Found data",
                "source": "kb",
                "score": 0.9,
                "metadata": {},
            }
            return {
                "current_node": "researcher",
                "step_count": state["step_count"] + 1,
                "retrieved_context": [doc],
                "metadata": {"stage_1": "research_done"},
            }

        def node_executor(state: AgentState) -> dict[str, Any]:
            tool_rec: ToolCallRecord = {
                "id": "tc-1",
                "tool_name": "mock_tool",
                "input_arguments": {"x": 1},
                "output_result": {"y": 2},
                "status": "SUCCESS",
                "error_message": None,
                "duration_ms": 1.5,
            }
            msg: MessagePayload = {
                "role": "assistant",
                "content": "Tool called successfully",
                "agent_role": "executor",
                "metadata": {},
            }
            return {
                "current_node": "executor",
                "step_count": state["step_count"] + 1,
                "tool_calls": [tool_rec],
                "messages": [msg],
                "metadata": {"stage_2": "execution_done"},
                "status": GraphStatus.COMPLETED.value,
                "result": {"y": 2},
            }

        builder.add_node("researcher", node_researcher)
        builder.add_node("executor", node_executor)
        builder.add_edge(START, "researcher")
        builder.add_edge("researcher", "executor")
        builder.add_edge("executor", END)

        graph = builder.compile()

        initial_state = create_initial_state("task-red-1", "run-red-1")
        final_state = graph.invoke(initial_state)

        # Reducer accumulations
        assert len(final_state["retrieved_context"]) == 1
        assert final_state["retrieved_context"][0]["doc_id"] == "doc-1"

        assert len(final_state["tool_calls"]) == 1
        assert final_state["tool_calls"][0]["tool_name"] == "mock_tool"

        assert len(final_state["messages"]) == 1
        assert final_state["messages"][0]["content"] == "Tool called successfully"

        assert final_state["metadata"]["stage_1"] == "research_done"
        assert final_state["metadata"]["stage_2"] == "execution_done"

        # Overwritten scalar fields
        assert final_state["step_count"] == 2
        assert final_state["current_node"] == "executor"
        assert final_state["status"] == GraphStatus.COMPLETED.value
        assert final_state["result"] == {"y": 2}
