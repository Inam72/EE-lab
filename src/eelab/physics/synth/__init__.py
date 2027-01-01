"""Reverse-direction deterministic circuit synthesis returning E-series ComponentProposal."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Mapping

from ..constants import get_fundamental
from ..tolerance import snap_e_series


@dataclass(frozen=True)
class ComponentProposal:
    """Synthesized standard-value components and achieved-vs-target metrics."""

    kind: str
    components: dict[str, float]
    achieved: dict[str, float]
    series: str
    equations: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)


def _synth_rc_filter(spec: Mapping[str, Any], kind: str) -> ComponentProposal:
    fc = float(spec["fc_hz"])
    c = float(spec.get("c_f", 100e-9))
    series = str(spec.get("series", "E24"))
    if fc <= 0.0 or c <= 0.0:
        raise ValueError("fc_hz and c_f must be positive")
    r_ideal = 1.0 / (2.0 * math.pi * fc * c)
    r_snap = snap_e_series(r_ideal, series)
    fc_got = 1.0 / (2.0 * math.pi * r_snap * c)
    return ComponentProposal(
        kind=kind,
        components={"R": r_snap, "C": c},
        achieved={"fc_hz": fc_got, "rel_err": abs(fc_got - fc) / fc, "tau_s": r_snap * c},
        series=series,
        equations=["filters.rc_cutoff", "filters.rc_tau"],
        assumptions=["Unloaded first-order RC filter", "Ideal R and C"],
    )


def _synth_divider(spec: Mapping[str, Any]) -> ComponentProposal:
    vin = float(spec["vin"])
    vout = float(spec["vout"])
    r2_raw = float(spec.get("r2_ohm", 10_000.0))
    series = str(spec.get("series", "E24"))
    if vin <= 0.0 or vout <= 0.0 or vout >= vin:
        raise ValueError("Require 0 < vout < vin")
    r2 = snap_e_series(r2_raw, series)
    r1_ideal = r2 * (vin / vout - 1.0)
    r1 = snap_e_series(r1_ideal, series)
    vout_got = vin * r2 / (r1 + r2)
    return ComponentProposal(
        kind="voltage_divider",
        components={"R1": r1, "R2": r2},
        achieved={"vout_v": vout_got, "rel_err": abs(vout_got - vout) / vout, "i_quiescent_a": vin / (r1 + r2)},
        series=series,
        equations=["dc.voltage_divider"],
        assumptions=["Unloaded divider"],
    )


def _synth_led(spec: Mapping[str, Any]) -> ComponentProposal:
    vs = float(spec["v_supply"])
    vf = float(spec["v_f"])
    i_led = float(spec["i_led_a"])
    series = str(spec.get("series", "E24"))
    if vs <= vf or i_led <= 0.0:
        raise ValueError("Require v_supply > v_f and i_led_a > 0")
    r_ideal = (vs - vf) / i_led
    r = snap_e_series(r_ideal, series)
    i_got = (vs - vf) / r
    return ComponentProposal(
        kind="led",
        components={"R": r},
        achieved={"i_led_a": i_got, "power_w": (i_got ** 2) * r, "rel_err": abs(i_got - i_led) / i_led},
        series=series,
        equations=["diodes.led_series_resistor", "dc.power_i2r"],
        assumptions=["Constant forward voltage Vf at operating current"],
    )


def _synth_opamp_inverting(spec: Mapping[str, Any]) -> ComponentProposal:
    gain_mag = abs(float(spec["gain"]))
    rin = snap_e_series(float(spec.get("rin_ohm", 1_000.0)), str(spec.get("series", "E24")))
    series = str(spec.get("series", "E24"))
    if gain_mag <= 0.0:
        raise ValueError("gain magnitude must be positive")
    rf = snap_e_series(gain_mag * rin, series)
    got = -(rf / rin)
    return ComponentProposal(
        kind="opamp_inverting",
        components={"Rin": rin, "Rf": rf},
        achieved={"gain": got, "rel_err": abs(abs(got) - gain_mag) / gain_mag},
        series=series,
        equations=["opamps.inverting_gain"],
        assumptions=["Ideal op-amp with virtual ground"],
    )


def _synth_opamp_noninverting(spec: Mapping[str, Any]) -> ComponentProposal:
    gain = float(spec["gain"])
    series = str(spec.get("series", "E24"))
    if gain <= 1.0:
        raise ValueError("Non-inverting gain must be > 1.0")
    rg = snap_e_series(float(spec.get("rg_ohm", 1_000.0)), series)
    rf = snap_e_series((gain - 1.0) * rg, series)
    got = 1.0 + rf / rg
    return ComponentProposal(
        kind="opamp_noninverting",
        components={"Rg": rg, "Rf": rf},
        achieved={"gain": got, "rel_err": abs(got - gain) / gain},
        series=series,
        equations=["opamps.noninverting_gain"],
        assumptions=["Ideal op-amp in negative feedback"],
    )


def _synth_ce_bias(spec: Mapping[str, Any]) -> ComponentProposal:
    vcc = float(spec["vcc"])
    ic = float(spec["ic_a"])
    gain = abs(float(spec.get("gain", 10.0)))
    beta = float(spec.get("beta", 100.0))
    series = str(spec.get("series", "E24"))
    if vcc <= 0.0 or ic <= 0.0 or gain <= 0.0:
        raise ValueError("vcc, ic_a, and gain must be positive")
    # Center collector at ~0.55*Vcc, emitter at ~0.55*Vcc / (gain + 1) -> approximate degeneration rule
    rc = snap_e_series((0.45 * vcc) / ic, series)
    re = snap_e_series(rc / gain, series)
    ve = ic * re
    vb = ve + 0.7
    r2 = snap_e_series((0.1 * beta * re) if beta > 0 else 10_000.0, series)
    r1 = snap_e_series(r2 * (vcc / vb - 1.0), series)
    return ComponentProposal(
        kind="common_emitter_bias",
        components={"Rc": rc, "Re": re, "R1": r1, "R2": r2},
        achieved={"est_gain": rc / re, "vb_v": vb, "ve_v": ve, "vc_v": vcc - ic * rc},
        series=series,
        equations=["transistors.bjt_ce_gain", "transistors.bjt_ic"],
        assumptions=["Vbe ~= 0.7 V", "Stiff base divider approximation", "Forward-active region"],
    )


def _synth_buck(spec: Mapping[str, Any]) -> ComponentProposal:
    vin = float(spec["vin"])
    vout = float(spec["vout"])
    iout = float(spec["iout"])
    fsw = float(spec["fsw_hz"])
    ripple_frac = float(spec.get("ripple_frac", 0.3))
    v_ripple = float(spec.get("v_ripple", 0.05))
    series = str(spec.get("series", "E24"))
    if vin <= vout or vout <= 0.0 or iout <= 0.0 or fsw <= 0.0:
        raise ValueError("Invalid buck converter specification")
    duty = vout / vin
    dil = ripple_frac * iout
    l_ideal = vout * (1.0 - duty) / (fsw * dil)
    c_ideal = dil / (8.0 * fsw * v_ripple)
    l_snap = snap_e_series(l_ideal, series)
    c_snap = snap_e_series(c_ideal, series)
    return ComponentProposal(
        kind="buck",
        components={"L": l_snap, "Cout": c_snap},
        achieved={"duty": duty, "dIL_a": vout * (1.0 - duty) / (fsw * l_snap)},
        series=series,
        equations=["power.buck_duty", "power.buck_inductor_ripple", "power.buck_cap_ripple"],
        assumptions=["CCM operation", "Ideal capacitor (ESR = 0)", "Ideal switch/diode"],
    )


def _synth_noise(spec: Mapping[str, Any]) -> ComponentProposal:
    vn_max = float(spec["vn_max_rms"])
    bw = float(spec["bw_hz"])
    temp_k = float(spec.get("temp_k", 300.0))
    if vn_max <= 0.0 or bw <= 0.0 or temp_k <= 0.0:
        raise ValueError("vn_max_rms, bw_hz, and temp_k must be positive")
    k_b = get_fundamental("k_B")
    r_max = (vn_max ** 2) / (4.0 * k_b * temp_k * bw)
    return ComponentProposal(
        kind="noise",
        components={"R_max": r_max},
        achieved={"vn_rms": vn_max, "bw_hz": bw},
        series="exact",
        equations=["noise.johnson_rms"],
        assumptions=["Thermal noise only", "Brick-wall noise bandwidth"],
    )


def synthesize(spec: Mapping[str, Any]) -> ComponentProposal:
    """Synthesize a ComponentProposal from a declarative design spec dictionary."""
    kind = str(spec.get("kind", "")).strip().lower()
    if kind in {"rc_lowpass", "rc_highpass"}:
        return _synth_rc_filter(spec, kind)
    if kind in {"voltage_divider", "divider"}:
        return _synth_divider(spec)
    if kind == "led":
        return _synth_led(spec)
    if kind == "opamp_inverting":
        return _synth_opamp_inverting(spec)
    if kind == "opamp_noninverting":
        return _synth_opamp_noninverting(spec)
    if kind in {"common_emitter_bias", "bias"}:
        return _synth_ce_bias(spec)
    if kind in {"buck", "power"}:
        return _synth_buck(spec)
    if kind == "noise":
        return _synth_noise(spec)
    raise ValueError(f"Unsupported synthesis kind: {kind!r}")


__all__ = ["ComponentProposal", "synthesize"]
