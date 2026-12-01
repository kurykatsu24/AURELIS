"""
diagnostics.py
Module for performing network connectivity testing and diagnostics on target IP addresses.
"""
import subprocess
import platform
import re
import ipaddress
import socket
import time
from backend.feature_modules.network_discovery import get_arp_table

_DIAG_TCP_PORTS = (80, 443, 445, 5353, 62078, 22)
_TCP_ALIVE_ERRNOS = {0, 61, 111, 10061}


def _probe_tcp_single(ip_address, timeout=0.35):
    """Performs a single Layer 4 TCP SYN RTT probe across common service/wake ports."""
    for port in _DIAG_TCP_PORTS:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        t0 = time.perf_counter()
        try:
            rc = sock.connect_ex((ip_address, port))
            rtt_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            if rc in _TCP_ALIVE_ERRNOS:
                return max(0.2, rtt_ms)
        except Exception:
            pass
        finally:
            try:
                sock.close()
            except Exception:
                pass
    return None


def _probe_arp_single(ip_address):
    """Checks Layer 2 OS ARP table for an active local MAC binding."""
    t0 = time.perf_counter()
    arp_table = get_arp_table()
    mac = arp_table.get(ip_address)
    if mac and mac != "ff:ff:ff:ff:ff:ff":
        rtt_ms = round(max(0.5, (time.perf_counter() - t0) * 1000.0), 2)
        return rtt_ms, mac
    return None, None


def run_single_probe(ip_address, timeout=1.0):
    """
    Executes a single low-overhead connectivity probe for Continuous Live Ping streaming.
    Uses Layer 3 ICMP first, falling back to Layer 4 TCP and Layer 2 ARP if ICMP is filtered.
    """
    sys_platform = platform.system().lower()
    if sys_platform == "windows":
        cmd = ["ping", "-n", "1", "-w", str(int(timeout * 1000)), ip_address]
    elif sys_platform == "darwin":
        cmd = ["ping", "-c", "1", "-t", "1", ip_address]
    else:
        cmd = ["ping", "-c", "1", "-W", "1", ip_address]

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 0.8)
        out = proc.stdout or ""
        if proc.returncode == 0:
            rtt_match = re.search(r"time[=<]\s*([0-9.]+)\s*ms", out, re.IGNORECASE)
            if rtt_match:
                val = float(rtt_match.group(1))
                rtt_ms = 0.5 if ("time<" in rtt_match.group(0).lower() and val <= 1.0) else round(val, 2)
            else:
                rtt_ms = 1.0
            return {"reachable": True, "rtt_ms": rtt_ms, "probe_method": "ICMP"}
    except Exception:
        pass

    # Fallback Tier 2: Layer 4 TCP probe
    tcp_rtt = _probe_tcp_single(ip_address, timeout=0.35)
    if tcp_rtt is not None:
        return {"reachable": True, "rtt_ms": tcp_rtt, "probe_method": "TCP"}

    # Fallback Tier 3: Layer 2 ARP cache
    arp_rtt, _ = _probe_arp_single(ip_address)
    if arp_rtt is not None:
        return {"reachable": True, "rtt_ms": arp_rtt, "probe_method": "ARP"}

    return {"reachable": False, "rtt_ms": None, "probe_method": "NONE"}


