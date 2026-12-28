"""Fixes from the Dec 25 end-to-end run (e2e-test-20261225-1).

1. Verify, evaluate and notify logged revision_feedback_load_failed (AccessDenied) on
   every first draft: the sidecar does not exist yet, and without list access S3 reports
   a missing key as AccessDenied. intent.py now lists the exact key before reading it,
   and the four roles that read it may list runs/*.
2. Research extracted a data point with a repeated label ("retry from scratch" twice).
   A chart of it would show two bars no reader can tell apart, so the chart Lambda drops it.
"""

import importlib.util
import json
import logging
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import yaml

sys.modules.setdefault("boto3", MagicMock())
sys.modules.setdefault("botocore", MagicMock())
sys.modules.setdefault("botocore.config", MagicMock())
sys.modules.setdefault("botocore.exceptions", MagicMock())

AGENT_DIR = Path(__file__).parent.parent
for path in (AGENT_DIR, AGENT_DIR / "common"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import intent  # noqa: E402

RUN_ID = "e2e-test-20261225-1"
KEY = f"runs/{RUN_ID}/revision-feedback.json"


class _FakeS3:
    def __init__(self, contents=None, list_error=None, body=None):
        self.contents = contents or []
        self.list_error = list_error
        self.body = body
        self.get_calls = []

    def list_objects_v2(self, **kwargs):
        if self.list_error:
            raise self.list_error
        assert kwargs["Prefix"] == KEY and kwargs["Bucket"] == "drafts"
        return {"Contents": [{"Key": k} for k in self.contents]} if self.contents else {"KeyCount": 0}

    def get_object(self, **kwargs):
        self.get_calls.append(kwargs["Key"])
        body = MagicMock()
        body.read.return_value = json.dumps(self.body).encode("utf-8")
        return {"Body": body}


@pytest.fixture
def fake_s3(monkeypatch):
    def install(s3):
        boto3 = MagicMock()
        boto3.client.return_value = s3
        monkeypatch.setitem(sys.modules, "boto3", boto3)
        monkeypatch.setenv("DRAFTS_BUCKET", "drafts")
        return s3
    return install


class TestFeedbackSidecarRead:
    def test_missing_sidecar_is_empty_and_silent(self, fake_s3, caplog):
        s3 = fake_s3(_FakeS3())
        with caplog.at_level(logging.WARNING):
            assert intent.load_revision_feedback({"run_id": RUN_ID}) == ""
        assert s3.get_calls == []
        assert "revision_feedback_load_failed" not in caplog.text

    def test_prefix_neighbour_is_not_mistaken_for_the_sidecar(self, fake_s3):
        s3 = fake_s3(_FakeS3(contents=[KEY + ".bak"]))
        assert intent.load_revision_feedback({"run_id": RUN_ID}) == ""
        assert s3.get_calls == []

    def test_existing_sidecar_is_read(self, fake_s3):
        s3 = fake_s3(_FakeS3(contents=[KEY], body={"feedback": ["keep the AWS link", "shorter TL;DR"]}))
        assert intent.load_revision_feedback({"run_id": RUN_ID}) == "keep the AWS link\n\nshorter TL;DR"
        assert s3.get_calls == [KEY]

    def test_a_real_denial_still_warns(self, fake_s3, caplog):
        fake_s3(_FakeS3(list_error=Exception("An error occurred (AccessDenied) when calling the ListObjectsV2 operation")))
        with caplog.at_level(logging.WARNING):
            assert intent.load_revision_feedback({"run_id": RUN_ID}) == ""
        assert "revision_feedback_load_failed" in caplog.text

    def test_record_appends_to_an_absent_history(self, fake_s3):
        s3 = fake_s3(_FakeS3())
        s3.put_object = MagicMock()
        assert intent.record_revision_feedback({"run_id": RUN_ID}, "cut the second chart") == "cut the second chart"
        body = json.loads(s3.put_object.call_args.kwargs["Body"].decode("utf-8"))
        assert body == {"feedback": ["cut the second chart"]}


def _template():
    class _Loader(yaml.SafeLoader):
        pass

    def _tag(loader, suffix, node):
        if isinstance(node, yaml.ScalarNode):
            return {suffix: loader.construct_scalar(node)}
        if isinstance(node, yaml.SequenceNode):
            return {suffix: loader.construct_sequence(node)}
        return {suffix: loader.construct_mapping(node)}

    _Loader.add_multi_constructor("!", _tag)
    return yaml.load((AGENT_DIR / "template.yaml").read_text(), Loader=_Loader)


@pytest.mark.parametrize("role", ["DraftLambdaRole", "NotifyLambdaRole", "VerifyLambdaRole", "EvaluateLambdaRole"])
def test_roles_that_read_the_sidecar_may_list_runs(role):
    """Every Lambda whose package calls intent.load_revision_feedback can list runs/*."""
    policies = _template()["Resources"][role]["Properties"]["Policies"]
    statements = [s for p in policies for s in p["PolicyDocument"]["Statement"]]
    grants = [s for s in statements if s.get("Action") == "s3:ListBucket"
              and s.get("Condition", {}).get("StringLike", {}).get("s3:prefix") == "runs/*"]
    assert grants, f"{role} cannot list runs/*"
    assert grants[0]["Resource"] == {"GetAtt": "DraftsBucket.Arn"}


def _chart():
    sys.path.insert(0, str(AGENT_DIR / "chart"))
    spec = importlib.util.spec_from_file_location("lambda_chart_e2e_fixes", str(AGENT_DIR / "chart" / "index.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestRepeatedChartLabels:
    def setup_method(self):
        self.mod = _chart()

    def _research(self, values):
        return ("### Quantitative Data Points (for chart generation)\n\n"
                "- Data point: LLM calls needed after one failure\n"
                f"- Values: {values}\n- Source: docs.aws.amazon.com\n- Chart type: bar\n\n"
                "- Data point: Standard versus Express cost\n"
                "- Values: Standard: 250, Express: 1\n- Source: aws.amazon.com\n- Chart type: comparison\n")

    def test_the_dec_25_data_point_is_dropped_and_the_rest_kept(self, caplog):
        with caplog.at_level(logging.WARNING):
            dps = self.mod._extract_data_points(
                self._research("retry from scratch: 6, checkpointed: 4, retry from scratch: 18"))
        assert [d["description"] for d in dps] == ["Standard versus Express cost"]
        assert "chart_data_point_dropped" in caplog.text

    @pytest.mark.parametrize("values", ["Retry: 6, retry: 18", "Retry  from scratch: 6, retry from scratch : 18"])
    def test_labels_differing_only_in_case_or_spacing_count_as_repeated(self, values):
        assert len(self.mod._extract_data_points(self._research(values))) == 1

    def test_distinct_labels_are_kept(self):
        dps = self.mod._extract_data_points(
            self._research("Retry from scratch (1 failure): 6, Checkpointed: 4, Retry from scratch (3 failures): 18"))
        assert [len(d["values"]) for d in dps] == [3, 2]
