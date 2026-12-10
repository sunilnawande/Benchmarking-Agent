"""Transparent workload-oriented PC scoring for the local benchmark agent.

V1 scores are heuristic workload-fit estimates, not industry-standard benchmark
percentiles. Thresholds are deliberately visible and can be calibrated later.
Only successful saved measurements are used. WSL2 results are labelled accordingly.
"""
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30), "IST")

# Reference targets for a practical 0-100 workload-fit scale. These are internal
# v1 targets, not claims about industry averages or a comparison to other laptops.
TARGETS = {
    "cpu_single_eps": 1000.0,
    "cpu_multi_eps": 8000.0,
    "memory_bandwidth_mib_s": 30000.0,
    "memory_latency_ns": 70.0,
    "disk_seq_mib_s": 1000.0,
    "gpu_compute_gflops": 500.0,
}


def _latest(records, keys):
    matches = [r for r in records if r.get("status") == "success" and
               (r.get("benchmark") in keys or r.get("benchmark_name", "").lower() in keys)]
    matches.sort(key=lambda r: r.get("timestamp", ""), reverse=True)
    return matches[0] if matches else None


def _cap(value):
    return max(0.0, min(100.0, float(value)))


def _higher(value, target):
    if value is None: return None
    return _cap((float(value) / target) * 100.0)


def _lower(value, target):
    if value is None or float(value) <= 0: return None
    return _cap((target / float(value)) * 100.0)


def _average(values):
    values = [v for v in values if v is not None]
    return round(sum(values) / len(values), 1) if values else None


