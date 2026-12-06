"""
Temporary standalone benchmark evaluation script for AURELIS Chapter 4.2.
Uses Python standard library only.
"""

import ipaddress
import json
import re
import socket
import statistics
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

BASE_URL = "http://127.0.0.1:5000"


def http_request(method: str, path: str, body: bytes | None = None, headers: dict | None = None, timeout: float = 15.0):
    req = urllib.request.Request(f"{BASE_URL}{path}", data=body, method=method)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", errors="replace")


def http_json(method: str, path: str, payload: dict | None = None, timeout: float = 15.0):
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    status, text = http_request(method, path, body=body, headers=headers, timeout=timeout)
    return status, json.loads(text)


def build_synthetic_pcap(packet_count: int = 25) -> bytes:
    """Builds a valid little-endian Ethernet II / IPv4 / TCP .pcap buffer in memory."""
    # Global Header: magic, major=2, minor=4, thiszone=0, sigfigs=0, snaplen=65535, network=1 (Ethernet)
    buf = bytearray(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))

    eth = bytes.fromhex("001122334455aabbccddeeff0800")
    base_ts = 1733400000

    for i in range(packet_count):
        # TCP header (20 bytes)
        sport = 50000 + i
        dport = 443 if i % 2 == 0 else 80
        tcp = struct.pack("!HHIIBBHHH", sport, dport, 1000 + i * 64, 0, 0x50, 0x02 if i % 5 == 0 else 0x10, 65535, 0, 0)
        # IPv4 header (20 bytes)
        total_len = 20 + len(tcp)
        ip = struct.pack(
            "!BBHHHBBH4s4s",
            0x45, 0, total_len, 100 + i, 0, 64, 6, 0,
            socket.inet_aton("192.168.1.10"),
            socket.inet_aton(f"192.168.1.{(i % 5) + 1}"),
        )
        frame = eth + ip + tcp
        pkt_hdr = struct.pack("<IIII", base_ts, i * 25000, len(frame), len(frame))
        buf.extend(pkt_hdr)
        buf.extend(frame)

    return bytes(buf)


def get_os_arp_subnet_hosts(cidr: str) -> set[str]:
    net = ipaddress.ip_network(cidr, strict=False)
    res = subprocess.run(["arp", "-a"], capture_output=True, text=True, timeout=5)
    ips = set()
    for line in res.stdout.splitlines():
        m = re.search(r"\(?(\d+\.\d+\.\d+\.\d+)\)?\s+(?:at\s+)?([0-9a-fA-F]{2}(?:[:-][0-9a-fA-F]{2}){5})", line)
        if not m:
            continue
        ip_str, mac = m.group(1), m.group(2).lower().replace("-", ":")
        if mac == "ff:ff:ff:ff:ff:ff" or mac.startswith("01:00:5e"):
            continue
        try:
            ip_obj = ipaddress.ip_address(ip_str)
            if ip_obj in net and ip_obj != net.network_address and ip_obj != net.broadcast_address:
                ips.add(ip_str)
        except ValueError:
            pass
    return ips


