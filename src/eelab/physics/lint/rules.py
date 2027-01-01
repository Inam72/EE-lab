"""Built-in deterministic physics lint rules with explicit equation/datasheet citations."""
from __future__ import annotations

from typing import Any, Mapping

from ..patterns import Pattern
from . import LintFinding, register_rule


def _get_part_limits(params: Mapping[str, Any], datasheets: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
    part = str(params.get("part", "")).strip()
    if not part or part not in datasheets:
        return part, {}
    return part, dict(datasheets[part].get("limits", {}))


@register_rule("abs_max_voltage")
def rule_abs_max_voltage(
    sim_result: Mapping[str, Any],
    pattern: Pattern | None,
    params: Mapping[str, Any],
    datasheets: Mapping[str, Any],
) -> list[LintFinding]:
    part, limits = _get_part_limits(params, datasheets)
    v_lim = limits.get("Vcc_max") or limits.get("Vceo_max")
    if v_lim is None:
        return []
    limit_val = float(v_lim["value"])
    page = int(v_lim.get("page", 0))
    ref = f"datasheet:{part} p.{page}"
    derated = 0.8 * limit_val
    out: list[LintFinding] = []
    for node, val_raw in dict(sim_result.get("node_voltages", {})).items():
        val = abs(float(val_raw))
        if val > limit_val:
            out.append(LintFinding("abs_max_voltage", "fail", f"Node {node} voltage {val:.2f}V exceeds abs max {limit_val:.2f}V", ref, val, limit_val))
        elif val > derated:
            out.append(LintFinding("abs_max_voltage", "warn", f"Node {node} voltage {val:.2f}V exceeds 80% derating ({derated:.2f}V)", ref, val, derated))
    return out


@register_rule("abs_max_current")
def rule_abs_max_current(
    sim_result: Mapping[str, Any],
    pattern: Pattern | None,
    params: Mapping[str, Any],
    datasheets: Mapping[str, Any],
) -> list[LintFinding]:
    part, limits = _get_part_limits(params, datasheets)
    i_lim = limits.get("Ic_max") or limits.get("Iout_max")
    if i_lim is None:
        return []
    limit_val = float(i_lim["value"])
    page = int(i_lim.get("page", 0))
    ref = f"datasheet:{part} p.{page}"
    derated = 0.8 * limit_val
    out: list[LintFinding] = []
    for branch, val_raw in dict(sim_result.get("branch_currents", {})).items():
        val = abs(float(val_raw))
        if val > limit_val:
            out.append(LintFinding("abs_max_current", "fail", f"Branch {branch} current {val:.4f}A exceeds abs max {limit_val:.4f}A", ref, val, limit_val))
        elif val > derated:
            out.append(LintFinding("abs_max_current", "warn", f"Branch {branch} current {val:.4f}A exceeds 80% derating ({derated:.4f}A)", ref, val, derated))
    return out


@register_rule("rc_cutoff_mismatch")
def rule_rc_cutoff_mismatch(
    sim_result: Mapping[str, Any],
    pattern: Pattern | None,
    params: Mapping[str, Any],
    datasheets: Mapping[str, Any],
) -> list[LintFinding]:
    if pattern is None or pattern.name not in {"rc_lowpass", "rc_highpass"}:
        return []
    if "fc_hz" not in sim_result or "fc_hz" not in pattern.analytic:
        return []
    fc_sim = float(sim_result["fc_hz"])
    fc_ana = float(pattern.analytic["fc_hz"])
    if fc_ana <= 0.0:
        return []
    rel_err = abs(fc_sim - fc_ana) / fc_ana
    ref = "eq:filters.rc_cutoff"
    if rel_err > 0.15:
        return [LintFinding("rc_cutoff_mismatch", "fail", f"Simulated fc={fc_sim:.2f}Hz deviates {rel_err*100:.1f}% from analytic {fc_ana:.2f}Hz", ref, fc_sim, fc_ana)]
    if rel_err > 0.05:
        return [LintFinding("rc_cutoff_mismatch", "warn", f"Simulated fc={fc_sim:.2f}Hz deviates {rel_err*100:.1f}% from analytic {fc_ana:.2f}Hz", ref, fc_sim, fc_ana)]
    return []


@register_rule("led_overcurrent")
def rule_led_overcurrent(
    sim_result: Mapping[str, Any],
    pattern: Pattern | None,
    params: Mapping[str, Any],
    datasheets: Mapping[str, Any],
) -> list[LintFinding]:
    if pattern is None or pattern.name != "led_current_limiter":
        return []
    i_max = float(params.get("i_led_max_a", 0.020))
    branches = dict(sim_result.get("branch_currents", {}))
    if "i_led" not in branches:
        return []
    i_led = abs(float(branches["i_led"]))
    ref = "eq:diodes.led_series_resistor"
    if i_led > i_max:
        return [LintFinding("led_overcurrent", "fail", f"LED current {i_led*1000:.2f}mA exceeds max {i_max*1000:.2f}mA", ref, i_led, i_max)]
    if i_led > 0.8 * i_max:
        return [LintFinding("led_overcurrent", "warn", f"LED current {i_led*1000:.2f}mA exceeds 80% of max {i_max*1000:.2f}mA", ref, i_led, 0.8 * i_max)]
    return []


@register_rule("opamp_rail_clipping")
def rule_opamp_rail_clipping(
    sim_result: Mapping[str, Any],
    pattern: Pattern | None,
    params: Mapping[str, Any],
    datasheets: Mapping[str, Any],
) -> list[LintFinding]:
    if "vout_pk" not in sim_result or "v_rail" not in params:
        return []
    vout_pk = abs(float(sim_result["vout_pk"]))
    v_rail = abs(float(params["v_rail"]))
    ref = "eq:opamps.inverting_gain"
    if vout_pk > v_rail:
        return [LintFinding("opamp_rail_clipping", "fail", f"Peak output {vout_pk:.2f}V clips supply rail {v_rail:.2f}V", ref, vout_pk, v_rail)]
    if vout_pk > 0.9 * v_rail:
        return [LintFinding("opamp_rail_clipping", "warn", f"Peak output {vout_pk:.2f}V approaches supply rail {v_rail:.2f}V", ref, vout_pk, 0.9 * v_rail)]
    return []


@register_rule("thermal_junction_limit")
def rule_thermal_junction_limit(
    sim_result: Mapping[str, Any],
    pattern: Pattern | None,
    params: Mapping[str, Any],
    datasheets: Mapping[str, Any],
) -> list[LintFinding]:
    if "power_w" not in sim_result or "rth_ja" not in params:
        return []
    pd = float(sim_result["power_w"])
    ta_c = float(params.get("ta_c", 25.0))
    rth_ja = float(params["rth_ja"])
    tj_max_c = float(params.get("tj_max_c", 150.0))
    tj_c = ta_c + pd * rth_ja
    ref = "eq:thermal.junction_temp"
    if tj_c > tj_max_c:
        return [LintFinding("thermal_junction_limit", "fail", f"Estimated Tj={tj_c:.1f}C exceeds max {tj_max_c:.1f}C", ref, tj_c, tj_max_c)]
    if tj_c > tj_max_c - 25.0:
        return [LintFinding("thermal_junction_limit", "warn", f"Estimated Tj={tj_c:.1f}C within 25C of max {tj_max_c:.1f}C", ref, tj_c, tj_max_c - 25.0)]
    return []


@register_rule("nyquist_aliasing")
def rule_nyquist_aliasing(
    sim_result: Mapping[str, Any],
    pattern: Pattern | None,
    params: Mapping[str, Any],
    datasheets: Mapping[str, Any],
) -> list[LintFinding]:
    if "f_signal_hz" not in sim_result or "f_sample_hz" not in params:
        return []
    f_sig = float(sim_result["f_signal_hz"])
    f_nyq = 0.5 * float(params["f_sample_hz"])
    ref = "eq:adc.nyquist_freq"
    if f_sig >= f_nyq:
        return [LintFinding("nyquist_aliasing", "fail", f"Signal {f_sig:.1f}Hz aliases at Nyquist limit {f_nyq:.1f}Hz", ref, f_sig, f_nyq)]
    if f_sig >= 0.8 * f_nyq:
        return [LintFinding("nyquist_aliasing", "warn", f"Signal {f_sig:.1f}Hz leaves narrow anti-alias margin below {f_nyq:.1f}Hz", ref, f_sig, 0.8 * f_nyq)]
    return []


@register_rule("phase_margin_stability")
def rule_phase_margin_stability(
    sim_result: Mapping[str, Any],
    pattern: Pattern | None,
    params: Mapping[str, Any],
    datasheets: Mapping[str, Any],
) -> list[LintFinding]:
    if "phase_margin_deg" not in sim_result:
        return []
    pm = float(sim_result["phase_margin_deg"])
    ref = "eq:control.phase_margin"
    if pm < 20.0:
        return [LintFinding("phase_margin_stability", "fail", f"Phase margin {pm:.1f} deg is dangerously low (< 20 deg)", ref, pm, 20.0)]
    if pm < 45.0:
        return [LintFinding("phase_margin_stability", "warn", f"Phase margin {pm:.1f} deg is below recommended 45 deg", ref, pm, 45.0)]
    return []


@register_rule("capacitor_voltage_derating")
def rule_cap_voltage_derating(
    sim_result: Mapping[str, Any],
    pattern: Pattern | None,
    params: Mapping[str, Any],
    datasheets: Mapping[str, Any],
) -> list[LintFinding]:
    if "cap_voltage" not in sim_result or "cap_v_rating" not in params:
        return []
    v_cap = abs(float(sim_result["cap_voltage"]))
    v_rat = float(params["cap_v_rating"])
    ref = "eq:power.capacitor_energy"
    if v_cap > v_rat:
        return [LintFinding("capacitor_voltage_derating", "fail", f"Capacitor voltage {v_cap:.2f}V exceeds rating {v_rat:.2f}V", ref, v_cap, v_rat)]
    if v_cap > 0.8 * v_rat:
        return [LintFinding("capacitor_voltage_derating", "warn", f"Capacitor voltage {v_cap:.2f}V exceeds 80% derating ({0.8*v_rat:.2f}V)", ref, v_cap, 0.8 * v_rat)]
    return []
