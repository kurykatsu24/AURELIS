"""
diagnostics.py
Module for performing network connectivity testing and diagnostics on target IP addresses.
"""

import subprocess
import platform
import re
import ipaddress

def run_ping(ip_address, count=4):
    """
    Perform connectivity testing on a selected IP address with a configurable count.
    Calculates average latency, maximum latency, and packet loss.
    Handles invalid IP addresses and unreachable devices properly.
    Returns results in a consistent dictionary format.
    """
    # 1. Validate IP address format
    try:
        ipaddress.ip_address(ip_address)
    except ValueError:
        return {
            "target": ip_address,
            "status": "error",
            "message": "Invalid IP address format.",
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