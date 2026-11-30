"""
network_discovery.py
Module for discovering active local network configuration and reachable devices.
"""

import socket
import subprocess
import platform
import ipaddress
import re
import time
import threading
import concurrent.futures
from backend.feature_modules.device_classifier import classify_device
from backend.database.db import get_device_registry_map, upsert_device_registry

# Concurrency limit for ping sweeps. Easily adjustable if network bandwidth allows.
MAX_CONCURRENT_PINGS = 48

_NET_INFO_TTL_SECONDS = 20.0
_net_info_lock = threading.Lock()
_net_info_cache = {"data": None, "timestamp": 0.0}

_HOSTNAME_CACHE_TTL = 300.0
_HOSTNAME_MISS_TTL = 60.0
_hostname_cache_lock = threading.Lock()
_hostname_cache = {}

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


def get_cached_network_info(ttl=_NET_INFO_TTL_SECONDS):
    """
    Returns cached local network configuration within the TTL window so frequent
    1-second polling requests do not spawn OS routing subprocesses every second.
    """
    now = time.monotonic()
    with _net_info_lock:
        if _net_info_cache["data"] is not None and (now - _net_info_cache["timestamp"]) < ttl:
            return dict(_net_info_cache["data"])

    info = get_local_network_info()
    with _net_info_lock:
        _net_info_cache["data"] = dict(info)
        _net_info_cache["timestamp"] = time.monotonic()
    return info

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

def _rdns_lookup(ip_str):
    try:
        hostname = socket.gethostbyaddr(ip_str)[0].split('.')[0]
        if hostname and hostname != ip_str:
            return hostname
    except Exception:
        pass
    return None


def _netbios_lookup(ip_str):
    if platform.system().lower() != "windows":
        return None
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
    return None


def resolve_hostname(ip_str):
    """
    Attempts to resolve an IP address via Reverse DNS and Windows NetBIOS concurrently,
    bounded by concurrent.futures.wait(..., timeout=0.8) so stalled lookups never block.
    """
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=2)
    try:
        f_rdns = executor.submit(_rdns_lookup, ip_str)
        futures = [f_rdns]
        f_nb = None
        if platform.system().lower() == "windows":
            f_nb = executor.submit(_netbios_lookup, ip_str)
            futures.append(f_nb)

        done, _ = concurrent.futures.wait(futures, timeout=0.8)
        if f_rdns in done:
            name = f_rdns.result()
            if name:
                return name
        if f_nb and f_nb in done:
            name = f_nb.result()
            if name:
                return name
    except Exception:
        pass
    finally:
        executor.shutdown(wait=False)

    return "Unknown"


# Common service & mobile wake ports (80 HTTP, 443 HTTPS, 445 SMB, 5353 mDNS, 62078 Apple iOS lockdown)
_TCP_WAKE_PORTS = (80, 443, 445, 5353, 62078)
# Connection refused (RST) still proves the target IP stack is alive and awake on the LAN
_TCP_ALIVE_ERRNOS = {0, 61, 111, 10061}


def _tcp_probe_host(ip_str, timeout=0.14):
    """Sends lightweight TCP SYN probes to wake sleeping Wi-Fi radios and detect ping-blocked hosts."""
    for port in _TCP_WAKE_PORTS:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        try:
            rc = sock.connect_ex((ip_str, port))
            if rc in _TCP_ALIVE_ERRNOS:
                return True
        except Exception:
            pass
        finally:
            try:
                sock.close()
            except Exception:
                pass
    return False


