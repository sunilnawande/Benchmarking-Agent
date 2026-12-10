"""Evidence-based diagnostics for saved PC benchmark records.

This module deliberately avoids universal hardware grades. It reports measured
signals, historical movement where comparable records exist, and coverage gaps.
"""
from __future__ import annotations

from datetime import datetime
from statistics import median


def _ts(record):
    value = record.get("timestamp", "")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return 0


def _latest(records, key):
    matches = [r for r in records if r.get("benchmark") == key and r.get("status") == "success"]
    return max(matches, key=_ts) if matches else None


def _num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _fmt(value, digits=2):
    return f"{value:,.{digits}f}"


def build_diagnostics(records):
    """Return factual observations and a coverage-only scorecard."""
    records = list(records or [])
    latest = {key: _latest(records, key) for key in
              ("cpu", "multichase", "multiload", "pingpong", "fairness", "disk", "network", "gpu_d3d")}
    findings = []
    categories = []

    # CPU throughput, scaling and tail-latency signal.
    r = latest["cpu"]
    if r:
        m = r.get("metrics", {})
        one, many = m.get("single_thread", {}), m.get("multi_thread", {})
        speedup = m.get("multi_thread_speedup")
        if _num(one.get("events_per_second")) and _num(many.get("events_per_second")):
            findings.append({"area": "CPU", "level": "observed",
                "finding": f"Single-thread throughput is {_fmt(one['events_per_second'])} events/s; multi-thread throughput is {_fmt(many['events_per_second'])} events/s across {many.get('threads', 'reported')} threads."})
        if _num(speedup):
            findings.append({"area": "CPU scaling", "level": "observed",
                "finding": f"Measured multi-thread speedup is {_fmt(speedup)}x. This is a workload-specific scaling result, not a general CPU grade."})
        avg, p95, mx = many.get("latency_average_ms"), many.get("latency_95th_percentile_ms"), many.get("latency_max_ms")
        if _num(avg) and _num(p95) and _num(mx) and avg > 0 and mx > avg * 5:
            findings.append({"area": "CPU latency", "level": "investigate",
                "finding": f"Multi-thread maximum latency ({_fmt(mx)} ms) is over 5x its average ({_fmt(avg)} ms), while p95 is {_fmt(p95)} ms. This indicates occasional long-tail delays in this run; repeat under idle conditions before attributing a cause."})
        categories.append(("CPU", "measured"))
    else:
        categories.append(("CPU", "not measured"))

    # Memory: describe measurements and historical movement, never claim absolute quality.
    r = latest["multichase"]
    if r:
        value = r.get("metrics", {}).get("latency_ns")
        if _num(value):
            history = [x.get("metrics", {}).get("latency_ns") for x in records
                       if x.get("benchmark") == "multichase" and x.get("status") == "success"]
            history = [x for x in history if _num(x)]
            note = "No hardware reference baseline is configured."
            if len(history) >= 3:
                med = median(history)
                pct = ((value - med) / med * 100) if med else 0
                note = f"Latest result is {pct:+.1f}% versus this agent's historical median ({_fmt(med)} ns, {len(history)} runs); this is a self-comparison, not a hardware ranking."
            findings.append({"area": "Memory latency", "level": "observed",
                "finding": f"Latest pointer-chasing latency is {_fmt(value, 3)} ns. {note}"})
            if value < 30:
                findings.append({"area": "Memory latency sanity check", "level": "investigate",
                    "finding": f"Measured latency ({_fmt(value, 3)} ns) is below typical DRAM range (~70-120+ ns) for a 256 MiB test; verify test memory size/flags before treating this as DRAM latency."})
        categories.append(("Memory latency", "measured"))
    else:
        categories.append(("Memory latency", "not measured"))

    r = latest["multiload"]
    if r:
        m = r.get("metrics", {})
        bw = m.get("average_bandwidth_mibs")
        if _num(bw):
            findings.append({"area": "Memory bandwidth", "level": "observed",
                "finding": f"Measured average bandwidth is {_fmt(bw)} MiB/s using workload {m.get('workload', 'recorded by benchmark')}. Results depend on workload, thread count and WSL2 scheduling."})
        categories.append(("Memory bandwidth", "measured"))
    else:
        categories.append(("Memory bandwidth", "not measured"))

    # Core-to-core communication.
    r = latest["pingpong"]
    if r:
        m = r.get("metrics", {})
        mean, sd = m.get("mean_ns", m.get("average_latency_ns")), m.get("standard_deviation_ns")
        if _num(mean):
            detail = f"Mean measured latency is {_fmt(mean, 3)} ns across {m.get('pair_count', m.get('pairs_tested', 'reported'))} core pairs."
            if _num(sd): detail += f" Standard deviation is {_fmt(sd, 3)} ns."
            findings.append({"area": "Core-to-core", "level": "observed", "finding": detail})
        categories.append(("Core-to-core", "measured"))
    else:
        categories.append(("Core-to-core", "not measured"))

    # Fairness: compare variation, not average latency as a universal goodness metric.
    r = latest["fairness"]
    if r:
        m = r.get("metrics", {})
        u, rel = m.get("unrelaxed", {}), m.get("relaxed", {})
        ud, rd = u.get("average_thread_deviation_ns"), rel.get("average_thread_deviation_ns")
        ua, ra = u.get("average_latency_ns"), rel.get("average_latency_ns")
        if _num(ud) and _num(rd):
            findings.append({"area": "Thread fairness", "level": "observed",
                "finding": f"Average thread deviation: unrelaxed {_fmt(ud)} ns; relaxed {_fmt(rd)} ns. " +
                (f"Average latency is {_fmt(ua)} ns unrelaxed versus {_fmt(ra)} ns relaxed. " if _num(ua) and _num(ra) else "") +
                "These are different synchronization modes; lower deviation does not mean lower latency or prove an OS scheduling problem."})
        categories.append(("Thread fairness", "measured"))
    else:
        categories.append(("Thread fairness", "not measured"))

    # Disk workload values and caveat.
    r = latest["disk"]
    if r:
        m = r.get("metrics", {})
        seqr, seqw, rr = m.get("sequential_read", {}), m.get("sequential_write", {}), m.get("random_read", {})
        read_bw, write_bw, rand_bw = seqr.get("bandwidth_bytes_per_second"), seqw.get("bandwidth_bytes_per_second"), rr.get("bandwidth_bytes_per_second")
        def mb(v): return v / 1_000_000 if _num(v) else None
        if any(v is not None for v in (read_bw, write_bw, rand_bw)):
            findings.append({"area": "Disk I/O", "level": "observed",
                "finding": f"Latest fio workload: sequential read {mb(read_bw):.1f} MB/s, sequential write {mb(write_bw):.1f} MB/s, random read {mb(rand_bw):.1f} MB/s (where available). This is a 256 MiB temporary-file test through WSL2; it is not a native-drive specification or universal SSD rating."})
        categories.append(("Disk I/O", "measured"))
    else:
        categories.append(("Disk I/O", "not measured"))

    # Network ping is not internet throughput.
    r = latest["network"]
    if r:
        m = r.get("metrics", {})
        avg, loss = m.get("average_ms"), m.get("packet_loss_percent")
        if _num(avg):
            findings.append({"area": "Network", "level": "observed",
                "finding": f"Ping average is {_fmt(avg, 3)} ms; packet loss is {_fmt(loss, 2)}% where reported. This measures latency to the configured ping target, not internet download/upload speed."})
        categories.append(("Network latency", "measured"))
    else:
        categories.append(("Network latency", "not measured"))

    r = latest.get("gpu_d3d")
    if r and _num((r.get("metrics") or {}).get("compute_gflops")):
        gm = r.get("metrics", {})
        gflops = gm.get("compute_gflops")
        rb = gm.get("buffer_readback_mibs")
        findings.append({"area": "GPU compute (Direct3D 11)", "level": "observed",
            "finding": f"Native Windows Direct3D 11 FP32 compute throughput measured {_fmt(gflops, 1)} GFLOP/s" +
            (f" with {_fmt(rb, 1)} MiB/s staging readback" if _num(rb) else "") +
            f" on {gm.get('adapter_name', 'detected GPU')} (Feature Level {gm.get('feature_level', '11.0')}, no administrator elevation)."})
        categories.append(("GPU performance", "measured"))
    else:
        categories.append(("GPU performance", "not measured"))

    categories.extend([
        ("Thermal / throttling", "not measured"),
        ("Application-specific workloads", "not measured"),
    ])
    gaps_note = (
        "Temperature/throttling telemetry and application-specific workloads are not present in saved records."
        if categories[-3][1] == "measured"
        else "No GPU benchmark, temperature/throttling telemetry, or real application workload is present in the saved records."
    )
    findings.append({"area": "Coverage gaps", "level": "information", "finding": gaps_note})

    measured = sum(status == "measured" for _, status in categories)
    total = len(categories)
    return {
        "analysis_type": "evidence_based_diagnostics",
        "environment_note": "The recorded benchmark environment is WSL2. Results can differ from native Windows and are affected by host scheduling, power state and background activity.",
        "coverage": {"measured_categories": measured, "total_categories": total,
                     "coverage_percent": round(measured / total * 100, 1),
                     "categories": [{"category": name, "status": status} for name, status in categories]},
        "performance_score": None,
        "performance_score_note": "No universal 0-100 performance score is calculated because no validated reference hardware baseline or controlled cross-device comparison set is configured.",
        "findings": findings,
    }


def format_diagnostics(report):
    lines = ["PERFORMANCE DIAGNOSTICS", "", report["environment_note"], "",
             f"Benchmark coverage: {report['coverage']['measured_categories']}/{report['coverage']['total_categories']} categories ({report['coverage']['coverage_percent']}%).",
             "This is a coverage measure, not a performance score.", ""]
    for item in report["findings"]:
        lines.append(f"{item['area']} [{item['level']}]: {item['finding']}")
    lines += ["", "CATEGORY SCORECARD"]
    for item in report["coverage"]["categories"]:
        lines.append(f"- {item['category']}: {item['status']}")
    lines += ["", "Performance score: Not assigned.", report["performance_score_note"]]
    return "\n".join(lines)
