"""Real LTspice RAW parsing and deterministic physics lint stages."""

from __future__ import annotations

import importlib
import json
import math
import re
import tomllib
from collections.abc import Callable, Sequence
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Protocol, cast

from eelab.daemon.stages.base import atomic_write_text
from eelab.physics.lint import run_lint
from eelab.physics.patterns import recognize_topology
from eelab.shared.adapters.protocols import StageRequest, StageResult


class _RawTrace(Protocol):
    def get_wave(self, step: int = 0) -> Sequence[float | complex]: ...


class _RawReader(Protocol):
    def get_trace_names(self) -> list[str]: ...

    def get_axis(self, step: int = 0) -> Sequence[float | complex]: ...

    def get_trace(self, trace_ref: str) -> _RawTrace: ...


class _ArrayLike(Protocol):
    def tolist(self) -> object: ...


class _NpzArchive(Protocol):
    def __getitem__(self, key: str) -> _ArrayLike: ...

    def close(self) -> None: ...


def _output_path(request: StageRequest, default_name: str, suffix: str) -> Path:
    output_name = request.params.get("output", default_name)
    if (
        not isinstance(output_name, str)
        or Path(output_name).name != output_name
        or Path(output_name).suffix.lower() != suffix
    ):
        raise ValueError(f"Stage output must be a filename with the {suffix} extension")
    return request.staging_dir / output_name


class SpiceRawParseExecutor:
    """Read a real LTspice RAW file and atomically serialize its traces to NPZ."""

    def run_stage(self, request: StageRequest) -> StageResult:
        source = next((path for path in request.inputs if path.suffix.lower() == ".raw"), None)
        if source is None or not source.is_file():
            return StageResult(
                exit_code=1,
                outputs=(),
                stderr="spicelib parse stage requires an existing .raw input",
            )
        try:
            spicelib = importlib.import_module("spicelib")
            numpy = importlib.import_module("numpy")
        except ImportError as exc:
            return StageResult(
                exit_code=1,
                outputs=(),
                stderr=f"spicelib parse requires the optional EDA extra (eelab[eda]): {exc}",
            )

        # These casts define the narrow API boundary for the optional, untyped spicelib package.
        reader_factory = cast(Callable[..., _RawReader], getattr(spicelib, "RawRead"))
        reader = reader_factory(source, dialect="ltspice", verbose=False)
        trace_names = [
            name for name in reader.get_trace_names() if name.casefold() != "frequency"
        ]
        if not trace_names:
            return StageResult(
                exit_code=1,
                outputs=(),
                stderr="spicelib found no waveform traces in the RAW file",
            )
        axis = reader.get_axis(0)
        waveforms = [reader.get_trace(name).get_wave(0) for name in trace_names]
        if len(axis) == 0 or any(len(waveform) != len(axis) for waveform in waveforms):
            return StageResult(
                exit_code=1,
                outputs=(),
                stderr="spicelib returned empty or mismatched RAW waveform arrays",
            )

        output = _output_path(request, f"{source.stem}.npz", ".npz")
        request.staging_dir.mkdir(parents=True, exist_ok=True)
        temporary = output.with_suffix(output.suffix + ".tmp")
        savez_compressed = cast(Callable[..., None], getattr(numpy, "savez_compressed"))
        with temporary.open("wb") as stream:
            savez_compressed(
                stream,
                axis=axis,
                trace_names=trace_names,
                values=waveforms,
            )
        temporary.replace(output)
        return StageResult(
            exit_code=0,
            outputs=(output,),
            stdout=f"spicelib parsed {len(trace_names)} traces",
            tool_version=f"spicelib:{version('spicelib')}",
        )

    def get_dynamic_deps(self, request: StageRequest) -> Sequence[Path]:
        return ()

    def get_tool_identity(self) -> str:
        try:
            return f"spicelib:{version('spicelib')}"
        except PackageNotFoundError as exc:
            raise RuntimeError("spicelib is not installed; install the eelab[eda] extra") from exc

    def get_config_files(self) -> Sequence[Path]:
        return ()

    def get_model_lib_dirs(self) -> Sequence[Path]:
        return ()


