"""
pcap_analyzer.py
Pure-Python Wireshark (.pcap & .pcapng) Packet Capture Parser and Protocol Analyzer.
Decodes Ethernet II, ARP, IPv4, TCP, UDP, and ICMP headers without external drivers.
"""

import socket
import struct
from collections import Counter

APP_PORT_MAP = {
    20: "FTP-DATA",
    21: "FTP",
    22: "SSH",
    23: "TELNET",
    25: "SMTP",
    53: "DNS",
    67: "DHCP",
    68: "DHCP",
    80: "HTTP",
    110: "POP3",
    123: "NTP",
    143: "IMAP",
    443: "HTTPS/TLS",
    445: "SMB",
    3306: "MySQL",
    3389: "RDP",
    5000: "HTTP-5000",
    5353: "mDNS",
    8080: "HTTP-ALT",
    8443: "HTTPS-ALT",
}


def _format_tcp_flags(flags: int) -> str:
    names = []
    if flags & 0x02:
        names.append("SYN")
    if flags & 0x10:
        names.append("ACK")
    if flags & 0x01:
        names.append("FIN")
    if flags & 0x04:
        names.append("RST")
    if flags & 0x08:
        names.append("PSH")
    if flags & 0x20:
        names.append("URG")
    return ",".join(names) if names else "NONE"


def _iter_pcap_packets(raw: bytes):
    """Yields (timestamp_sec, orig_len, frame_bytes) from classic .pcap files."""
    if len(raw) < 24:
        return
    magic = raw[:4]
    if magic in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1"):
        endian = "<"
        nano = magic == b"\x4d\x3c\xb2\xa1"
    elif magic in (b"\xa1\xb2\xc3\xd4", b"\xa1\xb2\x3c\x4d"):
        endian = ">"
        nano = magic == b"\xa1\xb2\x3c\x4d"
    else:
        return

    _, _, _, _, _, _, network = struct.unpack(f"{endian}IHHiIII", raw[:24])
    offset = 24
    total_len = len(raw)

    while offset + 16 <= total_len:
        ts_sec, ts_sub, incl_len, orig_len = struct.unpack(
            f"{endian}IIII", raw[offset : offset + 16]
        )
        offset += 16
        if offset + incl_len > total_len:
            break
        frame = raw[offset : offset + incl_len]
        offset += incl_len
        ts = ts_sec + (ts_sub / 1e9 if nano else ts_sub / 1e6)
        yield ts, orig_len, network, frame


def _iter_pcapng_packets(raw: bytes):
    """Yields (timestamp_sec, orig_len, linktype, frame_bytes) from Wireshark .pcapng files."""
    offset = 0
    total_len = len(raw)
    endian = "<"
    interfaces: list[tuple[int, float]] = []

    while offset + 12 <= total_len:
        block_type, block_len = struct.unpack(f"{endian}II", raw[offset : offset + 8])
        if block_type == 0x0A0D0D0A and offset + 12 <= total_len:
            bom = raw[offset + 8 : offset + 12]
            endian = "<" if bom == b"\x4d\x3c\x2b\x1a" else ">"
            block_type, block_len = struct.unpack(f"{endian}II", raw[offset : offset + 8])

        if block_len < 12 or offset + block_len > total_len:
            break

        body = raw[offset + 8 : offset + block_len - 4]

        if block_type == 0x00000001 and len(body) >= 8:  # Interface Description Block
            linktype, _, _ = struct.unpack(f"{endian}HHI", body[:8])
            interfaces.append((linktype, 1e-6))
        elif block_type == 0x00000006 and len(body) >= 20:  # Enhanced Packet Block
            iface_id, ts_high, ts_low, cap_len, orig_len = struct.unpack(
                f"{endian}IIIII", body[:20]
            )
            frame = body[20 : 20 + cap_len]
            linktype, res = interfaces[iface_id] if iface_id < len(interfaces) else (1, 1e-6)
            ts = ((ts_high << 32) | ts_low) * res
            yield ts, orig_len, linktype, frame

        offset += block_len


