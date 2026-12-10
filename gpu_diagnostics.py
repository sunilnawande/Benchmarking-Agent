"""Read-only GPU and graphics-stack detection for Linux/WSL benchmark agent."""
import glob
import os
import platform
import shutil
import subprocess


def _run(command, timeout=8):
    if not shutil.which(command[0]):
        return {"available": False, "reason": f"{command[0]} is not installed"}
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
        output = (result.stdout or result.stderr).strip()
        return {"available": result.returncode == 0, "returncode": result.returncode,
                "output": output[:5000]}
    except subprocess.TimeoutExpired:
        return {"available": False, "reason": "Timed out"}
    except OSError as exc:
        return {"available": False, "reason": str(exc)}


def _read_text(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return handle.read().strip()
    except OSError:
        return None


def detect_gpu():
    wsl = "microsoft" in platform.release().lower() or bool(os.environ.get("WSL_DISTRO_NAME"))
    gpu_devices = []
    for card in sorted(glob.glob("/sys/class/drm/card[0-9]*")):
        if card.rsplit("/", 1)[-1].count("-"):
            continue
        device_dir = os.path.join(card, "device")
        vendor = _read_text(os.path.join(device_dir, "vendor"))
        device = _read_text(os.path.join(device_dir, "device"))
        driver_link = os.path.join(device_dir, "driver")
        try:
            driver = os.path.basename(os.path.realpath(driver_link)) if os.path.islink(driver_link) else None
        except OSError:
            driver = None
        gpu_devices.append({"device_node": card, "vendor_id": vendor, "device_id": device, "kernel_driver": driver})

    lspci = _run(["lspci", "-nnk"])
    glx = _run(["glxinfo", "-B"])
    vulkan = _run(["vulkaninfo", "--summary"], timeout=12)
    opencl = _run(["clinfo"])
    nvidia = _run(["nvidia-smi"])
    render_nodes = sorted(glob.glob("/dev/dri/renderD*"))
    dxg_present = os.path.exists("/dev/dxg")

    if wsl:
        environment_note = "Running inside WSL2/Linux. Graphics results here may not represent native Windows GPU performance."
    else:
        environment_note = "Running on Linux; detected graphics stack is the local Linux environment."

    recommendations = []
    if glx.get("available"):
        recommendations.append("OpenGL renderer information is available; a glmark2 benchmark may be suitable if installed.")
    else:
        recommendations.append("OpenGL renderer details are not currently available. Check graphics driver and Mesa/OpenGL support.")
    if vulkan.get("available"):
        recommendations.append("Vulkan is available; a Vulkan benchmark such as vkmark may be suitable if installed.")
    else:
        recommendations.append("Vulkan is not confirmed. Do not run a Vulkan benchmark until vulkaninfo reports a working device.")
    if opencl.get("available"):
        recommendations.append("OpenCL is available; GPU compute testing may be possible, depending on the detected platform.")
    else:
        recommendations.append("OpenCL is not confirmed; no OpenCL GPU compute score can be produced yet.")
    if wsl and dxg_present:
        recommendations.append("/dev/dxg is present, indicating WSL GPU paravirtualization is exposed; verify the actual renderer before benchmarking.")
    elif wsl:
        recommendations.append("/dev/dxg was not found; WSL GPU acceleration is not confirmed in this environment.")

    return {
        "environment": "WSL2" if wsl else "Linux",
        "environment_note": environment_note,
        "kernel": platform.release(),
        "gpu_devices_sysfs": gpu_devices,
        "render_nodes": render_nodes,
        "wsl_dxg_device_present": dxg_present,
        "tools": {"lspci": lspci, "glxinfo": glx, "vulkaninfo": vulkan,
                  "clinfo": opencl, "nvidia_smi": nvidia},
        "benchmark_readiness": recommendations,
        "gpu_benchmark_status": "Use the native Windows Direct3D 11 GPU benchmark for compute and readback measurements."
    }


def format_gpu_report(data):
    lines = ["\nGPU AND GRAPHICS CAPABILITY CHECK", f"Environment: {data['environment']}",
             data["environment_note"], "", "GPU devices exposed through Linux sysfs:"]
    devices = data.get("gpu_devices_sysfs") or []
    if devices:
        for item in devices:
            lines.append(f"- {item.get('device_node')}: vendor={item.get('vendor_id')}, device={item.get('device_id')}, driver={item.get('kernel_driver')}")
    else:
        lines.append("- No GPU device was identified through /sys/class/drm.")
    lines.extend(["", "Graphics interfaces:"])
    for key, title in (("glxinfo", "OpenGL"), ("vulkaninfo", "Vulkan"), ("clinfo", "OpenCL"), ("nvidia_smi", "NVIDIA utility"), ("lspci", "PCI devices")):
        result = data["tools"][key]
        lines.append(f"- {title}: {'available' if result.get('available') else 'not confirmed'}")
        if result.get("output"):
            first_lines = result["output"].splitlines()[:8]
            lines.extend(["    " + line for line in first_lines])
        elif result.get("reason"):
            lines.append("    " + result["reason"])
    lines.extend(["", "Benchmark readiness:"])
    lines.extend(["- " + item for item in data["benchmark_readiness"]])
    lines.extend(["", data["gpu_benchmark_status"],
                  "This WSL2 Linux check only reads device and graphics-stack information."])
    return "\n".join(lines)
