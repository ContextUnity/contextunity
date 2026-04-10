import pytest

from contextunity.workshop.compiler.parser import parse_blueprint

VALID_YAML = """
apiVersion: workshop/v1
kind: Pipeline
metadata:
  name: product-matcher
stages:
  - name: fetch_unmatched
    type: source
    provider: postgres
    config:
      query: "SELECT * FROM harvester_dealer_product WHERE status='new'"

  - name: rlm_matcher
    type: agent
    graph: matcher_graph
    config:
      brain_tenant: tenant_b

  - name: save_matches
    type: sink
    provider: postgres
    config:
      table: harvester_dealer_product
"""


def test_parse_valid_blueprint():
    pipeline = parse_blueprint(VALID_YAML)
    assert pipeline.api_version == "workshop/v1"
    assert pipeline.metadata["name"] == "product-matcher"
    assert len(pipeline.stages) == 3

    stage_1 = pipeline.stages[0]
    assert stage_1.name == "fetch_unmatched"
    assert stage_1.type == "source"
    assert stage_1.provider == "postgres"
    assert stage_1.config["query"] == "SELECT * FROM harvester_dealer_product WHERE status='new'"

    stage_2 = pipeline.stages[1]
    assert stage_2.name == "rlm_matcher"
    assert stage_2.type == "agent"
    assert stage_2.graph == "matcher_graph"


def test_parse_empty_content():
    with pytest.raises(ValueError):
        parse_blueprint("")