def _decode_frame(linktype: int, frame: bytes) -> dict:
    """Decodes Ethernet/IPv4/ARP/TCP/UDP/ICMP headers from raw frame bytes."""
    ip_offset = None
    if linktype == 1:  # Ethernet II
        if len(frame) < 14:
            return {"protocol": "OTHER", "src": "Unknown", "dst": "Unknown", "info": "Truncated frame"}
        eth_type = struct.unpack("!H", frame[12:14])[0]
        if eth_type == 0x0806 and len(frame) >= 42:  # ARP
            op = struct.unpack("!H", frame[20:22])[0]
            src_ip = socket.inet_ntoa(frame[28:32])
            dst_ip = socket.inet_ntoa(frame[38:42])
            op_text = f"Who has {dst_ip}? Tell {src_ip}" if op == 1 else f"{src_ip} is at sender MAC"
            return {"protocol": "ARP", "src": src_ip, "dst": dst_ip, "info": op_text}
        if eth_type == 0x86DD:
            return {"protocol": "IPv6", "src": "IPv6 Host", "dst": "IPv6 Host", "info": "IPv6 Packet"}
        if eth_type == 0x0800:
            ip_offset = 14
    elif linktype == 101:  # Raw IP
        ip_offset = 0

    if ip_offset is None or len(frame) < ip_offset + 20:
        return {"protocol": "OTHER", "src": "L2 Frame", "dst": "L2 Frame", "info": "Non-IPv4 Link Frame"}

    ver_ihl = frame[ip_offset]
    ihl = (ver_ihl & 0x0F) * 4
    proto_num = frame[ip_offset + 9]
    src_ip = socket.inet_ntoa(frame[ip_offset + 12 : ip_offset + 16])
    dst_ip = socket.inet_ntoa(frame[ip_offset + 16 : ip_offset + 20])
    l4_offset = ip_offset + ihl

    if proto_num == 1:  # ICMP
        icmp_type = frame[l4_offset] if len(frame) > l4_offset else 0
        label = "Echo Request (Ping)" if icmp_type == 8 else "Echo Reply" if icmp_type == 0 else f"Type {icmp_type}"
        return {"protocol": "ICMP", "src": src_ip, "dst": dst_ip, "info": label}

    if proto_num == 6 and len(frame) >= l4_offset + 14:  # TCP
        sport, dport, _, _, data_off, flags = struct.unpack(
            "!HHIIBB", frame[l4_offset : l4_offset + 14]
        )
        flag_str = _format_tcp_flags(flags)
        app = APP_PORT_MAP.get(dport) or APP_PORT_MAP.get(sport)
        proto_label = app if app in ("HTTP", "HTTPS/TLS", "SSH", "TELNET", "FTP", "SMB", "RDP", "DNS") else "TCP"
        return {
            "protocol": proto_label,
            "transport": "TCP",
            "src": f"{src_ip}:{sport}",
            "dst": f"{dst_ip}:{dport}",
            "src_ip": src_ip,
            "dst_ip": dst_ip,
            "sport": sport,
            "dport": dport,
            "flags": flags,
            "info": f"{sport} -> {dport} [{flag_str}]",
        }

    if proto_num == 17 and len(frame) >= l4_offset + 8:  # UDP
        sport, dport, _ = struct.unpack("!HHH", frame[l4_offset : l4_offset + 8])
        app = APP_PORT_MAP.get(dport) or APP_PORT_MAP.get(sport)
        proto_label = app if app in ("DNS", "DHCP", "NTP", "mDNS") else "UDP"
        return {
            "protocol": proto_label,
            "transport": "UDP",
            "src": f"{src_ip}:{sport}",
            "dst": f"{dst_ip}:{dport}",
            "src_ip": src_ip,
            "dst_ip": dst_ip,
            "sport": sport,
            "dport": dport,
            "info": f"{sport} -> {dport} Datagram",
        }

    return {"protocol": "OTHER", "src": src_ip, "dst": dst_ip, "info": f"IP Protocol #{proto_num}"}