def run_ping(ip_address, count=4):
    """
    Perform Multi-Tier connectivity testing on a selected IP address:
      1. Layer 3 ICMP Echo burst
      2. Layer 4 TCP SYN fallback (if ICMP is blocked by firewall or phone sleep)
      3. Layer 2 ARP table verification (local LAN fallback)
    """
    try:
        ipaddress.ip_address(ip_address)
    except ValueError:
        return {
            "target": ip_address,
            "status": "error",
            "probe_method": "NONE",
            "message": "Invalid IP address format.",
            "packets_sent": count,
            "packets_received": 0,
            "packet_loss_percent": 100.0,
            "min_latency_ms": 0.0,
            "avg_latency_ms": 0.0,
            "max_latency_ms": 0.0
        }

    sys_platform = platform.system().lower()
    if sys_platform == "windows":
        param, timeout_param, timeout_val = "-n", "-w", "1000"
    elif sys_platform == "darwin":
        param, timeout_param, timeout_val = "-c", "-t", "1"
    else:
        param, timeout_param, timeout_val = "-c", "-W", "1"

    command = ["ping", param, str(count), timeout_param, timeout_val, ip_address]
    process_timeout = count * 1.5

    output = ""
    try:
        output = subprocess.check_output(command, universal_newlines=True, stderr=subprocess.STDOUT, timeout=process_timeout)
    except subprocess.TimeoutExpired as e:
        output = str(e.output) if e.output else ""
    except subprocess.CalledProcessError as e:
        output = e.output or ""
    except Exception:
        output = ""

    packet_loss = 100.0
    received = 0
    min_lat, avg_lat, max_lat = 0.0, 0.0, 0.0

    loss_match = re.search(r"(\d+(?:\.\d+)?)%\s*(?:packet\s*)?loss", output, re.IGNORECASE)
    if loss_match:
        packet_loss = float(loss_match.group(1))
        received = int(round(count * (1.0 - (packet_loss / 100.0))))

    win_rtt = re.search(r"Minimum\s*=\s*([0-9.]+)\s*ms.*?Maximum\s*=\s*([0-9.]+)\s*ms.*?Average\s*=\s*([0-9.]+)\s*ms", output, re.IGNORECASE | re.DOTALL)
    unix_rtt = re.search(r"(?:round-trip|rtt)\s+min/avg/max/(?:mdev|stddev)\s*=\s*([0-9.]+)/([0-9.]+)/([0-9.]+)", output, re.IGNORECASE)

    if win_rtt:
        min_lat = float(win_rtt.group(1))
        max_lat = float(win_rtt.group(2))
        avg_lat = float(win_rtt.group(3))
    elif unix_rtt:
        min_lat = float(unix_rtt.group(1))
        avg_lat = float(unix_rtt.group(2))
        max_lat = float(unix_rtt.group(3))

    if received > 0:
        return {
            "target": ip_address,
            "status": "reachable",
            "probe_method": "ICMP",
            "message": "Reachable via Layer 3 ICMP Echo",
            "packets_sent": count,
            "packets_received": received,
            "packet_loss_percent": round(packet_loss, 1),
            "min_latency_ms": round(min_lat, 1),
            "avg_latency_ms": round(avg_lat, 1),
            "max_latency_ms": round(max_lat, 1)
        }

    # Tier 2 Fallback: Layer 4 TCP SYN probes
    tcp_samples = []
    for _ in range(count):
        sample = _probe_tcp_single(ip_address, timeout=0.35)
        if sample is not None:
            tcp_samples.append(sample)

    if tcp_samples:
        tcp_recv = len(tcp_samples)
        tcp_loss = round(((count - tcp_recv) / count) * 100.0, 1)
        return {
            "target": ip_address,
            "status": "reachable",
            "probe_method": "TCP",
            "message": "Reachable via Layer 4 TCP probe (ICMP filtered)",
            "packets_sent": count,
            "packets_received": tcp_recv,
            "packet_loss_percent": tcp_loss,
            "min_latency_ms": round(min(tcp_samples), 1),
            "avg_latency_ms": round(sum(tcp_samples) / tcp_recv, 1),
            "max_latency_ms": round(max(tcp_samples), 1)
        }

    # Tier 3 Fallback: Layer 2 ARP table check
    arp_rtt, arp_mac = _probe_arp_single(ip_address)
    if arp_rtt is not None:
        return {
            "target": ip_address,
            "status": "reachable",
            "probe_method": "ARP",
            "message": f"Reachable via Layer 2 ARP ({arp_mac})",
            "packets_sent": count,
            "packets_received": count,
            "packet_loss_percent": 0.0,
            "min_latency_ms": round(arp_rtt, 1),
            "avg_latency_ms": round(arp_rtt, 1),
            "max_latency_ms": round(arp_rtt, 1)
        }

    return {
        "target": ip_address,
        "status": "unreachable",
        "probe_method": "NONE",
        "message": "Unreachable across Layer 2 ARP, Layer 3 ICMP, and Layer 4 TCP.",
        "packets_sent": count,
        "packets_received": 0,
        "packet_loss_percent": 100.0,
        "min_latency_ms": 0.0,
        "avg_latency_ms": 0.0,
        "max_latency_ms": 0.0
    }

    # 2. OS-specific ping parameters to prevent hanging on macOS/Linux
    sys_platform = platform.system().lower()
    if sys_platform == "windows":
        param, timeout_param, timeout_val = "-n", "-w", "1000"
    elif sys_platform == "darwin": # macOS
        param, timeout_param, timeout_val = "-c", "-t", "1"
    else: # Linux
        param, timeout_param, timeout_val = "-c", "-W", "1"

    command = ["ping", param, str(count), timeout_param, timeout_val, ip_address]
    process_timeout = count * 1.5  # Python-level failsafe timeout

    try:
        output = subprocess.check_output(command, universal_newlines=True, stderr=subprocess.STDOUT, timeout=process_timeout)
    except subprocess.TimeoutExpired as e:
        output = str(e.output) if e.output else ""
    except subprocess.CalledProcessError as e:
        output = e.output
    except Exception as e:
        return {
            "target": ip_address,
            "status": "unreachable",
            "message": f"Execution failed: {str(e)}",
            "packets_sent": count,
            "packets_received": 0,
            "packet_loss_percent": 100.0,
            "min_latency_ms": 0.0,
            "avg_latency_ms": 0.0,
            "max_latency_ms": 0.0
        }

    packet_loss = 100.0
    received = 0
    min_lat, avg_lat, max_lat = 0.0, 0.0, 0.0

    # Parse packet loss percentage
    loss_match = re.search(r"(\d+(?:\.\d+)?)%\s*(?:packet\s*)?loss", output, re.IGNORECASE)
    if loss_match:
        packet_loss = float(loss_match.group(1))
        received = int(count * (1.0 - (packet_loss / 100.0)))

    # Parse RTT latency stats across operating systems
    win_rtt = re.search(r"Minimum\s*=\s*([0-9.]+)\s*ms.*?Maximum\s*=\s*([0-9.]+)\s*ms.*?Average\s*=\s*([0-9.]+)\s*ms", output, re.IGNORECASE | re.DOTALL)
    unix_rtt = re.search(r"(?:round-trip|rtt)\s+min/avg/max/(?:mdev|stddev)\s*=\s*([0-9.]+)/([0-9.]+)/([0-9.]+)", output, re.IGNORECASE)

    if win_rtt:
        min_lat = float(win_rtt.group(1))
        max_lat = float(win_rtt.group(2))
        avg_lat = float(win_rtt.group(3))
    elif unix_rtt:
        min_lat = float(unix_rtt.group(1))
        avg_lat = float(unix_rtt.group(2))
        max_lat = float(unix_rtt.group(3))

    status = "reachable" if received > 0 else "unreachable"

    return {
        "target": ip_address,
        "status": status,
        "message": "Success" if status == "reachable" else "Device unreachable or request timed out.",
        "packets_sent": count,
        "packets_received": received,
        "packet_loss_percent": packet_loss,
        "min_latency_ms": min_lat,
        "avg_latency_ms": avg_lat,
        "max_latency_ms": max_lat
    }