def discover_devices(timeout=0.25):
    """
    Identifies reachable devices within the authorized local network using
    Multi-Tier Reachability (Layer 3 ICMP + Layer 4 TCP SYN + Layer 2 ARP cache).
    """
    net_info = get_local_network_info()
    network_cidr = net_info["network_cidr"]
    local_ip = net_info.get("local_ip")

    discovered_devices = []
    try:
        network = ipaddress.ip_network(network_cidr, strict=False)
    except ValueError:
        return discovered_devices

    sys_platform = platform.system().lower()
    if sys_platform == "windows":
        param, timeout_param, timeout_val = "-n", "-w", str(max(1, int(timeout * 1000)))
    elif sys_platform == "darwin":
        param, timeout_param, timeout_val = "-c", "-t", str(timeout)
    else:
        param, timeout_param, timeout_val = "-c", "-W", str(timeout)

    icmp_responded = set()
    tcp_responded = set()
    probe_lock = threading.Lock()

    def multi_tier_sweep_host(ip_str):
        # Tier 1: Layer 3 ICMP Echo
        icmp_ok = False
        try:
            res = subprocess.run(
                ["ping", param, "1", timeout_param, timeout_val, ip_str],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=timeout + 1.0
            )
            icmp_ok = (res.returncode == 0)
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError, FileNotFoundError):
            pass

        if icmp_ok:
            with probe_lock:
                icmp_responded.add(ip_str)
            return

        # Tier 2: Layer 4 TCP SYN probe (wakes sleeping phones & triggers OS ARP resolution)
        if _tcp_probe_host(ip_str, timeout=0.14):
            with probe_lock:
                tcp_responded.add(ip_str)

    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_CONCURRENT_PINGS) as executor:
        list(executor.map(multi_tier_sweep_host, (str(ip) for ip in network.hosts())))

    # Tier 3: Layer 2 OS ARP table read (unblockable by host firewalls)
    arp_table = get_arp_table()
    by_mac, by_hostname = get_device_registry_map()

    valid_entries = []
    for ip_str, mac in arp_table.items():
        if mac == "ff:ff:ff:ff:ff:ff":
            continue
        try:
            ip_obj = ipaddress.ip_address(ip_str)
            if ip_obj in network and ip_obj != network.network_address and ip_obj != network.broadcast_address:
                valid_entries.append((ip_str, mac))
        except ValueError:
            continue

    now = time.monotonic()
    resolved_hostnames = {}
    needs_lookup = []

    with _hostname_cache_lock:
        for ip_str, mac in valid_entries:
            mac_lower = mac.lower()
            cache_key = (ip_str, mac_lower)
            cached = _hostname_cache.get(cache_key)
            if cached:
                cached_name, cached_ts = cached
                ttl = _HOSTNAME_CACHE_TTL if cached_name != "Unknown" else _HOSTNAME_MISS_TTL
                if (now - cached_ts) < ttl:
                    resolved_hostnames[cache_key] = cached_name
                    continue

            reg = by_mac.get(mac_lower)
            if reg and reg.get("last_hostname") and reg.get("last_hostname") != "Unknown":
                reg_host = reg["last_hostname"]
                _hostname_cache[cache_key] = (reg_host, now)
                resolved_hostnames[cache_key] = reg_host
                continue

            needs_lookup.append((ip_str, mac_lower))

    if needs_lookup:
        is_windows = (sys_platform == "windows")
        max_workers = min(32, max(1, len(needs_lookup) * (2 if is_windows else 1)))
        dns_executor = concurrent.futures.ThreadPoolExecutor(max_workers=max_workers)
        try:
            lookup_futures = {}
            all_futures = []
            for ip_str, mac_lower in needs_lookup:
                f_rdns = dns_executor.submit(_rdns_lookup, ip_str)
                f_nb = dns_executor.submit(_netbios_lookup, ip_str) if is_windows else None
                lookup_futures[(ip_str, mac_lower)] = (f_rdns, f_nb)
                all_futures.append(f_rdns)
                if f_nb:
                    all_futures.append(f_nb)

            done, _ = concurrent.futures.wait(all_futures, timeout=0.8)
            finish_ts = time.monotonic()

            with _hostname_cache_lock:
                for key, (f_rdns, f_nb) in lookup_futures.items():
                    name = None
                    if f_rdns in done:
                        try:
                            name = f_rdns.result()
                        except Exception:
                            name = None
                    if not name and f_nb and f_nb in done:
                        try:
                            name = f_nb.result()
                        except Exception:
                            name = None
                    final_name = name or "Unknown"
                    _hostname_cache[key] = (final_name, finish_ts)
                    resolved_hostnames[key] = final_name
        finally:
            dns_executor.shutdown(wait=False)

    pending_registry_upserts = []
    for ip_str, mac in valid_entries:
        mac_lower = mac.lower()
        resolved_name = resolved_hostnames.get((ip_str, mac_lower), "Unknown")
        reg = by_mac.get(mac_lower)

        if not reg and resolved_name != "Unknown" and resolved_name.lower() in by_hostname:
            inherited = by_hostname[resolved_name.lower()]
            pending_registry_upserts.append({
                "mac_address": mac,
                "custom_name": inherited.get("custom_name"),
                "device_type": inherited.get("device_type"),
                "is_trusted": bool(inherited.get("is_trusted")),
                "last_hostname": resolved_name
            })
            reg = inherited

        custom_name = reg.get("custom_name") if reg else None
        override_type = reg.get("device_type") if reg else None
        is_trusted = bool(reg.get("is_trusted")) if reg else False

        display_name = custom_name if custom_name else resolved_name
        meta = classify_device(mac, resolved_name, custom_name, override_type)

        # Priority reachability tag (no cross-layer averaging): ICMP -> TCP -> ARP
        if ip_str in icmp_responded or ip_str == local_ip:
            reachability_tier = "ICMP"
        elif ip_str in tcp_responded:
            reachability_tier = "TCP"
        else:
            reachability_tier = "ARP"

        discovered_devices.append({
            "ip_address": ip_str,
            "mac_address": mac,
            "hostname": display_name,
            "raw_hostname": resolved_name,
            "custom_name": custom_name,
            "device_type": meta["device_type"],
            "vendor": meta["vendor"],
            "is_randomized": meta["is_randomized"],
            "is_trusted": is_trusted,
            "status": "reachable",
            "reachability_tier": reachability_tier
        })

    for item in pending_registry_upserts:
        try:
            upsert_device_registry(**item)
        except Exception:
            pass

    return discovered_devices