def analyze_pcap_bytes(raw: bytes, filename: str = "capture.pcap") -> dict:
    """Parses a .pcap or .pcapng byte buffer and returns traffic analytics."""
    if len(raw) < 24:
        raise ValueError("File is too small to be a valid Wireshark capture.")

    if raw[:4] == b"\x0a\x0d\x0d\x0a":
        iterator = _iter_pcapng_packets(raw)
        fmt = "PCAPNG"
    elif raw[:4] in (b"\xd4\xc3\xb2\xa1", b"\xa1\xb2\xc3\xd4", b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d"):
        iterator = _iter_pcap_packets(raw)
        fmt = "PCAP"
    else:
        raise ValueError("Unsupported file format. Please upload a valid .pcap or .pcapng Wireshark capture.")

    protocol_counts: Counter = Counter()
    talker_bytes: Counter = Counter()
    talker_packets: Counter = Counter()
    syn_sources: Counter = Counter()
    cleartext_events = 0

    packets_preview = []
    total_packets = 0
    total_bytes = 0
    first_ts = None
    last_ts = None

    for ts, orig_len, linktype, frame in iterator:
        if first_ts is None:
            first_ts = ts
        last_ts = ts
        total_packets += 1
        total_bytes += orig_len

        decoded = _decode_frame(linktype, frame)
        proto = decoded["protocol"]
        protocol_counts[proto] += 1

        src_host = decoded.get("src_ip") or decoded["src"]
        dst_host = decoded.get("dst_ip") or decoded["dst"]
        pair = f"{src_host}  ->  {dst_host}"
        talker_bytes[pair] += orig_len
        talker_packets[pair] += 1

        if proto in ("HTTP", "TELNET", "FTP"):
            cleartext_events += 1

        flags = decoded.get("flags", 0)
        if (flags & 0x02) and not (flags & 0x10):  # Pure SYN without ACK
            syn_sources[src_host] += 1

        if len(packets_preview) < 30:
            rel_time = round(max(0.0, ts - first_ts), 4)
            packets_preview.append({
                "no": total_packets,
                "time": f"{rel_time:.4f}s",
                "source": decoded["src"],
                "destination": decoded["dst"],
                "protocol": proto,
                "length": orig_len,
                "info": decoded["info"],
            })

    if total_packets == 0:
        raise ValueError("No decodable packets were found inside this capture file.")

    duration = max(0.001, (last_ts - first_ts) if (first_ts is not None and last_ts is not None) else 0.001)
    pps = round(total_packets / duration, 1)
    avg_size = round(total_bytes / total_packets, 1)

    top_talkers = [
        {"flow": flow, "packets": talker_packets[flow], "bytes": b_count}
        for flow, b_count in talker_bytes.most_common(6)
    ]

    observations = []
    if cleartext_events > 0:
        observations.append({
            "severity": "warning",
            "title": "Unencrypted Application Traffic Detected",
            "detail": f"Observed {cleartext_events} packet(s) using cleartext protocols (HTTP/Telnet/FTP). Payload data may be readable on the LAN.",
        })
    for attacker_ip, syn_count in syn_sources.most_common(2):
        if syn_count >= 15:
            observations.append({
                "severity": "critical",
                "title": "High TCP SYN Burst / Possible Port Scan",
                "detail": f"Host {attacker_ip} initiated {syn_count} unanswered TCP SYN handshakes during this capture window.",
            })
    if not observations:
        observations.append({
            "severity": "good",
            "title": "Normal Capture Traffic Profile",
            "detail": "No TCP SYN scan bursts or unencrypted Telnet/FTP sessions detected in this capture.",
        })

    return {
        "filename": filename,
        "format": fmt,
        "total_packets": total_packets,
        "total_bytes": total_bytes,
        "avg_packet_size": avg_size,
        "duration_sec": round(duration, 2),
        "packets_per_sec": pps,
        "protocols": dict(protocol_counts.most_common()),
        "top_talkers": top_talkers,
        "observations": observations,
        "packets": packets_preview,
    }