"""
port_scanner.py
Multi-threaded TCP Port & Service Scanner + ARP Conflict Detector for AURELIS.
"""

import platform
import re
import socket
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

# Port -> (Service Name, Risk Level, Security Note)
COMMON_PORTS = {
    21: ("FTP", "high", "Unencrypted file transfer; credentials travel in plaintext."),
    22: ("SSH", "low", "Encrypted remote shell; ensure key-based auth or strong passwords."),
    23: ("Telnet", "high", "Legacy plaintext remote terminal; disable immediately."),
    25: ("SMTP", "medium", "Mail transfer service; verify relay restrictions."),
    53: ("DNS", "low", "Local Domain Name System resolver."),
    80: ("HTTP", "medium", "Unencrypted web interface; prefer HTTPS where supported."),
    110: ("POP3", "high", "Unencrypted email retrieval protocol."),
    135: ("MS-RPC", "medium", "Windows Remote Procedure Call endpoint."),
    139: ("NetBIOS", "medium", "Legacy Windows session/file sharing service."),
    443: ("HTTPS", "low", "Encrypted TLS web interface."),
    445: ("SMB", "high", "Windows file sharing; restrict access on untrusted LANs."),
    554: ("RTSP", "medium", "Media / IP camera streaming port."),
    3306: ("MySQL", "high", "Database service exposed to the local network."),
    3389: ("RDP", "high", "Remote Desktop Protocol; restrict to trusted hosts."),
    5000: ("HTTP-Dev / UPnP", "low", "Local web service or Universal Plug and Play."),
    8080: ("HTTP-Proxy / Admin", "medium", "Alternate web management interface."),
    8443: ("HTTPS-Alt", "low", "Alternate encrypted web management interface."),
}


def _grab_banner(sock: socket.socket, port: int) -> str:
    """Attempts a lightweight non-intrusive banner read on an open TCP socket."""
    try:
        sock.settimeout(0.3)
        if port in (80, 8080, 5000):
            sock.sendall(b"HEAD / HTTP/1.0\r\n\r\n")
        raw = sock.recv(96)
        text = raw.decode("utf-8", errors="ignore").strip()
        first_line = text.splitlines()[0] if text else ""
        return re.sub(r"[^\x20-\x7E]", "", first_line)[:60]
    except Exception:
        return ""


def _probe_port(ip_address: str, port: int, timeout: float) -> dict | None:
    """Probes a single TCP port and returns metadata if open."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            if sock.connect_ex((ip_address, port)) == 0:
                service, risk, note = COMMON_PORTS.get(
                    port, (f"TCP-{port}", "low", "Unlisted open TCP service.")
                )
                banner = _grab_banner(sock, port)
                return {
                    "port": port,
                    "protocol": "TCP",
                    "service": service,
                    "risk": risk,
                    "note": note,
                    "banner": banner or "Active listener",
                }
    except Exception:
        pass
    return None


def scan_host_ports(ip_address: str, mode: str = "common") -> dict:
    """
    Scans a single host across common service ports or ports 1-1024.
    """
    start_time = time.time()
    if mode == "extended":
        target_ports = list(range(1, 1025))
        timeout = 0.22
        workers = 100
    else:
        target_ports = sorted(COMMON_PORTS.keys())
        timeout = 0.42
        workers = 20

    open_ports = []
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(_probe_port, ip_address, port, timeout): port
            for port in target_ports
        }
        for future in as_completed(futures):
            result = future.result()
            if result:
                open_ports.append(result)

    open_ports.sort(key=lambda item: item["port"])
    elapsed_ms = round((time.time() - start_time) * 1000, 1)

    high_risk = sum(1 for p in open_ports if p["risk"] == "high")
    med_risk = sum(1 for p in open_ports if p["risk"] == "medium")

    return {
        "ip_address": ip_address,
        "mode": mode,
        "scanned_count": len(target_ports),
        "open_count": len(open_ports),
        "high_risk_count": high_risk,
        "medium_risk_count": med_risk,
        "scan_duration_ms": elapsed_ms,
        "open_ports": open_ports,
    }


def audit_network_ports(gateway_ip: str | None, reachable_ips: list[str], max_hosts: int = 8) -> list[dict]:
    """
    Fast security sweep across the gateway and reachable LAN hosts on high-impact ports.
    """
    audit_ports = [21, 22, 23, 80, 443, 445, 3389, 8080]
    targets = []
    if gateway_ip:
        targets.append(gateway_ip)
    for ip in reachable_ips:
        if ip not in targets:
            targets.append(ip)
    targets = targets[:max_hosts]

    findings = []
    with ThreadPoolExecutor(max_workers=24) as executor:
        future_map = {
            executor.submit(_probe_port, ip, port, 0.3): (ip, port)
            for ip in targets
            for port in audit_ports
        }
        for future in as_completed(future_map):
            res = future.result()
            if res and res["risk"] in ("high", "medium"):
                ip, _ = future_map[future]
                res["ip_address"] = ip
                res["is_gateway"] = (ip == gateway_ip)
                findings.append(res)

    findings.sort(key=lambda x: (0 if x["risk"] == "high" else 1, x["ip_address"], x["port"]))
    return findings


def detect_arp_spoofing() -> list[dict]:
    """
    Inspects the local ARP cache for duplicate-IP / multi-MAC conflicts (MITM indicator).
    """
    ip_to_macs: dict[str, set[str]] = {}
    try:
        res = subprocess.run(["arp", "-a"], capture_output=True, text=True, timeout=3)
        for line in res.stdout.splitlines():
            match = re.search(
                r"(\d+\.\d+\.\d+\.\d+)\s+([0-9a-fA-F]{2}(?:[:-][0-9a-fA-F]{2}){5})",
                line,
            )
            if not match:
                continue
            ip = match.group(1)
            mac = match.group(2).lower().replace("-", ":")
            # Ignore broadcast and IPv4 multicast MACs
            if mac == "ff:ff:ff:ff:ff:ff" or mac.startswith("01:00:5e"):
                continue
            ip_to_macs.setdefault(ip, set()).add(mac)
    except Exception:
        return []

    conflicts = []
    for ip, macs in ip_to_macs.items():
        if len(macs) > 1:
            conflicts.append({"ip_address": ip, "mac_addresses": sorted(macs)})
    return conflicts