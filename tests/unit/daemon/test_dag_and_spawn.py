import sys

import pytest

from eelab.daemon.scheduler.dag import CycleError, downstream_stages, topological_order
from eelab.daemon.scheduler.spawn import SpawnSpec, run_process


def test_dag_topological_order_and_downstream() -> None:
    graph = {
        "erc": [],
        "netlist": ["erc"],
        "sim": ["netlist"],
        "parse": ["sim"],
        "lint": ["parse"],
    }
    order = topological_order(graph)
    assert order == ["erc", "netlist", "sim", "parse", "lint"]
    assert downstream_stages(graph, "netlist") == {"sim", "parse", "lint"}


def test_dag_detects_cycles() -> None:
    with pytest.raises(CycleError):
        topological_order({"a": ["b"], "b": ["a"]})


def test_spawn_runs_argv_without_shell() -> None:
    spec = SpawnSpec(argv=(sys.executable, "-c", "print('spawn-ok')"))
    res = run_process(spec)
    assert res.exit_code == 0
    assert "spawn-ok" in res.stdout
