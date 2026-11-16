"""
network_discovery.py
Module for discovering active local network configuration and reachable devices.
"""

import socket
import subprocess
import platform
import ipaddress
import re
import concurrent.futures
import subprocess
import platform
import re
from backend.feature_modules.device_classifier import classify_device
from backend.database.db import get_device_registry_map, upsert_device_registry

# Concurrency limit for ping sweeps. Easily adjustable if network bandwidth allows.
MAX_CONCURRENT_PINGS = 16

def get_default_gateway_ip():
    """Extracts the exact OS default gateway IPv4 address from the routing table."""
    sys_platform = platform.system().lower()
    try:
        if sys_platform == "windows":
            res = subprocess.run(["route", "print", "0.0.0.0"], capture_output=True, text=True, timeout=3)
            for line in res.stdout.splitlines():
                parts = line.split()
                if len(parts) >= 4 and parts[0] == "0.0.0.0" and parts[1] == "0.0.0.0":
                    if re.match(r"^\d+\.\d+\.\d+\.\d+$", parts[2]):
                        return parts[2]
        elif sys_platform == "darwin":
            res = subprocess.run(["route", "-n", "get", "default"], capture_output=True, text=True, timeout=3)
            match = re.search(r"gateway:\s*(\d+\.\d+\.\d+\.\d+)", res.stdout)
            if match:
                return match.group(1)
        else:
            res = subprocess.run(["ip", "route", "show", "default"], capture_output=True, text=True, timeout=3)
            match = re.search(r"default via (\d+\.\d+\.\d+\.\d+)", res.stdout)
            if match:
                return match.group(1)
    except Exception:
        pass
    return None


def get_local_network_info():
    """
    Detects the active local IP address, default gateway IP, and local network CIDR.
    """
    local_ip = "127.0.0.1"
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            local_ip = s.getsockname()[0]
    except Exception:
        try:
            local_ip = socket.gethostbyname(socket.gethostname())
        except Exception:
            pass

    try:
        interface_ip = ipaddress.ip_interface(f"{local_ip}/24")
        network_cidr = str(interface_ip.network)
    except Exception:
        network_cidr = "192.168.1.0/24"

    gateway_ip = get_default_gateway_ip()
    if not gateway_ip and network_cidr != "192.168.1.0/24":
        gateway_ip = network_cidr.split('/')[0].rsplit('.', 1)[0] + '.1'

    return {
        "local_ip": local_ip,
        "network_cidr": network_cidr,
        "gateway_ip": gateway_ip
    }

def get_arp_table():
    """
    Retrieves the OS ARP table cache to map IPs to MAC addresses.
    Robust against both Windows tabular format and macOS parenthetical format.
    """
    arp_entries = {}
    try:
        result = subprocess.run(
            ["arp", "-a"], 
            capture_output=True, 
            text=True, 
            timeout=5,
            check=True
        )
        
        # This regex universally catches IPs (with or without parentheses) and MACs (with hyphens or colons)
        for line in result.stdout.splitlines():
            match = re.search(r"\(?(\d+\.\d+\.\d+\.\d+)\)?\s+(?:at\s+)?([0-9a-fA-F]{2}[:-][0-9a-fA-F]{2}[:-][0-9a-fA-F]{2}[:-][0-9a-fA-F]{2}[:-][0-9a-fA-F]{2}[:-][0-9a-fA-F]{2})", line)
            if match:
                ip = match.group(1)
                mac = match.group(2).lower().replace("-", ":")
                arp_entries[ip] = mac
                
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError, FileNotFoundError):
        pass
        
    return arp_entries