def build_scorecard(records):
    records = list(records or [])
    cpu = _latest(records, {"cpu", "cpu performance"})
    memlat = _latest(records, {"multichase", "memory latency"})
    mllat = _latest(records, {"multiload_latency", "multiload latency"})
    membw = _latest(records, {"multiload", "memory bandwidth"})
    loaded = _latest(records, {"loaded_latency", "loaded latency"})
    pingpong = _latest(records, {"pingpong", "core-to-core communication"})
    fairness = _latest(records, {"fairness", "thread fairness"})
    disk = _latest(records, {"disk", "disk i/o (fio)"})
    network = _latest(records, {"network", "network latency"})
    gpu_rec = _latest(records, {"gpu_d3d", "windows direct3d 11 gpu compute", "windows gpu capability assessment (no-admin)"})
    if gpu_rec is None:
        gpu_matches = [r for r in records if r.get("benchmark") == "gpu_d3d" and r.get("status") in {"success", "detected_not_benchmarked"}]
        gpu_matches.sort(key=lambda r: r.get("timestamp", ""), reverse=True)
        gpu_rec = gpu_matches[0] if gpu_matches else None

    cm = (cpu or {}).get("metrics", {})
    single = (cm.get("single_thread") or {}).get("events_per_second")
    multi = (cm.get("multi_thread") or {}).get("events_per_second")
    if single is None: single = (cm.get("single_thread") or {}).get("events_per_sec")
    if multi is None: multi = (cm.get("multi_thread") or {}).get("events_per_sec")
    latency = ((memlat or {}).get("metrics") or {}).get("latency_ns")
    multiload_latency = ((mllat or {}).get("metrics") or {}).get("latency_ns")
    bandwidth = ((membw or {}).get("metrics") or {}).get("average_bandwidth_mibs")
    loaded_m = (loaded or {}).get("metrics") or {}
    loaded_latency = loaded_m.get("latency_ns")
    loaded_bandwidth = loaded_m.get("average_bandwidth_mibs")
    pp_m = (pingpong or {}).get("metrics") or {}
    pingpong_mean = pp_m.get("mean_ns")
    pingpong_min = pp_m.get("minimum_ns")
    pingpong_max = pp_m.get("maximum_ns")
    fair_m = (fairness or {}).get("metrics") or {}
    fairness_unrelaxed = (fair_m.get("unrelaxed") or {}).get("average_latency_ns")
    fairness_relaxed = (fair_m.get("relaxed") or {}).get("average_latency_ns")
    dm = (disk or {}).get("metrics", {})
    read_bps = ((dm.get("sequential_read") or {}).get("bandwidth_bytes_per_second"))
    write_bps = ((dm.get("sequential_write") or {}).get("bandwidth_bytes_per_second"))
    read_mib = read_bps / (1024 * 1024) if read_bps else None
    write_mib = write_bps / (1024 * 1024) if write_bps else None
    net_m = (network or {}).get("metrics") or {}
    network_avg_ms = net_m.get("average_ms")
    gpu_info = (gpu_rec or {}).get("gpu") or {}
    gpu_m = (gpu_rec or {}).get("metrics") or {}
    gpu_gflops = gpu_m.get("compute_gflops")
    gpu_readback_mibs = gpu_m.get("buffer_readback_mibs")

    cpu_single = _higher(single, TARGETS["cpu_single_eps"])
    cpu_multi = _higher(multi, TARGETS["cpu_multi_eps"])
    mem_bw_score = _higher(bandwidth, TARGETS["memory_bandwidth_mib_s"])
    mem_lat_score = _lower(latency, TARGETS["memory_latency_ns"])
    disk_read_score = _higher(read_mib, TARGETS["disk_seq_mib_s"])
    disk_write_score = _higher(write_mib, TARGETS["disk_seq_mib_s"])
    gpu_compute_score = round(_higher(gpu_gflops, TARGETS["gpu_compute_gflops"]), 1) if gpu_gflops is not None else None

    everyday = _average([cpu_single, mem_lat_score, disk_read_score])
    programming = _average([cpu_single, cpu_multi, mem_bw_score, disk_read_score, disk_write_score])
    multitasking = _average([cpu_multi, mem_bw_score, mem_lat_score])
    available = [(25, everyday), (30, programming), (25, multitasking), (20, gpu_compute_score)]
    denom = sum(weight for weight, score in available if score is not None)
    overall_score = round(sum(weight * score for weight, score in available if score is not None) / denom, 1) if denom else None

    return {
        "generated_at": datetime.now(IST).isoformat(timespec="seconds"),
        "environment": "WSL2/Linux measurements + native Windows Direct3D 11 GPU compute",
        "method": "Workload-fit score calculated against documented reference targets",
        "targets": TARGETS,
        "measurements": {
            "cpu_single_events_per_second": single,
            "cpu_multi_events_per_second": multi,
            "memory_latency_ns": latency,
            "multiload_latency_ns": multiload_latency,
            "memory_bandwidth_mib_s": bandwidth,
            "loaded_latency_ns": loaded_latency,
            "loaded_latency_bandwidth_mib_s": loaded_bandwidth,
            "pingpong_mean_ns": pingpong_mean,
            "pingpong_min_ns": pingpong_min,
            "pingpong_max_ns": pingpong_max,
            "fairness_unrelaxed_ns": fairness_unrelaxed,
            "fairness_relaxed_ns": fairness_relaxed,
            "disk_sequential_read_mib_s": round(read_mib, 1) if read_mib is not None else None,
            "disk_sequential_write_mib_s": round(write_mib, 1) if write_mib is not None else None,
            "network_latency_ms": network_avg_ms,
            "gpu_compute_gflops": gpu_gflops,
            "gpu_readback_mib_s": gpu_readback_mibs,
        },
        "gpu": {
            "name": gpu_m.get("adapter_name") or gpu_info.get("Name"),
            "driver_version": gpu_info.get("DriverVersion"),
            "status": (gpu_rec or {}).get("status"),
            "dedicated_vram_mib": gpu_m.get("dedicated_vram_mib"),
            "feature_level": gpu_m.get("feature_level"),
        },
        "scores": {
            "everyday_work": everyday,
            "programming": programming,
            "multitasking": multitasking,
            "gpu_compute": gpu_compute_score,
            "overall": overall_score,
        },
        "coverage": {
            "everyday_work": everyday is not None,
            "programming": programming is not None,
            "multitasking": multitasking is not None,
            "gpu_compute": gpu_compute_score is not None,
            "thermal_telemetry": False,
        },
        "notes": [
            "GPU compute is measured on native Windows via Direct3D 11 hardware compute shaders (no administrator elevation).",
            "Thermal telemetry requires hardware sensor access not exposed by default in WSL2.",
            "WSL2 virtualization and Windows host activity can affect CPU, memory and disk results.",
        ],
    }


def format_scorecard(data):
    scores = data["scores"]
    m = data["measurements"]
    def show(value): return f"{value:.1f}/100" if value is not None else "Not measured"
    lines = [
        "\nWORKLOAD SCORES",
        f"Everyday work : {show(scores['everyday_work'])}",
        f"Programming   : {show(scores['programming'])}",
        f"Multitasking  : {show(scores['multitasking'])}",
        f"GPU compute   : {show(scores['gpu_compute'])}",
        f"Overall score : {show(scores['overall'])}",
        "\nLATEST MEASUREMENTS",
        f"CPU single-thread: {m['cpu_single_events_per_second']} events/s",
        f"CPU multi-thread : {m['cpu_multi_events_per_second']} events/s",
        f"Memory latency   : {m['memory_latency_ns']} ns",
        f"Memory bandwidth : {m['memory_bandwidth_mib_s']} MiB/s",
        f"Disk sequential read : {m['disk_sequential_read_mib_s']} MiB/s",
        f"Disk sequential write: {m['disk_sequential_write_mib_s']} MiB/s",
        f"GPU compute (D3D11)  : {m['gpu_compute_gflops']} GFLOP/s",
        f"GPU readback (D3D11) : {m['gpu_readback_mib_s']} MiB/s",
        "\nNOTES",
        *[f"- {note}" for note in data["notes"]],
        "\nReference target thresholds:",
        *[f"- {key}: {value}" for key, value in data["targets"].items()],
    ]
    return "\n".join(lines)
