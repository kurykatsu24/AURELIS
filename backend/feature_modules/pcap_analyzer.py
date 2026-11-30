"""
pcap_analyzer.py
Pure-Python Wireshark (.pcap, .pcapng, .cap) Packet Capture Parser and Protocol Analyzer.
Decodes Ethernet II, Npcap/BSD Loopback, VLAN, Linux SLL, ARP, IPv4, IPv6, TCP, UDP, QUIC, TLS SNI, and ICMP.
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

LINKTYPE_NAMES = {
    0: "Loopback (Npcap/BSD)",
    1: "Ethernet II",
    101: "Raw IP",
    105: "IEEE 802.11 Wi-Fi",
    108: "OpenBSD Loopback",
    113: "Linux Cooked (SLL)",
    127: "802.11 Radiotap",
    228: "Raw IPv4",
    229: "Raw IPv6",
    276: "Linux Cooked v2 (SLL2)",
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


def _extract_tls_sni(payload: bytes) -> str | None:
    """Extracts Server Name Indication (SNI) from a TLS ClientHello record if present."""
    try:
        if len(payload) < 44 or payload[0] != 0x16 or payload[1] != 0x03 or payload[5] != 0x01:
            return None
        pos = 43
        if pos >= len(payload):
            return None
        session_id_len = payload[pos]
        pos += 1 + session_id_len
        if pos + 2 > len(payload):
            return None
        cipher_suites_len = struct.unpack("!H", payload[pos : pos + 2])[0]
        pos += 2 + cipher_suites_len
        if pos >= len(payload):
            return None
        comp_methods_len = payload[pos]
        pos += 1 + comp_methods_len
        if pos + 2 > len(payload):
            return None
        ext_total_len = struct.unpack("!H", payload[pos : pos + 2])[0]
        pos += 2
        end = min(len(payload), pos + ext_total_len)

        while pos + 4 <= end:
            ext_type, ext_len = struct.unpack("!HH", payload[pos : pos + 4])
            pos += 4
            if ext_type == 0x0000 and pos + ext_len <= end and ext_len >= 5:
                sni_list_len = struct.unpack("!H", payload[pos : pos + 2])[0]
                sni_pos = pos + 2
                sni_end = min(end, sni_pos + sni_list_len)
                while sni_pos + 3 <= sni_end:
                    name_type = payload[sni_pos]
                    name_len = struct.unpack("!H", payload[sni_pos + 1 : sni_pos + 3])[0]
                    sni_pos += 3
                    if name_type == 0 and sni_pos + name_len <= sni_end:
                        return payload[sni_pos : sni_pos + name_len].decode("ascii", errors="ignore")
                    sni_pos += name_len
            pos += ext_len
    except Exception:
        return None
    return None


def _iter_pcap_packets(raw: bytes):
    """Yields (timestamp_sec, orig_len, linktype, frame_bytes) from classic .pcap/.cap files."""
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
        if incl_len > total_len - offset:
            # Handle truncated trailing packet gracefully if bytes remain
            frame = raw[offset:]
            offset = total_len
            if not frame:
                break
        else:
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
    fallback_ts = 0.0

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
            max_cap = max(0, len(body) - 20)
            frame = body[20 : 20 + min(cap_len, max_cap)]
            linktype, res = interfaces[iface_id] if iface_id < len(interfaces) else (1, 1e-6)
            ts = ((ts_high << 32) | ts_low) * res
            yield ts, orig_len, linktype, frame
        elif block_type == 0x00000002 and len(body) >= 20:  # Obsolete Packet Block
            iface_id, _, ts_high, ts_low, cap_len, orig_len = struct.unpack(
                f"{endian}HHIIII", body[:20]
            )
            max_cap = max(0, len(body) - 20)
            frame = body[20 : 20 + min(cap_len, max_cap)]
            linktype, res = interfaces[iface_id] if iface_id < len(interfaces) else (1, 1e-6)
            ts = ((ts_high << 32) | ts_low) * res
            yield ts, orig_len, linktype, frame
        elif block_type == 0x00000003 and len(body) >= 4:  # Simple Packet Block
            orig_len = struct.unpack(f"{endian}I", body[:4])[0]
            frame = body[4:]
            linktype = interfaces[0][0] if interfaces else 1
            fallback_ts += 0.001
            yield fallback_ts, orig_len, linktype, frame

        offset += block_len


def _decode_transport(proto_num: int, src_ip: str, dst_ip: str, l4_bytes: bytes, ip_total_len: int | None = None) -> dict:
    """Decodes ICMP, TCP, or UDP headers once L3 IP addresses and payload are extracted."""
    if proto_num in (1, 58):  # ICMP / ICMPv6
        icmp_type = l4_bytes[0] if len(l4_bytes) > 0 else 0
        if proto_num == 1:
            label = "Echo Request (Ping)" if icmp_type == 8 else "Echo Reply" if icmp_type == 0 else f"ICMP Type {icmp_type}"
            return {"protocol": "ICMP", "src": src_ip, "dst": dst_ip, "info": label}
        return {"protocol": "ICMPv6", "src": src_ip, "dst": dst_ip, "info": f"ICMPv6 Type {icmp_type}"}

    if proto_num == 6 and len(l4_bytes) >= 20:  # TCP
        sport, dport, seq, ack, data_off_byte, flags, win_size = struct.unpack(
            "!HHIIBBH", l4_bytes[:16]
        )
        hdr_len = max(20, ((data_off_byte >> 4) & 0x0F) * 4)
        payload = l4_bytes[hdr_len:] if len(l4_bytes) > hdr_len else b""
        tcp_seg_len = max(len(payload), (ip_total_len - hdr_len) if (ip_total_len is not None and ip_total_len >= hdr_len) else len(payload))
        flag_str = _format_tcp_flags(flags)

        app = APP_PORT_MAP.get(dport) or APP_PORT_MAP.get(sport)
        proto_label = app if app in ("HTTP", "HTTPS/TLS", "SSH", "TELNET", "FTP", "SMB", "RDP", "DNS") else "TCP"

        is_zero_win = (win_size == 0) and not (flags & 0x04) and not (flags & 0x02)
        notes = []
        if is_zero_win:
            notes.append("TCP ZeroWindow")
        notes.append(f"Win={win_size}")
        if tcp_seg_len > 0:
            notes.append(f"Len={tcp_seg_len}")

        sni = _extract_tls_sni(payload) if (dport == 443 or sport == 443) else None
        if sni:
            proto_label = "HTTPS/TLS"
            notes.append(f"SNI: {sni}")
        elif proto_label == "HTTP" and payload:
            first_line = payload.split(b"\r\n", 1)[0][:48]
            if any(first_line.startswith(m) for m in (b"GET ", b"POST ", b"PUT ", b"HEAD ", b"HTTP/")):
                notes.append(first_line.decode("ascii", errors="ignore"))

        return {
            "protocol": proto_label,
            "transport": "TCP",
            "src": f"{src_ip}:{sport}",
            "dst": f"{dst_ip}:{dport}",
            "src_ip": src_ip,
            "dst_ip": dst_ip,
            "sport": sport,
            "dport": dport,
            "seq": seq,
            "ack": ack,
            "tcp_len": tcp_seg_len,
            "flags": flags,
            "win_size": win_size,
            "is_zero_window": is_zero_win,
            "info": f"{sport} -> {dport} [{flag_str}] {' '.join(notes)}",
        }

    if proto_num == 17 and len(l4_bytes) >= 8:  # UDP
        sport, dport, udp_len = struct.unpack("!HHH", l4_bytes[:8])
        payload_len = max(0, udp_len - 8)
        app = APP_PORT_MAP.get(dport) or APP_PORT_MAP.get(sport)
        if 443 in (sport, dport):
            proto_label = "QUIC"
        elif app in ("DNS", "DHCP", "NTP", "mDNS"):
            proto_label = app
        else:
            proto_label = "UDP"

        extra = ""
        if proto_label == "DNS" and len(l4_bytes) >= 12:
            dns_flags = struct.unpack("!H", l4_bytes[10:12])[0]
            extra = " (Response)" if (dns_flags & 0x8000) else " (Query)"

        return {
            "protocol": proto_label,
            "transport": "UDP",
            "src": f"{src_ip}:{sport}",
            "dst": f"{dst_ip}:{dport}",
            "src_ip": src_ip,
            "dst_ip": dst_ip,
            "sport": sport,
            "dport": dport,
            "info": f"{sport} -> {dport} Len={payload_len}{extra}",
        }

    return {"protocol": "OTHER", "src": src_ip, "dst": dst_ip, "info": f"IP Protocol #{proto_num}"}


def _decode_frame(linktype: int, frame: bytes) -> dict:
    """Decodes Link-Layer + IPv4/IPv6/ARP + TCP/UDP/ICMP headers safely across Wireshark linktypes."""
    try:
        l3_offset = None
        eth_type = None

        if linktype == 1:  # Ethernet II (with optional 802.1Q VLAN tags)
            if len(frame) < 14:
                return {"protocol": "OTHER", "src": "Unknown", "dst": "Unknown", "info": "Truncated Ethernet frame"}
            eth_type = struct.unpack("!H", frame[12:14])[0]
            l3_offset = 14
            while eth_type in (0x8100, 0x88A8) and len(frame) >= l3_offset + 4:
                eth_type = struct.unpack("!H", frame[l3_offset + 2 : l3_offset + 4])[0]
                l3_offset += 4

        elif linktype in (0, 108):  # Windows Npcap Loopback (LINKTYPE_NULL) / OpenBSD Loopback
            if len(frame) < 4:
                return {"protocol": "OTHER", "src": "Loopback", "dst": "Loopback", "info": "Truncated loopback frame"}
            af_le = struct.unpack("<I", frame[:4])[0]
            af_be = struct.unpack(">I", frame[:4])[0]
            af = af_le if af_le in (2, 24, 28, 30) else af_be
            l3_offset = 4
            if af == 2:
                eth_type = 0x0800
            elif af in (24, 28, 30):
                eth_type = 0x86DD
            elif len(frame) >= 24 and (frame[4] >> 4) == 4:
                eth_type = 0x0800
            elif len(frame) >= 44 and (frame[4] >> 4) == 6:
                eth_type = 0x86DD

        elif linktype in (101, 228, 229):  # Raw IP / Raw IPv4 / Raw IPv6
            if len(frame) >= 20:
                ip_ver = frame[0] >> 4
                eth_type = 0x0800 if ip_ver == 4 else (0x86DD if ip_ver == 6 else None)
                l3_offset = 0

        elif linktype == 113 and len(frame) >= 16:  # Linux Cooked Capture (SLL)
            eth_type = struct.unpack("!H", frame[14:16])[0]
            l3_offset = 16

        elif linktype == 276 and len(frame) >= 20:  # Linux Cooked Capture v2 (SLL2)
            eth_type = struct.unpack("!H", frame[0:2])[0]
            l3_offset = 20

        elif linktype in (105, 127):  # IEEE 802.11 Wireless / Radiotap
            return {"protocol": "802.11", "src": "Wi-Fi Radio", "dst": "Wi-Fi Radio", "info": "IEEE 802.11 Wireless Frame"}

        # ARP
        if eth_type == 0x0806 and l3_offset is not None and len(frame) >= l3_offset + 28:
            arp = frame[l3_offset:]
            op = struct.unpack("!H", arp[6:8])[0]
            src_ip = socket.inet_ntoa(arp[14:18])
            dst_ip = socket.inet_ntoa(arp[24:28])
            op_text = f"Who has {dst_ip}? Tell {src_ip}" if op == 1 else f"{src_ip} is at sender MAC"
            return {"protocol": "ARP", "src": src_ip, "dst": dst_ip, "info": op_text}

        # IPv4
        if eth_type == 0x0800 and l3_offset is not None and len(frame) >= l3_offset + 20:
            ver_ihl = frame[l3_offset]
            ihl = max(20, (ver_ihl & 0x0F) * 4)
            ip_tot_len = struct.unpack("!H", frame[l3_offset + 2 : l3_offset + 4])[0]
            proto_num = frame[l3_offset + 9]
            src_ip = socket.inet_ntoa(frame[l3_offset + 12 : l3_offset + 16])
            dst_ip = socket.inet_ntoa(frame[l3_offset + 16 : l3_offset + 20])
            l4_payload_len = max(0, ip_tot_len - ihl) if ip_tot_len >= ihl else None
            return _decode_transport(proto_num, src_ip, dst_ip, frame[l3_offset + ihl :], l4_payload_len)

        # IPv6
        if eth_type == 0x86DD and l3_offset is not None and len(frame) >= l3_offset + 40:
            payload_len = struct.unpack("!H", frame[l3_offset + 4 : l3_offset + 6])[0]
            next_hdr = frame[l3_offset + 6]
            src_ip = socket.inet_ntop(socket.AF_INET6, frame[l3_offset + 8 : l3_offset + 24])
            dst_ip = socket.inet_ntop(socket.AF_INET6, frame[l3_offset + 24 : l3_offset + 40])
            return _decode_transport(next_hdr, f"[{src_ip}]", f"[{dst_ip}]", frame[l3_offset + 40 :], payload_len)

        lt_label = LINKTYPE_NAMES.get(linktype, f"LinkType {linktype}")
        return {"protocol": "OTHER", "src": "L2 Frame", "dst": "L2 Frame", "info": f"Non-IP Frame ({lt_label})"}
    except Exception:
        return {"protocol": "OTHER", "src": "Frame", "dst": "Frame", "info": "Truncated or Unparsed Frame"}


def analyze_pcap_bytes(raw: bytes, filename: str = "capture.pcap") -> dict:
    """Parses a .pcap, .pcapng, or .cap byte buffer and returns traffic analytics."""
    if len(raw) < 24:
        raise ValueError("File is too small to be a valid Wireshark capture.")

    if raw[:4] == b"\x0a\x0d\x0d\x0a":
        iterator = _iter_pcapng_packets(raw)
        fmt = "PCAPNG"
    elif raw[:4] in (b"\xd4\xc3\xb2\xa1", b"\xa1\xb2\xc3\xd4", b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d"):
        iterator = _iter_pcap_packets(raw)
        fmt = "PCAP"
    else:
        raise ValueError("Unsupported file format. Please upload a valid .pcap, .pcapng, or .cap Wireshark capture.")

    protocol_counts: Counter = Counter()
    talker_bytes: Counter = Counter()
    talker_packets: Counter = Counter()
    syn_sources: Counter = Counter()
    seen_tcp_seqs: set[tuple] = set()
    retransmission_events = 0
    cleartext_http_events = 0
    insecure_cleartext_events = 0
    zero_window_events = 0
    rst_events = 0
    detected_linktypes: Counter = Counter()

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
        detected_linktypes[linktype] += 1

        decoded = _decode_frame(linktype, frame)
        proto = decoded["protocol"]
        protocol_counts[proto] += 1

        src_host = decoded.get("src_ip") or decoded["src"]
        dst_host = decoded.get("dst_ip") or decoded["dst"]
        pair = f"{src_host} -> {dst_host}"
        talker_bytes[pair] += orig_len
        talker_packets[pair] += 1

        if proto in ("TELNET", "FTP"):
            insecure_cleartext_events += 1
        elif proto == "HTTP":
            cleartext_http_events += 1

        if decoded.get("is_zero_window"):
            zero_window_events += 1

        flags = decoded.get("flags", 0)
        if decoded.get("transport") == "TCP":
            seq_key = (
                src_host,
                decoded.get("sport"),
                dst_host,
                decoded.get("dport"),
                decoded.get("seq"),
                decoded.get("tcp_len", 0),
            )
            if (decoded.get("tcp_len", 0) > 0 or (flags & 0x03)) and seq_key in seen_tcp_seqs:
                retransmission_events += 1
                decoded["info"] = f"[TCP Retransmission] {decoded['info']}"
            else:
                seen_tcp_seqs.add(seq_key)

        if flags & 0x04:
            rst_events += 1
        if (flags & 0x02) and not (flags & 0x10):
            syn_sources[src_host] += 1

        if len(packets_preview) < 2500:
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

    primary_lt = detected_linktypes.most_common(1)[0][0]
    link_layer_label = LINKTYPE_NAMES.get(primary_lt, f"LinkType {primary_lt}")
    sorted_protocols = protocol_counts.most_common()
    top_protocol = sorted_protocols[0][0] if sorted_protocols else "--"

    top_talkers = [
        {"flow": flow, "packets": talker_packets[flow], "bytes": b_count}
        for flow, b_count in talker_bytes.most_common(6)
    ]

    observations = []
    if retransmission_events > 0:
        observations.append({
            "severity": "warning",
            "title": "TCP Segment Retransmissions Detected",
            "detail": f"Detected {retransmission_events} retransmitted TCP segment(s), indicating packet loss, duplicate ACKs, or delayed acknowledgments along the path.",
        })
    if zero_window_events > 0:
        observations.append({
            "severity": "warning",
            "title": "TCP Flow-Control Bottleneck (Zero-Window Detected)",
            "detail": f"Detected {zero_window_events} TCP ZeroWindow packet(s) where receiver buffer space hit 0 bytes, throttling throughput until Window Updates resumed.",
        })
    if insecure_cleartext_events > 0:
        observations.append({
            "severity": "warning",
            "title": "Legacy Cleartext Protocol Traffic (Telnet / FTP)",
            "detail": f"Observed {insecure_cleartext_events} packet(s) using unencrypted Telnet or FTP sessions.",
        })
    if cleartext_http_events > 0:
        observations.append({
            "severity": "info",
            "title": "Unencrypted HTTP Traffic Observed",
            "detail": f"Capture includes {cleartext_http_events} plaintext HTTP (Port 80) packet(s) alongside encrypted sessions.",
        })
    if rst_events >= 5:
        observations.append({
            "severity": "warning",
            "title": "Elevated TCP Connection Resets (RST)",
            "detail": f"Recorded {rst_events} TCP RST packets, indicating closed ports, rejected handshakes, or abrupt session terminations.",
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
            "detail": "No TCP retransmissions, ZeroWindow stalls, or SYN scan bursts detected in this capture.",
        })

    return {
        "filename": filename,
        "format": fmt,
        "link_layer": link_layer_label,
        "top_protocol": top_protocol,
        "total_packets": total_packets,
        "total_bytes": total_bytes,
        "avg_packet_size": avg_size,
        "duration_sec": round(duration, 2),
        "packets_per_sec": pps,
        "protocols": dict(sorted_protocols),
        "top_talkers": top_talkers,
        "observations": observations,
        "packets": packets_preview,
    }