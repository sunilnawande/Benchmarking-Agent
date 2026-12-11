
import json
import shutil
import subprocess
from urllib.parse import quote_plus


MEMORY_TYPES = {
    20: "DDR",
    21: "DDR2",
    22: "DDR2 FB-DIMM",
    24: "DDR3",
    26: "DDR4",
    27: "LPDDR",
    28: "LPDDR2",
    29: "LPDDR3",
    30: "LPDDR4",
    34: "DDR5",
    35: "LPDDR5",
}

FORM_FACTORS = {
    8: "DIMM",
    12: "SO-DIMM",
    21: "BGA",
    22: "FBGA",
}


def clean(value):
    if value is None:
        return None

    value = str(value).strip()

    if value.lower() in {
        "", "unknown", "not specified",
        "to be filled by o.e.m."
    }:
        return None

    return value


def positive(value):
    try:
        number = int(value)
        return number if number > 0 else None
    except (TypeError, ValueError):
        return None


def detect_ram_info():

    powershell = (
        shutil.which("powershell.exe")
        or shutil.which("powershell")
    )

    if not powershell:
        return {
            "status": "unavailable",
            "reason": "Windows PowerShell not found"
        }

    script = """
    $ErrorActionPreference = 'Stop'

    $modules = @(
        Get-CimInstance Win32_PhysicalMemory |
        Select-Object Manufacturer, PartNumber,
        Capacity, Speed, ConfiguredClockSpeed,
        SMBIOSMemoryType, FormFactor,
        ConfiguredVoltage, DataWidth, TotalWidth,
        BankLabel, DeviceLocator
    )

    $arrays = @(
        Get-CimInstance Win32_PhysicalMemoryArray |
        Where-Object { $_.Use -eq 3 }
    )

    [PSCustomObject]@{
        Modules = $modules
        MemoryDevices = (
            $arrays |
            Measure-Object MemoryDevices -Sum
        ).Sum
    } | ConvertTo-Json -Depth 5 -Compress
    """

    try:
        result = subprocess.run(
            [
                powershell,
                "-NoLogo",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                script
            ],
            capture_output=True,
            text=True,
            timeout=20,
            check=True
        )

        data = json.loads(result.stdout.strip())

        modules = []

        for ram in data.get("Modules") or []:

            manufacturer = clean(ram.get("Manufacturer"))
            part_number = clean(ram.get("PartNumber"))

            capacity = positive(ram.get("Capacity"))
            voltage = positive(ram.get("ConfiguredVoltage"))
            data_width = positive(ram.get("DataWidth"))
            total_width = positive(ram.get("TotalWidth"))

            datasheet_search = None

            if part_number:
                query = quote_plus(
                    f"{manufacturer or ''} "
                    f"{part_number} datasheet"
                )
                datasheet_search = (
                    f"https://www.google.com/search?q={query}"
                )

            ecc = "Unknown"

            if data_width and total_width:
                if total_width > data_width:
                    ecc = "Extra check bits reported"
                elif total_width == data_width:
                    ecc = "No extra check bits reported"

            modules.append({
                "manufacturer": manufacturer,
                "part_number": part_number,
                "capacity_gb": (
                    round(capacity / (1024 ** 3), 2)
                    if capacity else None
                ),
                "memory_type": MEMORY_TYPES.get(
                    ram.get("SMBIOSMemoryType"),
                    "Unknown"
                ),
                "rated_speed": positive(
                    ram.get("Speed")
                ),
                "configured_speed": positive(
                    ram.get("ConfiguredClockSpeed")
                ),
                "form_factor": FORM_FACTORS.get(
                    ram.get("FormFactor"),
                    "Unknown"
                ),
                "voltage_v": (
                    voltage / 1000 if voltage else None
                ),
                "data_width_bits": data_width,
                "total_width_bits": total_width,
                "ecc_indicator": ecc,
                "bank_locator": clean(
                    ram.get("BankLabel")
                ),
                "device_locator": clean(
                    ram.get("DeviceLocator")
                ),
                "datasheet_search_url": datasheet_search,
                "datasheet_verified": False
            })

        total_slots = positive(data.get("MemoryDevices"))

        capacities = [
            m["capacity_gb"] for m in modules
        ]

        return {
            "status": "success" if modules else "unavailable",
            "source": "Windows CIM / SMBIOS",
            "total_ram_gb": (
                sum(capacities)
                if capacities and all(
                    c is not None for c in capacities
                )
                else None
            ),
            "installed_modules": len(modules),
            "reported_memory_slots": total_slots,
            "reported_unused_slots": (
                total_slots - len(modules)
                if total_slots is not None
                and total_slots >= len(modules)
                else None
            ),
            "modules": modules
        }

    except (
        subprocess.SubprocessError,
        OSError,
        ValueError,
        TypeError
    ) as error:

        return {
            "status": "error",
            "reason": str(error)
        }


def show_ram_info():

    info = detect_ram_info()

    print("\n========== RAM DATASHEET ==========\n")
    print(json.dumps(info, indent=4))

    return info


if __name__ == "__main__":
    show_ram_info()

