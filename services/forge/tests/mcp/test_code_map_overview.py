from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Literal, TypedDict

import pytest
from contextunity.core.types import is_json_dict
from support.code_map_logical_relations import write_test_file

from contextunity.forge.workspace.code_map import index_builder
from contextunity.forge.workspace.exceptions import LocalEvidenceInvalidArgumentError


class _OverviewComponent(TypedDict):
    component: str


class _OverviewTopology(TypedDict):
    component_count: int
    components: list[_OverviewComponent]


class _OverviewBoundary(TypedDict):
    source: str
    target: str


class _OverviewHotspot(TypedDict):
    name: str
    path: str
    direct_test_count: int
    directly_untested: bool


class _OverviewCycle(TypedDict):
    module_count: int
    modules: list[str]
    modules_truncated: bool


class _OverviewResult(TypedDict):
    topology: _OverviewTopology
    boundary_counts: list[_OverviewBoundary]
    hotspots: list[_OverviewHotspot]
    dependency_cycles: list[_OverviewCycle]
    boundaries_truncated: bool
    dependency_cycles_truncated: bool


def _overview_result(value: object) -> _OverviewResult:
    """Narrow the overview fields asserted by this owner suite."""
    assert is_json_dict(value)
    topology_value = value["topology"]
    assert is_json_dict(topology_value)
    component_count = topology_value["component_count"]
    components_value = topology_value["components"]
    assert isinstance(component_count, int)
    assert isinstance(components_value, list)
    components: list[_OverviewComponent] = []
    for component_value in components_value:
        assert is_json_dict(component_value)
        component = component_value["component"]
        assert isinstance(component, str)
        components.append({"component": component})

    boundary_counts_value = value["boundary_counts"]
    assert isinstance(boundary_counts_value, list)
    boundary_counts: list[_OverviewBoundary] = []
    for boundary_value in boundary_counts_value:
        assert is_json_dict(boundary_value)
        source = boundary_value["source"]
        target = boundary_value["target"]
        assert isinstance(source, str)
        assert isinstance(target, str)
        boundary_counts.append({"source": source, "target": target})

    hotspots_value = value["hotspots"]
    assert isinstance(hotspots_value, list)
    hotspots: list[_OverviewHotspot] = []
    for hotspot_value in hotspots_value:
        assert is_json_dict(hotspot_value)
        name = hotspot_value["name"]
        path = hotspot_value["path"]
        direct_test_count = hotspot_value["direct_test_count"]
        directly_untested = hotspot_value["directly_untested"]
        assert isinstance(name, str)
        assert isinstance(path, str)
        assert isinstance(direct_test_count, int)
        assert isinstance(directly_untested, bool)
        hotspots.append(
            {
                "name": name,
                "path": path,
                "direct_test_count": direct_test_count,
                "directly_untested": directly_untested,
            }
        )

    cycles_value = value["dependency_cycles"]
    assert isinstance(cycles_value, list)
    dependency_cycles: list[_OverviewCycle] = []
    for cycle_value in cycles_value:
        assert is_json_dict(cycle_value)
        module_count = cycle_value["module_count"]
        modules_value = cycle_value["modules"]
        modules_truncated = cycle_value["modules_truncated"]
        assert isinstance(module_count, int)
        assert isinstance(modules_value, list)
        assert isinstance(modules_truncated, bool)
        modules: list[str] = []
        for module in modules_value:
            assert isinstance(module, str)
            modules.append(module)
        dependency_cycles.append(
            {
                "module_count": module_count,
                "modules": modules,
                "modules_truncated": modules_truncated,
            }
        )

    boundaries_truncated = value["boundaries_truncated"]
    dependency_cycles_truncated = value["dependency_cycles_truncated"]
    assert isinstance(boundaries_truncated, bool)
    assert isinstance(dependency_cycles_truncated, bool)
    return {
        "topology": {"component_count": component_count, "components": components},
        "boundary_counts": boundary_counts,
        "hotspots": hotspots,
        "dependency_cycles": dependency_cycles,
        "boundaries_truncated": boundaries_truncated,
        "dependency_cycles_truncated": dependency_cycles_truncated,
    }


