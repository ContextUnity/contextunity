from contextunity.workshop.compiler.codegen import generate_code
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


def test_generate_code_valid_blueprint():
    pipeline = parse_blueprint(VALID_YAML)
    files = generate_code(pipeline)

    assert "workflow.py" in files
    assert "activities.py" in files

    workflow_code = files["workflow.py"]
    assert "class ProductmatcherWorkflow:" in workflow_code
    assert "fetch_unmatched_result = await workflow.execute_activity(" in workflow_code

    activities_code = files["activities.py"]
    assert "async def fetch_unmatched_activity" in activities_code
    assert "async def rlm_matcher_activity" in activities_code
    assert "async def save_matches_activity" in activities_code

    # Check that query generation works
    assert "SELECT * FROM harvester_dealer_product WHERE status='new'" in activities_code
    # Check that graph name works
    assert "matcher_graph" in activities_code
    # Check config table works
    assert "harvester_dealer_product" in activities_code
