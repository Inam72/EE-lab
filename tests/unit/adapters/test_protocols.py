from eelab.shared.adapters.protocols import (
    DiscoveryAdapter,
    ExecutorAdapter,
    FileLoadStatus,
    LifecycleAdapter,
    LifecycleProbe,
    ParserAdapter,
    ValidationReport,
    ValidatorAdapter,
)


def test_five_adapter_protocols_exist() -> None:
    assert DiscoveryAdapter is not None
    assert LifecycleAdapter is not None
    assert ParserAdapter is not None
    assert ExecutorAdapter is not None
    assert ValidatorAdapter is not None


def test_file_load_status_values() -> None:
    assert FileLoadStatus.VERIFIED.value == "verified"
    assert FileLoadStatus.INCONCLUSIVE.value == "inconclusive"
    assert FileLoadStatus.UNKNOWN.value == "unknown"


def test_probe_and_validation_models() -> None:
    probe = LifecycleProbe(
        tool_name="ltspice",
        process_behavior="single_instance",
        window_behavior="top_level",
        document_behavior="mdi",
        file_open_mechanism="argv",
        focus_success_rate=1.0,
        status=FileLoadStatus.VERIFIED,
    )
    assert probe.passes_gate() is True

    inc = LifecycleProbe(
        tool_name="unknown",
        process_behavior="unknown",
        window_behavior="unknown",
        document_behavior="unknown",
        file_open_mechanism="unknown",
        focus_success_rate=0.0,
        status=FileLoadStatus.INCONCLUSIVE,
    )
    assert inc.passes_gate() is False

    report = ValidationReport(ok=True, errors=(), warnings=())
    assert report.ok is True
