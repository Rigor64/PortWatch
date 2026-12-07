"""Informazioni fisse sul computer: modello, sistema operativo, processore e memoria.

Si leggono una sola volta, senza comandi esterni: registro su Windows, file di sistema su Linux.
"""

import functools
import platform
import re
from pathlib import Path

import psutil

from .system import IS_LINUX, IS_WIN

# segnaposto lasciati dai produttori nei dati del firmware, soprattutto sui PC assemblati
_PLACEHOLDER = re.compile(
    r"(?i)^(to be filled.*|system (product name|manufacturer|version)|default string|"
    r"not (applicable|specified)|none|o\.?e\.?m\.?|x\.x|0+|123456789)$")

_VENDORS = {
    "lenovo": "Lenovo", "asustek": "ASUS", "asus": "ASUS", "dell": "Dell", "hewlett": "HP",
    "hp": "HP", "micro-star": "MSI", "msi": "MSI", "gigabyte": "Gigabyte", "acer": "Acer",
    "microsoft": "Microsoft", "apple": "Apple", "samsung": "Samsung", "toshiba": "Toshiba",
    "dynabook": "Dynabook", "fujitsu": "Fujitsu", "huawei": "Huawei", "xiaomi": "Xiaomi",
}
_COMPANY_SUFFIX = re.compile(
    r"(?i)[\s,]+(inc|corp|corporation|co|ltd|limited|gmbh|computer|technology|international)\b.*$")


def _clean(value):
    value = " ".join(str(value or "").split())
    return "" if _PLACEHOLDER.match(value) else value


def _vendor(name):
    low = name.lower()
    for key, short in _VENDORS.items():
        if low.startswith(key):
            return short
    return _COMPANY_SUFFIX.sub("", name)


def _model(vendor, product, version="", family="", board_vendor="", board_product=""):
    vendor, product, version, family = map(_clean, (vendor, product, version, family))
    # Lenovo mette nel prodotto il tipo macchina (82RF); il nome commerciale è nella versione
    if vendor.lower().startswith("lenovo") and (version or family):
        product = version or family
    if not product:  # PC assemblato: resta la scheda madre
        vendor, product = _clean(board_vendor), _clean(board_product)
    vendor = _vendor(vendor)
    if product.lower().startswith(vendor.lower()):
        return product
    return f"{vendor} {product}".strip()


def _cpu_name(name):
    name = re.sub(r"\((R|TM|tm)\)", "", name or "")
    name = re.sub(r"\s+CPU\s*@.*$|\s+@\s*[\d.]+\s*GHz$", "", name)
    return " ".join(name.split())


# ------------------------------------------------------------------- Windows

def _registry(path):
    import winreg

    out = {}
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
            for i in range(winreg.QueryInfoKey(key)[1]):
                name, value, _ = winreg.EnumValue(key, i)
                out[name] = value
    except OSError:
        pass
    return out


def _windows():
    bios = _registry(r"HARDWARE\DESCRIPTION\System\BIOS")
    nt = _registry(r"SOFTWARE\Microsoft\Windows NT\CurrentVersion")
    cpu = _registry(r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
    name = nt.get("ProductName") or "Windows"
    build = int(nt.get("CurrentBuild") or 0)
    if build >= 22000:  # ProductName dice ancora "Windows 10" anche su Windows 11
        name = name.replace("Windows 10", "Windows 11")
    release = nt.get("DisplayVersion") or nt.get("ReleaseId") or ""
    detail = f"build {build}.{nt['UBR']}" if build and "UBR" in nt else (f"build {build}" if build else "")
    return {
        "model": _model(bios.get("SystemManufacturer"), bios.get("SystemProductName"),
                        bios.get("SystemVersion"), bios.get("SystemFamily"),
                        bios.get("BaseBoardManufacturer"), bios.get("BaseBoardProduct")),
        "os": f"{name} {release}".strip(),
        "os_detail": detail,
        "cpu": _cpu_name(cpu.get("ProcessorNameString")),
    }


# --------------------------------------------------------------------- Linux

def _read(path):
    try:
        return Path(path).read_text(errors="replace").strip()
    except OSError:
        return ""


def _linux():
    dmi = {name: _read(f"/sys/class/dmi/id/{name}") for name in (
        "sys_vendor", "product_name", "product_version", "product_family", "board_vendor", "board_name")}
    try:
        name = platform.freedesktop_os_release().get("PRETTY_NAME", "Linux")
    except OSError:
        name = "Linux"
    kernel = platform.release()
    if "microsoft" in kernel.lower():
        name += " (WSL)"
    cpu = re.search(r"^model name\s*:\s*(.+)$", _read("/proc/cpuinfo"), re.MULTILINE)
    return {
        "model": _model(dmi["sys_vendor"], dmi["product_name"], dmi["product_version"],
                        dmi["product_family"], dmi["board_vendor"], dmi["board_name"]),
        "os": name,
        "os_detail": f"kernel {kernel}",
        "cpu": _cpu_name(cpu.group(1) if cpu else platform.processor()),
    }


@functools.cache
def info():
    """Dati che non cambiano mentre PortWatch è in esecuzione."""
    if IS_WIN:
        found = _windows()
    elif IS_LINUX:
        found = _linux()
    else:
        found = {"model": "", "os": f"{platform.system()} {platform.release()}", "os_detail": "",
                 "cpu": _cpu_name(platform.processor())}
    return {
        **found,
        "arch": platform.machine(),
        "cores": psutil.cpu_count(logical=False),
        "threads": psutil.cpu_count(logical=True),
        "memory": psutil.virtual_memory().total,
        "boot": psutil.boot_time(),
    }
