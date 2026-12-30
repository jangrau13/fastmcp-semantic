"""Calls to the garage tools as a client makes them: results in structuredContent, refusals naming the tool and the field."""

from starlette.testclient import TestClient

from tests.wire import call, error_text

BATTERY = "https://fleet.example/data#battery1"


def test_a_tool_with_a_target_gives_its_output_as_structured_content(garage_client: TestClient) -> None:
    result = call(garage_client, "inspect", {"target": {"id": BATTERY}, "depth": 2}, "trace-calls")
    report = result["structuredContent"]
    assert result.get("isError") is not True
    assert report["grade"] in {"A", "B", "C"}
    assert set(report) >= {"summary", "grade", "cycles", "mass", "ok", "checkedOn"}


def test_a_field_whose_name_differs_from_its_python_name_goes_by_its_alias(garage_client: TestClient) -> None:
    report = call(garage_client, "inspect", {"target": {"id": BATTERY}}, None)["structuredContent"]
    assert "checkedOn" in report and "checked_on" not in report


def test_objects_and_kinds_are_written_by_their_ids(garage_client: TestClient) -> None:
    found = call(garage_client, "lookup", {"code": "V0301030103_2025"}, None)["structuredContent"]
    assert found["product"]["id"].startswith("https://")
    assert found["model"]["id"] == "https://www.purl.org/futuram#V0301030103"


def test_an_input_that_breaks_a_pattern_is_refused_naming_the_tool_and_the_field(garage_client: TestClient) -> None:
    text = error_text(call(garage_client, "lookup", {"code": "C-2025"}, None))
    assert "lookup" in text and "code" in text


def test_an_input_without_a_required_field_is_refused_naming_the_field(garage_client: TestClient) -> None:
    text = error_text(call(garage_client, "weigh", {"target": {"id": BATTERY}}, None))
    assert "weigh" in text and "grams" in text


def test_a_call_without_its_target_is_refused_naming_the_target(garage_client: TestClient) -> None:
    text = error_text(call(garage_client, "weigh", {"grams": 1200.0}, None))
    assert "weigh" in text and "target" in text


def test_a_field_the_input_does_not_have_is_refused_naming_it(garage_client: TestClient) -> None:
    text = error_text(call(garage_client, "tally", {"colour": "red"}, None))
    assert "tally" in text and "colour" in text


def test_a_tool_under_an_environment_precondition_runs_with_its_witness(garage_client: TestClient) -> None:
    result = call(garage_client, "weigh", {"target": {"id": BATTERY}, "grams": 1500.0}, None)
    assert result["structuredContent"] == {"kg": 1.5}