def test_architecture_overview_reports_boundaries_hotspots_tests_and_cycles(
    tmp_path: Path,
) -> None:
    import sqlite3

    from contextunity.forge.workspace.code_map_overview import architecture_overview

    write_test_file(
        tmp_path,
        "services/alpha/api.py",
        """
        from services.beta.runtime import target

        def caller() -> int:
            return target()
        """,
    )
    write_test_file(
        tmp_path,
        "services/beta/runtime.py",
        """
        from services.alpha.api import caller

        def target() -> int:
            return 1
        """,
    )
    write_test_file(
        tmp_path,
        "services/alpha/tests/test_api.py",
        """
        from services.alpha.api import caller

        def test_caller() -> None:
            assert caller() == 1
        """,
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        statements: list[str] = []
        connection.set_trace_callback(statements.append)
        result = _overview_result(
            architecture_overview(
                connection,
                component="services/alpha",
                path_prefix=None,
                source_class="production",
                profile="release",
                limit=20,
            )
        )

    assert result["topology"]["component_count"] == 1
    assert result["topology"]["components"][0]["component"] == "services/alpha"
    assert any(item["target"] == "services/beta" for item in result["boundary_counts"])
    caller = next(item for item in result["hotspots"] if item["name"] == "caller")
    assert caller["direct_test_count"] == 1
    assert caller["directly_untested"] is False
    assert any(cycle["module_count"] == 2 for cycle in result["dependency_cycles"])
    hotspot_queries = [statement for statement in statements if "WITH scoped_nodes AS" in statement]
    assert len(hotspot_queries) == 1
    assert "profile_edges" in hotspot_queries[0]
    assert "SELECT count(*) FROM edge_relations e WHERE e.dst = n.id" not in hotspot_queries[0]


def test_architecture_overview_boundary_evidence_truncation_requires_omission() -> None:
    from contextunity.forge.workspace.code_map_overview import architecture_overview

    with sqlite3.connect(":memory:") as connection:
        connection.executescript(
            """
            CREATE TABLE nodes (
                id INTEGER PRIMARY KEY,
                kind TEXT,
                name TEXT,
                qualname TEXT,
                path TEXT,
                line INTEGER,
                end_line INTEGER,
                is_test INTEGER
            );
            CREATE TABLE edge_relations (
                id INTEGER PRIMARY KEY,
                src INTEGER,
                dst INTEGER,
                kind TEXT,
                path TEXT,
                line INTEGER,
                evidence TEXT,
                confidence TEXT
            );
            """
        )
        connection.executemany(
            "INSERT INTO nodes VALUES (?, 'function', ?, ?, ?, 1, 1, 0)",
            [
                (1, "alpha", "services.alpha.api.alpha", "services/alpha/api.py"),
                (2, "beta", "services.beta.api.beta", "services/beta/api.py"),
                (3, "gamma", "services.gamma.api.gamma", "services/gamma/api.py"),
                (4, "delta", "services.delta.api.delta", "services/delta/api.py"),
            ],
        )
        connection.execute(
            "INSERT INTO edge_relations "
            "VALUES (1, 1, 2, 'calls', 'services/alpha/api.py', 1, '', 'exact')"
        )

        exact_limit = _overview_result(
            architecture_overview(
                connection,
                component=None,
                path_prefix=None,
                source_class="production",
                profile="runtime",
                limit=1,
            )
        )

        connection.execute(
            "INSERT INTO edge_relations "
            "VALUES (2, 3, 4, 'calls', 'services/gamma/api.py', 1, '', 'exact')"
        )
        omitted_evidence = _overview_result(
            architecture_overview(
                connection,
                component=None,
                path_prefix=None,
                source_class="production",
                profile="runtime",
                limit=1,
            )
        )

    assert exact_limit["boundaries_truncated"] is False
    assert omitted_evidence["boundaries_truncated"] is True


@pytest.mark.parametrize(
    ("component", "path_prefix"),
    [("services/demo", None), (None, "services/demo")],
)
def test_architecture_overview_scope_is_directory_bound(
    tmp_path: Path,
    component: str | None,
    path_prefix: str | None,
) -> None:
    import sqlite3

    from contextunity.forge.workspace.code_map_overview import architecture_overview

    write_test_file(
        tmp_path,
        "services/demo/runtime.py",
        """
        from services.external.target import target

        def demo_entry() -> int:
            return target()
        """,
    )
    write_test_file(
        tmp_path,
        "services/demo/cycle_left.py",
        "from services.demo.cycle_right import right\n",
    )
    write_test_file(
        tmp_path,
        "services/demo/cycle_right.py",
        "from services.demo.cycle_left import cycle_left\n",
    )
    write_test_file(tmp_path, "services/external/target.py", "def target() -> int:\n    return 1\n")
    write_test_file(
        tmp_path,
        "services/demo2/runtime.py",
        """
        from services.external.target import target

        def demo2_entry() -> int:
            return target()
        """,
    )
    write_test_file(
        tmp_path, "services/demo2/cycle_left.py", "from services.demo2.cycle_right import right\n"
    )
    write_test_file(
        tmp_path,
        "services/demo2/cycle_right.py",
        "from services.demo2.cycle_left import cycle_left\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        result = _overview_result(
            architecture_overview(
                connection,
                component=component,
                path_prefix=path_prefix,
                source_class="production",
                profile="release",
                limit=20,
            )
        )

    assert result["topology"]["component_count"] == 1
    assert result["topology"]["components"][0]["component"] == "services/demo"
    assert all(item["path"].startswith("services/demo/") for item in result["hotspots"])
    assert {(item["source"], item["target"]) for item in result["boundary_counts"]} == {
        ("services/demo", "services/external")
    }
    assert all(
        "services/demo2" not in {item["source"], item["target"]}
        for item in result["boundary_counts"]
    )
    assert result["dependency_cycles"] == [
        {
            "module_count": 2,
            "modules": ["services.demo.cycle_left", "services.demo.cycle_right"],
            "modules_truncated": False,
        }
    ]


def test_architecture_overview_test_scope_includes_test_hotspots(tmp_path: Path) -> None:
    import sqlite3

    from contextunity.forge.workspace.code_map_overview import architecture_overview

    write_test_file(
        tmp_path,
        "services/demo/tests/test_runtime.py",
        """
        def helper() -> int:
            return 1

        def test_runtime() -> None:
            assert helper() == 1
        """,
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        result = _overview_result(
            architecture_overview(
                connection,
                component="services/demo",
                path_prefix=None,
                source_class="test",
                profile="runtime",
                limit=20,
            )
        )

    assert {item["name"] for item in result["hotspots"]} == {"helper", "test_runtime"}
    assert all(item["path"].startswith("services/demo/tests/") for item in result["hotspots"])


@pytest.mark.parametrize(
    ("field", "component", "path_prefix"),
    [
        ("component", "services/../forge", None),
        ("path_prefix", "services/forge", "services//forge"),
        ("path_prefix", "services/forge", "services\\forge"),
        ("path_prefix", "services/forge", "/services/forge"),
    ],
    ids=[
        "component-services/../forge",
        "path_prefix-services//forge",
        "path_prefix-services\\forge",
        "path_prefix-/services/forge",
    ],
)
def test_architecture_overview_rejects_noncanonical_scope_paths(
    field: Literal["component", "path_prefix"],
    component: str,
    path_prefix: str | None,
) -> None:
    from contextunity.forge.workspace.code_map_overview import architecture_overview

    with pytest.raises(LocalEvidenceInvalidArgumentError, match=rf"overview {field} is invalid"):
        architecture_overview(
            sqlite3.connect(":memory:"),
            component=component,
            path_prefix=path_prefix,
            source_class="production",
            profile="release",
            limit=20,
        )

    from contextunity.forge.workspace.code_map_operations import validate_query_parameters

    with pytest.raises(LocalEvidenceInvalidArgumentError, match=rf"overview {field} is invalid"):
        validate_query_parameters(
            operation="overview",
            selector=None,
            selector_to=None,
            depth=None,
            direction=None,
            view=None,
            profile="release",
            with_rationale=None,
            component=component,
            path_prefix=path_prefix,
            source_class="production",
        )


def test_architecture_overview_source_class_filters_hotspots_and_cycles(tmp_path: Path) -> None:
    from contextunity.forge.workspace.code_map_overview import architecture_overview

    write_test_file(
        tmp_path,
        "services/demo/runtime_left.py",
        """
        from services.demo.runtime_right import runtime_right

        def runtime_left() -> None:
            runtime_right()
        """,
    )
    write_test_file(
        tmp_path,
        "services/demo/runtime_right.py",
        """
        from services.demo.runtime_left import runtime_left

        def runtime_right() -> None:
            runtime_left()
        """,
    )
    write_test_file(
        tmp_path,
        "services/demo/tests/test_cycle_left.py",
        """
        from services.demo.tests.test_cycle_right import test_cycle_right

        def test_cycle_left() -> None:
            test_cycle_right()
        """,
    )
    write_test_file(
        tmp_path,
        "services/demo/tests/test_cycle_right.py",
        """
        from services.demo.tests.test_cycle_left import test_cycle_left

        def test_cycle_right() -> None:
            test_cycle_left()
        """,
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        production = _overview_result(
            architecture_overview(
                connection,
                component="services/demo",
                path_prefix=None,
                source_class="production",
                profile="release",
                limit=20,
            )
        )
        test = _overview_result(
            architecture_overview(
                connection,
                component="services/demo",
                path_prefix=None,
                source_class="test",
                profile="release",
                limit=20,
            )
        )

    assert all("/tests/" not in item["path"] for item in production["hotspots"])
    assert all("/tests/" in item["path"] for item in test["hotspots"])
    assert production["dependency_cycles"] == [
        {
            "module_count": 2,
            "modules": ["services.demo.runtime_left", "services.demo.runtime_right"],
            "modules_truncated": False,
        }
    ]
    assert test["dependency_cycles"] == [
        {
            "module_count": 2,
            "modules": [
                "services.demo.tests.test_cycle_left",
                "services.demo.tests.test_cycle_right",
            ],
            "modules_truncated": False,
        }
    ]


def test_architecture_overview_handles_deep_cycle_with_deterministic_truncation() -> None:
    from contextunity.forge.workspace.code_map_overview import architecture_overview

    modules = [f"services.deep.module_{index:04d}" for index in range(1_201)]
    with sqlite3.connect(":memory:") as connection:
        connection.executescript(
            """
            CREATE TABLE nodes (
                id INTEGER PRIMARY KEY,
                kind TEXT,
                name TEXT,
                qualname TEXT,
                path TEXT,
                line INTEGER,
                end_line INTEGER,
                is_test INTEGER
            );
            CREATE TABLE edge_relations (
                id INTEGER PRIMARY KEY,
                src INTEGER,
                dst INTEGER,
                kind TEXT,
                path TEXT,
                line INTEGER,
                evidence TEXT,
                confidence TEXT
            );
            """
        )
        connection.executemany(
            "INSERT INTO nodes VALUES (?, 'module', ?, ?, ?, 1, 1, 0)",
            [
                (index + 1, module.rsplit(".", 1)[-1], module, f"services/deep/{index:04d}.py")
                for index, module in enumerate(modules)
            ],
        )
        connection.executemany(
            "INSERT INTO edge_relations VALUES (?, ?, ?, 'imports', ?, 1, '', 'exact')",
            [
                (
                    index + 1,
                    index + 1,
                    (index + 1) % len(modules) + 1,
                    f"services/deep/{index:04d}.py",
                )
                for index in range(len(modules))
            ],
        )
        result = _overview_result(
            architecture_overview(
                connection,
                component="services/deep",
                path_prefix=None,
                source_class="production",
                profile="release",
                limit=3,
            )
        )

    assert result["dependency_cycles"] == [
        {
            "module_count": len(modules),
            "modules": modules[:3],
            "modules_truncated": True,
        }
    ]
    assert result["dependency_cycles_truncated"] is False


def test_architecture_overview_scoped_cycle_crosses_multiple_external_modules(
    tmp_path: Path,
) -> None:
    from contextunity.forge.workspace.code_map_overview import architecture_overview

    sources = {
        "services/inside/a.py": "from services.external.x import external\n",
        "services/external/x.py": "from services.bridge.y import bridge\n",
        "services/bridge/y.py": "from services.inside.b import inside_b\n",
        "services/inside/b.py": "from services.inside.a import inside_a\n",
        "services/unrelated/left.py": "from services.unrelated.right import right\n",
        "services/unrelated/right.py": "from services.unrelated.left import left\n",
    }
    for path, source in sources.items():
        write_test_file(tmp_path, path, source)
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        result = _overview_result(
            architecture_overview(
                connection,
                component="services/inside",
                path_prefix=None,
                source_class="production",
                profile="release",
                limit=20,
            )
        )

    assert result["dependency_cycles"] == [
        {
            "module_count": 4,
            "modules": [
                "services.bridge.y",
                "services.external.x",
                "services.inside.a",
                "services.inside.b",
            ],
            "modules_truncated": False,
        }
    ]