def resolve_hostname(ip_str):
    """
    Attempts to resolve an IP address via Reverse DNS, falling back to NetBIOS on Windows.
    """
    old_timeout = socket.getdefaulttimeout()
    try:
        socket.setdefaulttimeout(0.5)
        hostname = socket.gethostbyaddr(ip_str)[0].split('.')[0]
        if hostname and hostname != ip_str:
            return hostname
    except Exception:
        pass
    finally:
        socket.setdefaulttimeout(old_timeout)

    # Fallback: Fast NetBIOS name query on Windows
    if platform.system().lower() == "windows":
        try:
            res = subprocess.run(
                ["nbtstat", "-A", ip_str],
                capture_output=True, text=True, timeout=0.6
            )
            for line in res.stdout.splitlines():
                if "<00>" in line and "UNIQUE" in line:
                    nb_name = line.split()[0].strip()
                    if nb_name and nb_name != ip_str:
                        return nb_name
        except Exception:
            pass

    return "Unknown"

def discover_devices(timeout=1):
    """
    Identifies reachable devices within the authorized local network.
    """
    net_info = get_local_network_info()
    network_cidr = net_info["network_cidr"]
    
    discovered_devices = []
    try:
        network = ipaddress.ip_network(network_cidr, strict=False)
    except ValueError:
        return discovered_devices

    # OS-specific ping parameters
    sys_platform = platform.system().lower()
    
    if sys_platform == "windows":
        param, timeout_param, timeout_val = "-n", "-w", str(int(timeout * 1000))
    elif sys_platform == "darwin": # macOS
        param, timeout_param, timeout_val = "-c", "-t", str(timeout)
    else: # Linux
        param, timeout_param, timeout_val = "-c", "-W", str(timeout)

    def ping_host(ip_str):
        try:
            subprocess.run(
                ["ping", param, "1", timeout_param, timeout_val, ip_str],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=timeout + 1.0 
            )
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError, FileNotFoundError):
            pass

    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_CONCURRENT_PINGS) as executor:
        executor.map(ping_host, (str(ip) for ip in network.hosts()))

    arp_table = get_arp_table()
    discovered_devices = []

    by_mac, by_hostname = get_device_registry_map()

    def process_device(ip_mac_tuple):
        """Helper to resolve hostnames, apply user registry aliases, and classify devices."""
        ip_str, mac = ip_mac_tuple
        try:
            ip_obj = ipaddress.ip_address(ip_str)
            if ip_obj in network and ip_obj != network.network_address and ip_obj != network.broadcast_address:
                resolved_name = resolve_hostname(ip_str)
                reg = by_mac.get(mac.lower())

                # Randomized MAC hostname carry-over if device re-randomized its MAC
                if not reg and resolved_name != "Unknown" and resolved_name.lower() in by_hostname:
                    inherited = by_hostname[resolved_name.lower()]
                    upsert_device_registry(
                        mac_address=mac,
                        custom_name=inherited.get("custom_name"),
                        device_type=inherited.get("device_type"),
                        is_trusted=bool(inherited.get("is_trusted")),
                        last_hostname=resolved_name
                    )
                    reg = inherited

                custom_name = reg.get("custom_name") if reg else None
                override_type = reg.get("device_type") if reg else None
                is_trusted = bool(reg.get("is_trusted")) if reg else False

                display_name = custom_name if custom_name else resolved_name
                meta = classify_device(mac, resolved_name, custom_name, override_type)

                return {
                    "ip_address": ip_str,
                    "mac_address": mac,
                    "hostname": display_name,
                    "raw_hostname": resolved_name,
                    "custom_name": custom_name,
                    "device_type": meta["device_type"],
                    "vendor": meta["vendor"],
                    "is_randomized": meta["is_randomized"],
                    "is_trusted": is_trusted,
                    "status": "reachable"
                }
        except ValueError:
            pass
        return None

    # Execute Reverse DNS lookups concurrently to prevent the daemon from freezing
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_CONCURRENT_PINGS) as executor:
        results = executor.map(process_device, arp_table.items())
        
    for device in results:
        if device: # If the device was successfully parsed and belongs to the subnet
            discovered_devices.append(device)

    return discovered_devices