from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from chatbi.agent.factory import _current_turn_has_tool_messages


def test_new_user_turn_can_receive_few_shot_again():
    messages = [
        HumanMessage(content="第一个问题"),
        ToolMessage(content="工具结果", tool_call_id="call-1"),
        AIMessage(content="第一个回答"),
        HumanMessage(content="第二个问题"),
    ]
    assert not _current_turn_has_tool_messages(messages)


def test_tool_loop_in_same_turn_skips_repeated_few_shot():
    messages = [
        HumanMessage(content="当前问题"),
        AIMessage(content="调用工具"),
        ToolMessage(content="工具结果", tool_call_id="call-1"),
    ]
    assert _current_turn_has_tool_messages(messages)