def _number(value: object) -> float | complex:
    if isinstance(value, bool):
        raise ValueError("Boolean values are not valid waveform samples")
    if isinstance(value, (int, float, complex)):
        return value
    raise ValueError(f"Invalid waveform sample type: {type(value).__name__}")


def _real(value: float | complex) -> float:
    return float(value.real) if isinstance(value, complex) else float(value)


def _magnitude(value: float | complex) -> float:
    return abs(value)


def _ac_cutoff_hz(
    frequencies: Sequence[float],
    input_wave: Sequence[float | complex],
    output_wave: Sequence[float | complex],
) -> float:
    magnitudes: list[float] = []
    for input_value, output_value in zip(input_wave, output_wave, strict=True):
        input_magnitude = _magnitude(input_value)
        if input_magnitude <= 0.0:
            raise ValueError("AC input waveform contains a zero-magnitude sample")
        magnitudes.append(_magnitude(output_value) / input_magnitude)
    if not magnitudes:
        raise ValueError("AC output waveform is empty")
    target = max(magnitudes) / math.sqrt(2.0)
    for index, (left, right) in enumerate(zip(magnitudes, magnitudes[1:], strict=False)):
        if (left >= target >= right) or (left <= target <= right):
            if left == right:
                continue
            fraction = (target - left) / (right - left)
            return frequencies[index] + fraction * (
                frequencies[index + 1] - frequencies[index]
            )
    raise ValueError("AC sweep does not contain the -3 dB cutoff crossing")


def _read_npz(path: Path) -> tuple[list[str], list[float], list[list[float | complex]]]:
    try:
        numpy = importlib.import_module("numpy")
    except ImportError as exc:
        raise RuntimeError(f"physics lint requires NumPy from the optional EDA extra: {exc}") from exc
    load_archive = cast(Callable[..., _NpzArchive], getattr(numpy, "load"))
    archive = load_archive(path, allow_pickle=False)
    try:
        raw_names = archive["trace_names"].tolist()
        raw_axis = archive["axis"].tolist()
        raw_values = archive["values"].tolist()
    finally:
        archive.close()

    if not isinstance(raw_names, list) or not all(isinstance(name, str) for name in raw_names):
        raise ValueError("NPZ trace_names must be a string array")
    if not isinstance(raw_axis, list):
        raise ValueError("NPZ axis must be an array")
    if not isinstance(raw_values, list) or not all(isinstance(row, list) for row in raw_values):
        raise ValueError("NPZ values must be a two-dimensional array")
    names = list(raw_names)
    frequencies = [_real(_number(value)) for value in raw_axis]
    values = [[_number(value) for value in row] for row in raw_values]
    if (
        len(names) != len(values)
        or not frequencies
        or any(len(row) != len(frequencies) for row in values)
    ):
        raise ValueError("NPZ trace names, axis, and waveform dimensions do not match")
    return names, frequencies, values


def _load_analysis_params(path: Path) -> tuple[dict[str, object], float]:
    with path.open("rb") as stream:
        payload = tomllib.load(stream)
    raw_analysis = payload.get("analysis", {})
    if not isinstance(raw_analysis, dict):
        raise ValueError("params.toml [analysis] section must be a table")
    raw_rel_tol = raw_analysis.get("rel_tol", 0.05)
    if (
        isinstance(raw_rel_tol, bool)
        or not isinstance(raw_rel_tol, (int, float))
        or raw_rel_tol <= 0.0
    ):
        raise ValueError("params.toml analysis.rel_tol must be positive")
    return dict(raw_analysis), float(raw_rel_tol)


def _node_metrics(
    trace_names: Sequence[str],
    values: Sequence[Sequence[float | complex]],
) -> tuple[dict[str, float], dict[str, float]]:
    node_voltages: dict[str, float] = {}
    branch_currents: dict[str, float] = {}
    for name, waveform in zip(trace_names, values, strict=True):
        voltage = re.fullmatch(r"V\(([^)]+)\)", name, re.IGNORECASE)
        current = re.fullmatch(r"I\(([^)]+)\)", name, re.IGNORECASE)
        if waveform and voltage is not None:
            node_voltages[voltage.group(1).casefold()] = _magnitude(waveform[0])
        elif waveform and current is not None:
            branch_currents[current.group(1).casefold()] = _magnitude(waveform[0])
    return node_voltages, branch_currents