def run_traceroute(target, max_hops=15):
    """
    Executes a cross-platform hop-by-hop traceroute against an IPv4 address or domain.
    Uses numeric output (-d on Windows, -n on Unix) for fast, responsive execution.
    """
    target = (target or "").strip()
    max_hops = max(1, min(int(max_hops), 30))

    # Validate IPv4 address or safe hostname format
    is_valid_target = False
    try:
        ipaddress.ip_address(target)
        is_valid_target = True
    except ValueError:
        if re.match(r"^(?=.{1,253}$)(?!-)[A-Za-z0-9-]{1,63}(?<!-)(\.[A-Za-z0-9-]{1,63})+$", target):
            is_valid_target = True

    if not is_valid_target:
        return {
            "target": target,
            "resolved_ip": None,
            "hops": [],
            "hop_count": 0,
            "reached": False,
            "error": "Invalid IPv4 address or domain name."
        }

    sys_platform = platform.system().lower()
    if sys_platform == "windows":
        command = ["tracert", "-d", "-h", str(max_hops), "-w", "750", target]
    else:
        command = ["traceroute", "-n", "-m", str(max_hops), "-w", "1", target]

    try:
        proc = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=25
        )
        output = proc.stdout or proc.stderr or ""
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout.decode("utf-8", errors="ignore") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
    except Exception as exc:
        return {
            "target": target,
            "resolved_ip": None,
            "hops": [],
            "hop_count": 0,
            "reached": False,
            "error": f"Traceroute execution failed: {str(exc)}"
        }

    # Extract resolved destination IP from header if present
    header_ip_match = re.search(r"Tracing route to .*?\[(\d+\.\d+\.\d+\.\d+)\]|traceroute to .*?\((\d+\.\d+\.\d+\.\d+)\)", output, re.IGNORECASE)
    resolved_ip = (header_ip_match.group(1) or header_ip_match.group(2)) if header_ip_match else target

    hops = []
    reached = False

    for line in output.splitlines():
        hop_match = re.match(r"^\s*(\d+)\s+(.*)$", line)
        if not hop_match:
            continue

        hop_num = int(hop_match.group(1))
        rest = hop_match.group(2).strip()

        # Extract all RTT millisecond samples (converting '<1 ms' to 0.5 ms)
        raw_rtts = re.findall(r"(<\s*1|\d+(?:\.\d+)?)\s*ms", rest, re.IGNORECASE)
        rtts = [0.5 if "<" in val else float(val) for val in raw_rtts]
        avg_rtt = round(sum(rtts) / len(rtts), 1) if rtts else None

        ip_match = re.search(r"(\d+\.\d+\.\d+\.\d+)", rest)
        if ip_match:
            hop_ip = ip_match.group(1)
            try:
                ip_obj = ipaddress.ip_address(hop_ip)
                is_private = ip_obj.is_private
            except ValueError:
                is_private = False

            if hop_ip == resolved_ip or hop_ip == target:
                reached = True
                zone = "Destination"
            elif hop_num == 1 and is_private:
                zone = "Local Gateway"
            elif is_private:
                zone = "Private / ISP Core"
            else:
                zone = "Public WAN"

            hops.append({
                "hop": hop_num,
                "ip_address": hop_ip,
                "avg_rtt_ms": avg_rtt,
                "rtts": rtts,
                "zone": zone,
                "status": "ok"
            })
        elif "*" in rest or "timed out" in rest.lower():
            hops.append({
                "hop": hop_num,
                "ip_address": "* * *",
                "avg_rtt_ms": None,
                "rtts": [],
                "zone": "ICMP Filtered / Timeout",
                "status": "timeout"
            })

    return {
        "target": target,
        "resolved_ip": resolved_ip,
        "hops": hops,
        "hop_count": len(hops),
        "reached": reached
    }