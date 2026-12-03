from types import SimpleNamespace
from model_policy import choose_model
from config import MODEL, AGENT_MODEL


def test_general_simple_turn_uses_small_model():
    m, reason = choose_model(mode="general", routing={"mode":"chat","groups":set(),"tools":[]}, decision=SimpleNamespace(decision="chat"))
    assert m == MODEL
    assert reason == "simple-response"


def test_general_tool_turn_escalates_to_agent():
    m, reason = choose_model(mode="general", routing={"mode":"agent","groups":{"web"},"tools":["web_search"]}, decision=SimpleNamespace(decision="tool"))
    assert m == AGENT_MODEL
    assert reason == "agent-orchestration"


def test_general_plan_escalates():
    m, _ = choose_model(mode="general", routing={"mode":"agent","groups":{"files"},"tools":["fs_read"]}, decision=SimpleNamespace(decision="plan"))
    assert m == AGENT_MODEL


def test_specialist_conversation_stays_small():
    m, _ = choose_model(mode="conversation", routing={"mode":"agent","groups":{"web"},"tools":["web_search"]}, decision=SimpleNamespace(decision="tool"))
    assert m == MODEL