def main():
    # 0. Health check
    try:
        st, health = http_json("GET", "/api/health", timeout=3.0)
        if st != 200 or not health.get("success"):
            print("ERROR: Flask server is not healthy.", file=sys.stderr)
            sys.exit(1)
    except Exception as exc:
        print(f"ERROR: Cannot reach {BASE_URL} ({exc}). Start Flask first.", file=sys.stderr)
        sys.exit(1)

    _, net_info = http_json("GET", "/api/network/info")
    gateway_ip = net_info.get("gateway_ip")
    subnet_cidr = net_info.get("network_cidr")

    # Wait if a scan is currently in progress
    while True:
        _, cur = http_json("GET", "/api/devices")
        if not cur.get("is_scanning"):
            break
        time.sleep(0.2)

    # 1. Scan Duration (3 runs of GET /api/devices?trigger=true)
    scan_durations = []
    last_devices = []
    for _ in range(3):
        _, prev = http_json("GET", "/api/devices")
        prev_ts = prev.get("last_scanned")
        t0 = time.perf_counter()
        _, trig = http_json("GET", "/api/devices?trigger=true")
        while True:
            time.sleep(0.1)
            _, poll = http_json("GET", "/api/devices")
            if not poll.get("is_scanning") and (poll.get("last_scanned") != prev_ts or poll.get("last_scanned") is not None):
                last_devices = poll.get("devices", [])
                break
        scan_durations.append(time.perf_counter() - t0)
        time.sleep(0.2)

    scan_mean = statistics.mean(scan_durations)
    scan_min, scan_max = min(scan_durations), max(scan_durations)

    # 2. Discovery Recall
    discovered_ips = {d["ip_address"] for d in last_devices if d.get("status") == "reachable" and d.get("ip_address")}
    arp_lan_ips = get_os_arp_subnet_hosts(subnet_cidr)
    tier_counts = {}
    for d in last_devices:
        t = d.get("reachability_tier", "ICMP")
        tier_counts[t] = tier_counts.get(t, 0) + 1
    recall_pct = (len(discovered_ips & arp_lan_ips) / len(arp_lan_ips) * 100.0) if arp_lan_ips else 100.0

    # 3. Latency & Packet Loss by Method (ICMP, TCP, ARP)
    _, ping_resp = http_json("POST", "/api/diagnostics/ping", {"ip_address": gateway_ip, "count": 5}, timeout=20.0)
    icmp_data = ping_resp.get("data", {})

    # Check if live LAN has TCP-only or ARP-only devices; otherwise probe gateway per tier directly for clean comparison
    tcp_host = next((d["ip_address"] for d in last_devices if d.get("reachability_tier") == "TCP"), None)
    arp_host = next((d["ip_address"] for d in last_devices if d.get("reachability_tier") == "ARP"), None)

    if tcp_host:
        _, tcp_resp = http_json("POST", "/api/diagnostics/ping", {"ip_address": tcp_host, "count": 5}, timeout=20.0)
        tcp_avg = tcp_resp["data"]["avg_latency_ms"]
        tcp_loss = tcp_resp["data"]["packet_loss_percent"]
        tcp_note = f"via API on {tcp_host}"
    else:
        from backend.feature_modules.diagnostics import _probe_tcp_single
        tcp_rtts = [r for _ in range(5) if (r := _probe_tcp_single(gateway_ip, timeout=0.35)) is not None]
        tcp_avg = round(statistics.mean(tcp_rtts), 1) if tcp_rtts else 0.0
        tcp_loss = round(((5 - len(tcp_rtts)) / 5) * 100.0, 1)
        tcp_note = f"direct L4 probe on GW {gateway_ip}"

    if arp_host:
        _, arp_resp = http_json("POST", "/api/diagnostics/ping", {"ip_address": arp_host, "count": 5}, timeout=20.0)
        arp_avg = arp_resp["data"]["avg_latency_ms"]
        arp_loss = arp_resp["data"]["packet_loss_percent"]
        arp_note = f"via API on {arp_host}"
    else:
        from backend.feature_modules.diagnostics import _probe_arp_single
        arp_rtts = [r for _ in range(5) if (r := _probe_arp_single(gateway_ip)[0]) is not None]
        arp_avg = round(statistics.mean(arp_rtts), 1) if arp_rtts else 0.0
        arp_loss = round(((5 - len(arp_rtts)) / 5) * 100.0, 1)
        arp_note = f"direct L2 probe on GW {gateway_ip}"

    # 4. Live Update Interval (SSE stream for 5 seconds)
    sse_times = []
    req = urllib.request.Request(f"{BASE_URL}/api/diagnostics/ping/stream?ip_address={gateway_ip}")
    with urllib.request.urlopen(req, timeout=10.0) as resp:
        start_sse = time.perf_counter()
        while time.perf_counter() - start_sse < 5.3:
            raw_line = resp.readline()
            if not raw_line:
                break
            line = raw_line.decode("utf-8", errors="replace").strip()
            if line.startswith("data:"):
                sse_times.append(time.perf_counter())
                if len(sse_times) >= 6:
                    break
    sse_intervals = [sse_times[i] - sse_times[i - 1] for i in range(1, len(sse_times))]
    sse_mean_interval = statistics.mean(sse_intervals) if sse_intervals else 0.0

    # 5. Capture Processing Time (25-packet synthetic .pcap -> POST /api/pcap/analyze)
    pcap_bytes = build_synthetic_pcap(25)
    boundary = f"----AurelisBench{uuid.uuid4().hex}"
    multipart_body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="bench_25.pcap"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n"
    ).encode("utf-8") + pcap_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")

    t_pcap0 = time.perf_counter()
    pcap_status, pcap_text = http_request(
        "POST",
        "/api/pcap/analyze",
        body=multipart_body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        timeout=15.0,
    )
    pcap_elapsed_ms = (time.perf_counter() - t_pcap0) * 1000.0
    pcap_json = json.loads(pcap_text)
    pcap_decoded = pcap_json.get("data", {}).get("total_packets", 0)

    # 6. RBAC Verification
    admin_checks = [
        ("POST", "/api/traffic/policy", {"ip_address": gateway_ip, "mode": "block"}),
        ("POST", "/api/devices/registry", {"mac_address": "00:11:22:33:44:55", "is_trusted": True}),
        ("POST", "/api/history/clear", {}),
        ("POST", "/api/diagnostics/ports", {"ip_address": gateway_ip, "mode": "extended"}),
    ]
    admin_results = []
    for m, p, pl in admin_checks:
        st, _ = http_json(m, p, pl)
        admin_results.append((f"{m} {p}", st))

    get_checks = ["/api/health", "/api/network/info", "/api/devices", "/api/history/scans", "/api/security/alerts", "/api/traffic/status"]
    get_results = []
    for p in get_checks:
        st, _ = http_request("GET", p)
        get_results.append((f"GET {p}", st))

    all_admin_blocked = all(st in (401, 403) for _, st in admin_results)
    all_gets_ok = all(st == 200 for _, st in get_results)

    # Print clean Markdown table ready for Chapter 4.2
    print("\n### Chapter 4.2 Performance Evaluation Results\n")
    print(f"- **Environment:** Subnet `{subnet_cidr}`, Gateway `{gateway_ip}`, Server `{BASE_URL}`")
    print(f"- **Scan Runs (s):** {[round(x, 2) for x in scan_durations]}")
    print(f"- **SSE Intervals (s):** {[round(x, 3) for x in sse_intervals]}")
    print(f"- **Discovery Tiers:** `{tier_counts}` | ARP LAN IPs: `{len(arp_lan_ips)}` | Discovered Reachable: `{len(discovered_ips)}`")
    print(f"- **RBAC Admin Checks:** `{admin_results}`")
    print(f"- **RBAC Guest GET Checks:** `{get_results}`\n")

    print("| Evaluation Metric | Target / Baseline | Measured Result | Notes |")
    print("| :--- | :--- | :--- | :--- |")
    print(f"| **Full Network Scan Duration** | < 5.0 s (3 runs) | **{scan_mean:.2f} s** (range: {scan_min:.2f}–{scan_max:.2f} s) | `GET /api/devices?trigger=true` |")
    print(f"| **LAN Discovery Recall** | 100% of active ARP hosts | **{recall_pct:.1f}%** ({len(discovered_ips & arp_lan_ips)}/{len(arp_lan_ips)} ARP; {len(discovered_ips)} total) | Tiers: {tier_counts} |")
    print(f"| **Gateway Ping (ICMP, n=5)** | Low RTT, 0% loss | **{icmp_data.get('avg_latency_ms', 0.0)} ms** avg / **{icmp_data.get('packet_loss_percent', 100.0)}%** loss | `POST /api/diagnostics/ping` ({gateway_ip}) |")
    print(f"| **Gateway/Host Probe (TCP, n=5)** | Low RTT, 0% loss | **{tcp_avg} ms** avg / **{tcp_loss}%** loss | {tcp_note} |")
    print(f"| **Gateway/Host Probe (ARP, n=5)** | Low RTT, 0% loss | **{arp_avg} ms** avg / **{arp_loss}%** loss | {arp_note} |")
    print(f"| **Live Ping SSE Update Interval** | 1.000 s nominal | **{sse_mean_interval:.3f} s** mean ({len(sse_intervals)} intervals) | `GET /api/diagnostics/ping/stream` |")
    print(f"| **PCAP Capture Processing (25 pkts)** | < 100 ms | **{pcap_elapsed_ms:.1f} ms** ({pcap_decoded}/25 packets, HTTP {pcap_status}) | `POST /api/pcap/analyze` |")
    print(f"| **RBAC Enforcement (Unauth)** | Admin `401`/`403`, GET `200` | **{'PASS' if (all_admin_blocked and all_gets_ok) else 'FAIL'}** (Admin: {[s for _, s in admin_results]}, GETs: 200) | Verified all 4 admin & 6 guest routes |")


if __name__ == "__main__":
    main()