class PhysicsLintExecutor:
    """Compare real simulated AC response with the recognized circuit topology."""

    def run_stage(self, request: StageRequest) -> StageResult:
        raw_path = next((path for path in request.inputs if path.suffix.lower() == ".raw"), None)
        netlist_path = next((path for path in request.inputs if path.suffix.lower() == ".net"), None)
        npz_path = next((path for path in request.inputs if path.suffix.lower() == ".npz"), None)
        params_path = next((path for path in request.inputs if path.suffix.lower() == ".toml"), None)
        required = (raw_path, netlist_path, npz_path, params_path)
        if any(path is None or not path.is_file() for path in required):
            return StageResult(
                exit_code=1,
                outputs=(),
                stderr="Physics lint requires RAW, SPICE netlist, NPZ, and params.toml inputs",
            )
        if raw_path is None or netlist_path is None or npz_path is None or params_path is None:
            raise RuntimeError("Required physics lint inputs were lost after validation")

        pattern = recognize_topology(netlist_path.read_text(encoding="utf-8", errors="replace"))
        if pattern is None:
            return StageResult(
                exit_code=1,
                outputs=(),
                stderr="Physics lint could not recognize the actual SPICE netlist topology",
            )
        trace_names, frequencies, values = _read_npz(npz_path)
        trace_indexes = {name.casefold(): index for index, name in enumerate(trace_names)}
        input_node = pattern.nodes.get("in", "").casefold()
        output_node = pattern.nodes.get("out", "").casefold()
        input_index = trace_indexes.get(f"v({input_node})")
        output_index = trace_indexes.get(f"v({output_node})")
        if input_index is None or output_index is None:
            return StageResult(
                exit_code=1,
                outputs=(),
                stderr="Physics lint could not find the topology input/output traces in the NPZ",
            )
        input_wave = values[input_index]
        output_wave = values[output_index]
        simulated_fc = _ac_cutoff_hz(frequencies, input_wave, output_wave)
        node_voltages, branch_currents = _node_metrics(trace_names, values)
        sim_values: dict[str, object] = {
            "fc_hz": simulated_fc,
            "node_voltages": node_voltages,
            "branch_currents": branch_currents,
        }
        analysis_params, rel_tol = _load_analysis_params(params_path)
        lint_report = run_lint(sim_values, pattern, analysis_params, {})
        analytic_fc = pattern.analytic.get("fc_hz")
        if analytic_fc is None or analytic_fc <= 0.0:
            return StageResult(
                exit_code=1,
                outputs=(),
                stderr="Physics lint topology has no valid analytic cutoff frequency",
            )
        relative_error = abs(simulated_fc - analytic_fc) / abs(analytic_fc)
        discrepancies: list[dict[str, object]] = []
        if relative_error > rel_tol:
            discrepancies.append(
                {
                    "metric": "fc_hz",
                    "analytic": analytic_fc,
                    "simulated": simulated_fc,
                    "relative_error": relative_error,
                    "tolerance": rel_tol,
                }
            )
        verdict = (
            "unverifiable_nonlinear"
            if pattern.nonlinear
            else "inconsistent"
            if discrepancies or lint_report.fail_count
            else "consistent"
        )
        payload: dict[str, object] = {
            "verdict": verdict,
            "pattern_name": pattern.name,
            "analytic": pattern.analytic,
            "simulated": sim_values,
            "discrepancies": discrepancies,
            "assumptions": pattern.assumptions,
            "validity_range": pattern.validity_range,
            "lint": lint_report.to_dict(),
        }
        output = _output_path(request, "lint.json", ".json")
        atomic_write_text(output, json.dumps(payload, sort_keys=True, indent=2) + "\n")
        return StageResult(
            exit_code=0,
            outputs=(output,),
            stdout=f"physics lint verdict={verdict}",
            tool_version=self.get_tool_identity(),
        )

    def get_dynamic_deps(self, request: StageRequest) -> Sequence[Path]:
        return ()

    def get_tool_identity(self) -> str:
        return "physics:lint-0.1.0"

    def get_config_files(self) -> Sequence[Path]:
        return ()

    def get_model_lib_dirs(self) -> Sequence[Path]:
        return ()
