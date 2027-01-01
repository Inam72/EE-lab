"""Deterministic SPICE netlist parser and graph-based circuit topology recognizer."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Final

from ..units import parse_quantity

_GROUND_NAMES: Final[frozenset[str]] = frozenset({"0", "gnd", "ground"})
_SPICE_VALUE_RE: Final[re.Pattern[str]] = re.compile(
    r"^([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*(meg|Meg|[fpnumkKMGTPµμ])?"
)
_SPICE_SCALES: Final[dict[str, float]] = {
    "f": 1e-15,
    "p": 1e-12,
    "n": 1e-9,
    "u": 1e-6,
    "µ": 1e-6,
    "μ": 1e-6,
    "m": 1e-3,
    "k": 1e3,
    "K": 1e3,
    "meg": 1e6,
    "Meg": 1e6,
    "M": 1e6,
    "G": 1e9,
    "T": 1e12,
}


@dataclass(frozen=True)
class Component:
    """One parsed SPICE component element."""

    ref: str
    kind: str  # R, C, L, D, Q, M, V, I, X
    nodes: tuple[str, ...]
    value_raw: str
    value: float | None = None
    model: str = ""


@dataclass(frozen=True)
class Pattern:
    """Recognized circuit topology with extracted analytic expectations."""

    name: str
    category: str
    components: dict[str, str]
    nodes: dict[str, str]
    analytic: dict[str, float]
    assumptions: list[str] = field(default_factory=list)
    validity_range: str = ""
    nonlinear: bool = False
    equations: list[str] = field(default_factory=list)


def _norm_node(node: str) -> str:
    low = node.strip().lower()
    return "0" if low in _GROUND_NAMES else low


def _parse_spice_num(token: str) -> float | None:
    if not token:
        return None
    cleaned = token.strip()
    match = re.fullmatch(
        r"([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*(meg|Meg|[fpnumkKMGTPµμ])?",
        cleaned,
    )
    if match is not None:
        num = float(match.group(1))
        prefix = match.group(2) or ""
        return num * _SPICE_SCALES.get(prefix, 1.0)
    try:
        return parse_quantity(cleaned).nominal
    except ValueError:
        return None


def parse_netlist(netlist: str) -> list[Component]:
    """Parse a SPICE netlist string into Component records."""
    components: list[Component] = []
    for raw_line in netlist.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("*") or line.startswith("."):
            continue
        # Strip inline comments
        line = re.split(r"[;$]", line, maxsplit=1)[0].strip()
        tokens = line.split()
        if len(tokens) < 3:
            continue
        ref = tokens[0]
        kind = ref[0].upper()
        if kind in {"R", "C", "L"} and len(tokens) >= 4:
            n1, n2 = _norm_node(tokens[1]), _norm_node(tokens[2])
            val = _parse_spice_num(tokens[3])
            components.append(Component(ref=ref, kind=kind, nodes=(n1, n2), value_raw=tokens[3], value=val))
        elif kind == "D" and len(tokens) >= 4:
            n1, n2 = _norm_node(tokens[1]), _norm_node(tokens[2])
            components.append(Component(ref=ref, kind="D", nodes=(n1, n2), value_raw=tokens[3], model=tokens[3]))
        elif kind == "Q" and len(tokens) >= 5:
            nodes = (_norm_node(tokens[1]), _norm_node(tokens[2]), _norm_node(tokens[3]))
            components.append(Component(ref=ref, kind="Q", nodes=nodes, value_raw=tokens[4], model=tokens[4]))
        elif kind == "M" and len(tokens) >= 6:
            nodes = (_norm_node(tokens[1]), _norm_node(tokens[2]), _norm_node(tokens[3]), _norm_node(tokens[4]))
            components.append(Component(ref=ref, kind="M", nodes=nodes, value_raw=tokens[5], model=tokens[5]))
        elif kind in {"V", "I"} and len(tokens) >= 4:
            n1, n2 = _norm_node(tokens[1]), _norm_node(tokens[2])
            val_tok = tokens[4] if tokens[3].upper() in {"DC", "AC"} and len(tokens) >= 5 else tokens[3]
            val = _parse_spice_num(val_tok)
            components.append(Component(ref=ref, kind=kind, nodes=(n1, n2), value_raw=" ".join(tokens[3:]), value=val))
        elif kind == "X" and len(tokens) >= 5:
            # Subcircuit instance: Xname n1 n2 ... model
            model = tokens[-1]
            nodes = tuple(_norm_node(n) for n in tokens[1:-1])
            components.append(Component(ref=ref, kind="X", nodes=nodes, value_raw=model, model=model))
    return components


def _other_node(comp: Component, node: str) -> str | None:
    if len(comp.nodes) != 2:
        return None
    if comp.nodes[0] == node:
        return comp.nodes[1]
    if comp.nodes[1] == node:
        return comp.nodes[0]
    return None


def _match_opamp(comps: list[Component]) -> Pattern | None:
    opamps = [c for c in comps if c.kind == "X" and len(c.nodes) >= 3]
    resistors = [c for c in comps if c.kind == "R" and c.value is not None and c.value > 0]
    for u in opamps:
        # Standard 5-pin opamp pin order: noninv, inv, vcc, vee, out (or 3-pin: noninv, inv, out)
        noninv = u.nodes[0]
        inv = u.nodes[1]
        out = u.nodes[4] if len(u.nodes) >= 5 else u.nodes[2]
        rf_list = [r for r in resistors if set(r.nodes) == {inv, out}]
        if not rf_list:
            continue
        rf = rf_list[0]
        assert rf.value is not None
        # Check non-inverting: resistor from inv to ground, noninv not grounded
        rg_list = [r for r in resistors if set(r.nodes) == {inv, "0"} and r.ref != rf.ref]
        if rg_list and noninv != "0":
            rg = rg_list[0]
            assert rg.value is not None
            gain = 1.0 + rf.value / rg.value
            return Pattern(
                name="opamp_noninverting",
                category="opamps",
                components={"U": u.ref, "Rf": rf.ref, "Rg": rg.ref},
                nodes={"in": noninv, "inv": inv, "out": out},
                analytic={"gain": gain, "rf_ohm": rf.value, "rg_ohm": rg.value},
                assumptions=["Ideal op-amp with infinite open-loop gain", "Negative feedback active", "Linear output region"],
                validity_range="f << GBW / Av; Vout inside supply rails",
                equations=["opamps.noninverting_gain", "opamps.gbw_closed_loop_bw"],
            )
        # Check inverting: resistor from inv to a non-ground input node
        rin_list = [
            r for r in resistors
            if inv in r.nodes and r.ref != rf.ref and _other_node(r, inv) not in {"0", out, None}
        ]
        if rin_list:
            rin = rin_list[0]
            in_node = _other_node(rin, inv)
            assert rin.value is not None and in_node is not None
            gain = -(rf.value / rin.value)
            return Pattern(
                name="opamp_inverting",
                category="opamps",
                components={"U": u.ref, "Rf": rf.ref, "Rin": rin.ref},
                nodes={"in": in_node, "inv": inv, "out": out},
                analytic={"gain": gain, "rf_ohm": rf.value, "rin_ohm": rin.value},
                assumptions=["Ideal op-amp virtual ground at inverting node", "Negative feedback active"],
                validity_range="f << GBW / (1 + Rf/Rin); Vout inside rails",
                equations=["opamps.inverting_gain", "opamps.gbw_closed_loop_bw"],
            )
    return None


def _match_common_emitter(comps: list[Component]) -> Pattern | None:
    bjts = [c for c in comps if c.kind == "Q" and len(c.nodes) == 3]
    resistors = [c for c in comps if c.kind == "R" and c.value is not None and c.value > 0]
    for q in bjts:
        col, base, emit = q.nodes
        rc_list = [r for r in resistors if col in r.nodes and _other_node(r, col) not in {"0", emit, None}]
        re_list = [r for r in resistors if set(r.nodes) == {emit, "0"}]
        if rc_list and re_list:
            rc = rc_list[0]
            re_r = re_list[0]
            assert rc.value is not None and re_r.value is not None
            est_gain = -(rc.value / re_r.value)
            return Pattern(
                name="common_emitter",
                category="transistors",
                components={"Q": q.ref, "Rc": rc.ref, "Re": re_r.ref},
                nodes={"col": col, "base": base, "emit": emit},
                analytic={"rc_ohm": rc.value, "re_ohm": re_r.value, "est_gain": est_gain},
                assumptions=["Forward-active bias", "Emitter degeneration dominates over intrinsic r_e"],
                validity_range="Linear small-signal swing; Vce > Vce(sat)",
                nonlinear=True,
                equations=["transistors.bjt_ce_gain", "transistors.bjt_ic"],
            )
    return None


def _match_buck(comps: list[Component]) -> Pattern | None:
    inductors = [c for c in comps if c.kind == "L" and c.value is not None and c.value > 0]
    caps = [c for c in comps if c.kind == "C" and c.value is not None and c.value > 0]
    switches = [c for c in comps if c.kind == "M"]
    diodes = [c for c in comps if c.kind == "D"]
    if not (inductors and caps and switches and diodes):
        return None
    for ind in inductors:
        n1, n2 = ind.nodes
        for sw_node, out_node in ((n1, n2), (n2, n1)):
            c_out = [c for c in caps if set(c.nodes) == {out_node, "0"}]
            d_free = [d for d in diodes if sw_node in d.nodes and "0" in d.nodes]
            m_hi = [m for m in switches if sw_node in m.nodes]
            if c_out and d_free and m_hi:
                assert ind.value is not None and c_out[0].value is not None
                f0 = 1.0 / (2.0 * math.pi * math.sqrt(ind.value * c_out[0].value))
                return Pattern(
                    name="buck_converter",
                    category="power",
                    components={"M": m_hi[0].ref, "D": d_free[0].ref, "L": ind.ref, "C": c_out[0].ref},
                    nodes={"sw": sw_node, "out": out_node},
                    analytic={"l_h": ind.value, "c_f": c_out[0].value, "lc_f0_hz": f0},
                    assumptions=["Continuous conduction mode (CCM)", "Ideal switch and diode"],
                    validity_range="D = Vout/Vin, Iload > dIL/2",
                    nonlinear=True,
                    equations=["power.buck_duty", "power.buck_inductor_ripple", "power.buck_cap_ripple"],
                )
    return None


def _match_led_limiter(comps: list[Component]) -> Pattern | None:
    diodes = [c for c in comps if c.kind == "D" and "0" in c.nodes]
    resistors = [c for c in comps if c.kind == "R" and c.value is not None and c.value > 0]
    sources = [c for c in comps if c.kind == "V" and "0" in c.nodes]
    for d in diodes:
        if "led" not in d.model.lower():
            continue
        anode = _other_node(d, "0")
        if anode is None:
            continue
        r_list = [r for r in resistors if anode in r.nodes and "0" not in r.nodes]
        if r_list:
            r = r_list[0]
            src_node = _other_node(r, anode)
            v_sup = None
            for s in sources:
                if src_node in s.nodes and s.value is not None:
                    v_sup = s.value
                    break
            assert r.value is not None
            analytic: dict[str, float] = {"r_ohm": r.value}
            if v_sup is not None:
                analytic["v_supply"] = v_sup
                analytic["est_i_led_2v"] = max(0.0, (v_sup - 2.0) / r.value)
            return Pattern(
                name="led_current_limiter",
                category="diodes",
                components={"R": r.ref, "D": d.ref},
                nodes={"anode": anode, "in": src_node or ""},
                analytic=analytic,
                assumptions=["Constant forward voltage drop Vf (approx 2.0 V if unspecified)"],
                validity_range="Vs > Vf",
                nonlinear=True,
                equations=["diodes.led_series_resistor", "diodes.forward_power"],
            )
    return None


def _match_rlc_series(comps: list[Component]) -> Pattern | None:
    rs = [c for c in comps if c.kind == "R" and c.value is not None and c.value > 0]
    ls = [c for c in comps if c.kind == "L" and c.value is not None and c.value > 0]
    cs = [c for c in comps if c.kind == "C" and c.value is not None and c.value > 0]
    if len(rs) != 1 or len(ls) != 1 or len(cs) != 1:
        return None
    r, ind, cap = rs[0], ls[0], cs[0]
    nodes_r = set(r.nodes)
    nodes_l = set(ind.nodes)
    nodes_c = set(cap.nodes)
    if (nodes_r & nodes_l) and (nodes_l & nodes_c) and "0" in nodes_c:
        assert r.value is not None and ind.value is not None and cap.value is not None
        f0 = 1.0 / (2.0 * math.pi * math.sqrt(ind.value * cap.value))
        q = (1.0 / r.value) * math.sqrt(ind.value / cap.value)
        return Pattern(
            name="rlc_series",
            category="filters",
            components={"R": r.ref, "L": ind.ref, "C": cap.ref},
            nodes={"mid1": next(iter(nodes_r & nodes_l)), "mid2": next(iter(nodes_l & nodes_c))},
            analytic={"f0_hz": f0, "q_factor": q, "r_ohm": r.value, "l_h": ind.value, "c_f": cap.value},
            assumptions=["Linear series RLC resonator"],
            validity_range="Low-parasitic lumped regime",
            equations=["ac.rlc_resonant_freq", "filters.rlc_series_q"],
        )
    return None


def _match_rc_filter(comps: list[Component]) -> Pattern | None:
    rs = [c for c in comps if c.kind == "R" and c.value is not None and c.value > 0]
    cs = [c for c in comps if c.kind == "C" and c.value is not None and c.value > 0]
    if len(rs) != 1 or len(cs) != 1:
        return None
    r, cap = rs[0], cs[0]
    assert r.value is not None and cap.value is not None
    tau = r.value * cap.value
    fc = 1.0 / (2.0 * math.pi * tau)

    # Low-pass: C grounded on one side, shared node with R (R not grounded)
    if "0" in cap.nodes and "0" not in r.nodes:
        out_node = _other_node(cap, "0")
        if out_node and out_node in r.nodes:
            in_node = _other_node(r, out_node) or ""
            return Pattern(
                name="rc_lowpass",
                category="filters",
                components={"R": r.ref, "C": cap.ref},
                nodes={"in": in_node, "out": out_node},
                analytic={"tau_s": tau, "fc_hz": fc, "r_ohm": r.value, "c_f": cap.value},
                assumptions=["Unloaded first-order RC low-pass", "Ideal lumped R and C"],
                validity_range="Frequencies well below capacitor SRF",
                equations=["filters.rc_tau", "filters.rc_cutoff", "filters.rc_lowpass_mag"],
            )

    # High-pass: R grounded on one side, shared node with C (C not grounded)
    if "0" in r.nodes and "0" not in cap.nodes:
        out_node = _other_node(r, "0")
        if out_node and out_node in cap.nodes:
            in_node = _other_node(cap, out_node) or ""
            return Pattern(
                name="rc_highpass",
                category="filters",
                components={"R": r.ref, "C": cap.ref},
                nodes={"in": in_node, "out": out_node},
                analytic={"tau_s": tau, "fc_hz": fc, "r_ohm": r.value, "c_f": cap.value},
                assumptions=["Unloaded first-order RC high-pass", "Ideal lumped R and C"],
                validity_range="Frequencies well below capacitor SRF",
                equations=["filters.rc_tau", "filters.rc_cutoff", "filters.rc_highpass_mag"],
            )
    return None


def _match_rl_lowpass(comps: list[Component]) -> Pattern | None:
    rs = [c for c in comps if c.kind == "R" and c.value is not None and c.value > 0]
    ls = [c for c in comps if c.kind == "L" and c.value is not None and c.value > 0]
    if len(rs) != 1 or len(ls) != 1:
        return None
    r, ind = rs[0], ls[0]
    if "0" in r.nodes and "0" not in ind.nodes:
        out_node = _other_node(r, "0")
        if out_node and out_node in ind.nodes:
            assert r.value is not None and ind.value is not None
            fc = r.value / (2.0 * math.pi * ind.value)
            return Pattern(
                name="rl_lowpass",
                category="filters",
                components={"L": ind.ref, "R": r.ref},
                nodes={"in": _other_node(ind, out_node) or "", "out": out_node},
                analytic={"fc_hz": fc, "r_ohm": r.value, "l_h": ind.value},
                assumptions=["Ideal series inductor and grounded resistor"],
                validity_range="Below inductor SRF; unsaturated core",
                equations=["filters.rl_cutoff"],
            )
    return None


def _match_voltage_divider(comps: list[Component]) -> Pattern | None:
    rs = [c for c in comps if c.kind == "R" and c.value is not None and c.value > 0]
    if len(rs) != 2:
        return None
    r_a, r_b = rs
    sources = [c for c in comps if c.kind == "V" and "0" in c.nodes]
    for r_top, r_bot in ((r_a, r_b), (r_b, r_a)):
        if "0" in r_bot.nodes and "0" not in r_top.nodes:
            out_node = _other_node(r_bot, "0")
            if out_node and out_node in r_top.nodes:
                in_node = _other_node(r_top, out_node) or ""
                assert r_top.value is not None and r_bot.value is not None
                ratio = r_bot.value / (r_top.value + r_bot.value)
                analytic: dict[str, float] = {
                    "ratio": ratio,
                    "r1_ohm": r_top.value,
                    "r2_ohm": r_bot.value,
                }
                for s in sources:
                    if in_node in s.nodes and s.value is not None:
                        analytic["v_in"] = s.value
                        analytic["vout_v"] = s.value * ratio
                        break
                return Pattern(
                    name="voltage_divider",
                    category="dc",
                    components={"R1": r_top.ref, "R2": r_bot.ref},
                    nodes={"in": in_node, "out": out_node},
                    analytic=analytic,
                    assumptions=["Unloaded resistive divider (infinite load impedance)"],
                    validity_range="DC and low frequencies where stray C is negligible",
                    equations=["dc.voltage_divider"],
                )
    return None


_MATCHERS: Final[tuple[Callable[[list[Component]], Pattern | None], ...]] = (
    _match_opamp,
    _match_buck,
    _match_common_emitter,
    _match_led_limiter,
    _match_rlc_series,
    _match_rc_filter,
    _match_rl_lowpass,
    _match_voltage_divider,
)


def recognize_topology(netlist: str) -> Pattern | None:
    """Recognize a canonical circuit topology from a SPICE netlist, or return None."""
    comps = parse_netlist(netlist)
    if not comps:
        return None
    for matcher in _MATCHERS:
        pat = matcher(comps)
        if pat is not None:
            return pat
    return None


__all__ = ["Component", "Pattern", "parse_netlist", "recognize_topology"]
