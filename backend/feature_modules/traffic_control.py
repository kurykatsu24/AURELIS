import atexit
import ipaddress
import signal
import socket
import threading
import time
from typing import Dict, List, Optional, Tuple

try:
    from scapy.all import (
        ARP,
        Ether,
        IP,
        AsyncSniffer,
        conf,
        get_if_addr,
        get_if_hwaddr,
        getmacbyip,
        sendp,
        srp,
    )
    SCAPY_AVAILABLE = True
except Exception as _scapy_err:
    SCAPY_AVAILABLE = False
    _SCAPY_IMPORT_ERROR = str(_scapy_err)


# Ports commonly exposed by mobile/desktop OSes used as behavioral L4 signatures
SIGNATURE_PROBE_PORTS = [
    22,     # SSH
    80,     # HTTP
    135,    # Windows RPC
    139,    # NetBIOS Session
    443,    # HTTPS
    445,    # Windows SMB
    5555,   # Android ADB over TCP
    7000,   # Apple AirPlay
    8008,   # Google Cast HTTP
    8009,   # Google Cast TLS
    8080,   # Alt HTTP / Proxy
    62078,  # Apple iOS Lockdown / iTunes Wi-Fi Sync
]

DISTINCTIVE_SIGNATURE_PORTS = {135, 139, 445, 5555, 7000, 8008, 8009, 62078}
EVASION_TIMING_WINDOW_SEC = 120.0


def _normalize_mac(mac: str) -> str:
    return (mac or "").strip().lower().replace("-", ":")


def _is_multicast_or_broadcast_mac(mac: str) -> bool:
    clean = _normalize_mac(mac)
    if not clean or clean in ("ff:ff:ff:ff:ff:ff", "00:00:00:00:00:00"):
        return True
    try:
        first_octet = int(clean.split(":")[0], 16)
        # Least significant bit of first byte == 1 indicates multicast/broadcast
        return (first_octet & 0x01) == 1
    except (ValueError, IndexError):
        return True


def _quick_port_fingerprint(ip_address: str, timeout: float = 0.22) -> List[int]:
    """Fast non-intrusive Layer 4 TCP port fingerprint captured when a policy is applied."""
    open_ports: List[int] = []
    if not ip_address:
        return open_ports
    for port in SIGNATURE_PROBE_PORTS:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        try:
            if sock.connect_ex((ip_address, port)) == 0:
                open_ports.append(port)
        except Exception:
            pass
        finally:
            sock.close()
    return sorted(open_ports)


class TokenBucket:
    """Thread-safe byte-level Token-Bucket rate limiter for Router Guest Mode."""

    def __init__(self, kbps: int):
        self.kbps = max(64, int(kbps))
        self.rate_bytes_per_sec = (self.kbps * 1000.0) / 8.0
        # 1-second burst capacity keeps DNS/TCP handshakes responsive while throttling streams
        self.capacity = max(4096.0, self.rate_bytes_per_sec * 1.0)
        self.tokens = self.capacity
        self.last_refill = time.monotonic()
        self.lock = threading.Lock()

    def update_rate(self, kbps: int) -> None:
        with self.lock:
            self.kbps = max(64, int(kbps))
            self.rate_bytes_per_sec = (self.kbps * 1000.0) / 8.0
            self.capacity = max(4096.0, self.rate_bytes_per_sec * 1.0)
            self.tokens = min(self.tokens, self.capacity)

    def consume(self, packet_bytes: int) -> bool:
        with self.lock:
            now = time.monotonic()
            elapsed = max(0.0, now - self.last_refill)
            self.last_refill = now
            self.tokens = min(self.capacity, self.tokens + elapsed * self.rate_bytes_per_sec)

            if self.tokens >= packet_bytes:
                self.tokens -= packet_bytes
                return True
            return False


class SurgicalTrafficController:
    """
    Single-Host Traffic Controller & MAC Randomization Evasion Engine.
    Enforces strict unicast-only ARP targeting, infrastructure guardrails,
    clean rollback on exit, and per-host Guest Mode QoS / LAN Isolation.
    """

    def __init__(self):
        self._lock = threading.RLock()
        self._policies: Dict[str, dict] = {}        # Keyed by lowercase MAC
        self._buckets: Dict[str, TokenBucket] = {}   # Keyed by lowercase MAC
        self._watchlist: Dict[str, dict] = {}       # Keyed by lowercase MAC
        self._sec006_events: List[dict] = []         # Active SEC-006 alerts / 1-click actions

        self._arp_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._sniffer: Optional["AsyncSniffer"] = None
        self._sniffer_filter: str = ""
        self._l2_socket = None
        self._active_iface = None
        self._rolled_back = False

    # ------------------------------------------------------------------
    # Network Context & Infrastructure Guardrails
    # ------------------------------------------------------------------
    def _resolve_network_context(self) -> dict:
        if not SCAPY_AVAILABLE:
            raise RuntimeError(f"Scapy/Npcap unavailable: {_SCAPY_IMPORT_ERROR}")

        route_info = conf.route.route("0.0.0.0")
        iface, local_ip, gateway_ip = route_info[0], route_info[1], route_info[2]

        if not local_ip or local_ip in ("0.0.0.0", "127.0.0.1") or not gateway_ip or gateway_ip == "0.0.0.0":
            raise RuntimeError("No active Wi-Fi or LAN gateway detected.")

        host_mac = _normalize_mac(get_if_hwaddr(iface))
        gateway_mac = _normalize_mac(getmacbyip(gateway_ip) or "")

        if not gateway_mac or _is_multicast_or_broadcast_mac(gateway_mac):
            ans, _ = srp(
                Ether(dst="ff:ff:ff:ff:ff:ff") / ARP(pdst=gateway_ip),
                iface=iface,
                timeout=1.5,
                verbose=False,
            )
            if ans:
                gateway_mac = _normalize_mac(ans[0][1].hwsrc)

        if not gateway_mac or _is_multicast_or_broadcast_mac(gateway_mac):
            raise RuntimeError(f"Unable to resolve Gateway ({gateway_ip}) hardware MAC address.")

        # Infer /24 local subnet boundary for LAN Isolation checks
        subnet = ipaddress.ip_network(f"{local_ip}/24", strict=False)

        return {
            "iface": iface,
            "host_ip": local_ip,
            "host_mac": host_mac,
            "gateway_ip": gateway_ip,
            "gateway_mac": gateway_mac,
            "subnet": subnet,
        }

    def _validate_target_guardrails(self, target_ip: str, target_mac: str, ctx: dict) -> None:
        """RULE 2: Hard Infrastructure Guardrails to guarantee zero risk to BH Wi-Fi."""
        clean_mac = _normalize_mac(target_mac)
        if _is_multicast_or_broadcast_mac(clean_mac):
            raise ValueError("Guardrail Blocked: Broadcast or multicast MAC addresses are prohibited.")

        try:
            ip_obj = ipaddress.ip_address(target_ip)
        except ValueError:
            raise ValueError(f"Guardrail Blocked: Invalid IPv4 target '{target_ip}'.")

        if ip_obj.version != 4 or ip_obj.is_loopback or ip_obj.is_multicast or ip_obj.is_link_local or ip_obj.is_unspecified:
            raise ValueError(f"Guardrail Blocked: Reserved/non-unicast IP '{target_ip}' cannot be targeted.")

        subnet: ipaddress.IPv4Network = ctx["subnet"]
        if ip_obj not in subnet or ip_obj == subnet.network_address or ip_obj == subnet.broadcast_address:
            raise ValueError(f"Guardrail Blocked: Target '{target_ip}' is outside the active local subnet ({subnet}).")

        if target_ip == ctx["gateway_ip"] or clean_mac == ctx["gateway_mac"]:
            raise ValueError("Guardrail Blocked: Cannot block or throttle the network Gateway/Router.")

        if target_ip == ctx["host_ip"] or clean_mac == ctx["host_mac"]:
            raise ValueError("Guardrail Blocked: Cannot block or throttle the AURELIS host machine.")

    def _resolve_target_mac(self, target_ip: str, provided_mac: Optional[str], iface) -> str:
        clean = _normalize_mac(provided_mac or "")
        if clean and not _is_multicast_or_broadcast_mac(clean):
            return clean
        resolved = _normalize_mac(getmacbyip(target_ip) or "")
        if resolved and not _is_multicast_or_broadcast_mac(resolved):
            return resolved
        ans, _ = srp(
            Ether(dst="ff:ff:ff:ff:ff:ff") / ARP(pdst=target_ip),
            iface=iface,
            timeout=1.5,
            verbose=False,
        )
        if ans:
            return _normalize_mac(ans[0][1].hwsrc)
        raise ValueError(f"Unable to resolve unicast MAC address for {target_ip}.")

    # ------------------------------------------------------------------
    # Unicast-Only ARP Frame Builders (RULE 1 & RULE 3)
    # ------------------------------------------------------------------
    def _build_unicast_redirect_frames(self, policy: dict, ctx: dict) -> Tuple["Ether", "Ether"]:
        """
        RULE 1: Strictly unicast Ethernet frames addressed ONLY to target_mac and gateway_mac.
        Never sends to ff:ff:ff:ff:ff:ff.
        """
        t_ip = policy["ip_address"]
        t_mac = policy["mac_address"]
        g_ip = ctx["gateway_ip"]
        g_mac = ctx["gateway_mac"]
        h_mac = ctx["host_mac"]

        assert t_mac != "ff:ff:ff:ff:ff:ff" and g_mac != "ff:ff:ff:ff:ff:ff"

        # Tell target device: Gateway IP is at AURELIS host MAC
        to_target = Ether(src=h_mac, dst=t_mac) / ARP(
            op=2, psrc=g_ip, hwsrc=h_mac, pdst=t_ip, hwdst=t_mac
        )
        # Tell gateway router: Target IP is at AURELIS host MAC
        to_gateway = Ether(src=h_mac, dst=g_mac) / ARP(
            op=2, psrc=t_ip, hwsrc=h_mac, pdst=g_ip, hwdst=g_mac
        )
        return to_target, to_gateway

    def _send_restorative_arp(self, policy: dict, ctx: dict, bursts: int = 5) -> None:
        """RULE 3: Immediately re-binds target and gateway to their real hardware MACs."""
        t_ip = policy["ip_address"]
        t_mac = policy["mac_address"]
        g_ip = ctx["gateway_ip"]
        g_mac = ctx["gateway_mac"]

        if _is_multicast_or_broadcast_mac(t_mac) or _is_multicast_or_broadcast_mac(g_mac):
            return

        restore_target = Ether(src=g_mac, dst=t_mac) / ARP(
            op=2, psrc=g_ip, hwsrc=g_mac, pdst=t_ip, hwdst=t_mac
        )
        restore_gateway = Ether(src=t_mac, dst=g_mac) / ARP(
            op=2, psrc=t_ip, hwsrc=t_mac, pdst=g_ip, hwdst=g_mac
        )
        for _ in range(bursts):
            try:
                sendp([restore_target, restore_gateway], iface=ctx["iface"], verbose=False)
            except Exception:
                break
            time.sleep(0.08)

    # ------------------------------------------------------------------
    # Background ARP Keep-Alive & Guest Mode Token-Bucket Forwarder
    # ------------------------------------------------------------------
    def _ensure_workers_running(self, ctx: dict) -> None:
        self._active_iface = ctx["iface"]
        if self._l2_socket is None:
            self._l2_socket = conf.L2socket(iface=ctx["iface"])

        if self._arp_thread is None or not self._arp_thread.is_alive():
            self._stop_event.clear()
            self._arp_thread = threading.Thread(target=self._arp_keepalive_loop, daemon=True)
            self._arp_thread.start()

        self._sync_guest_sniffer(ctx)

    def _arp_keepalive_loop(self) -> None:
        while not self._stop_event.is_set():
            with self._lock:
                active_list = [p for p in self._policies.values() if p.get("active")]
            if not active_list:
                time.sleep(0.5)
                continue

            try:
                ctx = self._resolve_network_context()
                for policy in active_list:
                    try:
                        f1, f2 = self._build_unicast_redirect_frames(policy, ctx)
                        sendp([f1, f2], iface=ctx["iface"], verbose=False)
                    except Exception:
                        pass
            except Exception:
                pass

            self._stop_event.wait(1.5)

    def _sync_guest_sniffer(self, ctx: dict) -> None:
        with self._lock:
            guest_policies = [
                p for p in self._policies.values()
                if p.get("active") and p.get("mode") == "guest"
            ]

        if not guest_policies:
            if self._sniffer is not None:
                try:
                    self._sniffer.stop()
                except Exception:
                    pass
                self._sniffer = None
                self._sniffer_filter = ""
            return

        host_clauses = " or ".join(f"host {p['ip_address']}" for p in guest_policies)
        bpf_filter = f"ip and ({host_clauses})"

        if self._sniffer is not None and self._sniffer_filter == bpf_filter:
            return

        if self._sniffer is not None:
            try:
                self._sniffer.stop()
            except Exception:
                pass
            self._sniffer = None

        self._sniffer_filter = bpf_filter
        self._sniffer = AsyncSniffer(
            iface=ctx["iface"],
            filter=bpf_filter,
            prn=lambda pkt: self._handle_guest_packet(pkt, ctx),
            store=False,
        )
        self._sniffer.start()

    def _handle_guest_packet(self, pkt, ctx: dict) -> None:
        """
        Router Guest Mode Data Plane:
        1. Prevents self-capture loops by matching strict L2 source MACs.
        2. Enforces Guest LAN Isolation (drops peer-to-peer LAN traffic).
        3. Enforces Token-Bucket QoS rate limit before L2 forwarding.
        """
        if not pkt.haslayer(Ether) or not pkt.haslayer(IP):
            return

        eth = pkt[Ether]
        ip = pkt[IP]
        src_mac = _normalize_mac(eth.src)
        host_mac = ctx["host_mac"]

        # Ignore frames already transmitted by AURELIS host
        if src_mac == host_mac:
            return

        with self._lock:
            # Uplink: Guest Device -> Gateway/LAN
            if src_mac in self._policies and self._policies[src_mac].get("mode") == "guest":
                policy = self._policies[src_mac]
                bucket = self._buckets.get(src_mac)
                next_hop_mac = ctx["gateway_mac"]
                direction = "uplink"
            # Downlink: Gateway -> Guest Device
            elif src_mac == ctx["gateway_mac"]:
                policy = next(
                    (
                        p for p in self._policies.values()
                        if p.get("active") and p.get("mode") == "guest" and p.get("ip_address") == ip.dst
                    ),
                    None,
                )
                if not policy:
                    return
                bucket = self._buckets.get(policy["mac_address"])
                next_hop_mac = policy["mac_address"]
                direction = "downlink"
            else:
                return

        # 1. Guest LAN Isolation Check (Optional Toggle)
        if policy.get("lan_isolated"):
            subnet: ipaddress.IPv4Network = ctx["subnet"]
            try:
                src_ip_obj = ipaddress.ip_address(ip.src)
                dst_ip_obj = ipaddress.ip_address(ip.dst)
                gw_ip = ctx["gateway_ip"]

                if direction == "uplink":
                    # Allow traffic strictly to the Gateway (DNS/DHCP/WAN routing); drop peer LAN hosts
                    if dst_ip_obj in subnet and ip.dst != gw_ip:
                        return
                else:
                    # Drop inbound peer-to-peer LAN traffic sent toward the isolated Guest
                    if src_ip_obj in subnet and ip.src != gw_ip:
                        return
            except ValueError:
                return

        # 2. Bandwidth Rate Limiter (Token-Bucket QoS)
        pkt_len = len(pkt)
        if bucket is not None and not bucket.consume(pkt_len):
            return  # Drop excess packet; TCP congestion window naturally throttles throughput

        # 3. Forward Permitted Packet at Layer 2
        try:
            fwd_frame = Ether(src=host_mac, dst=next_hop_mac, type=eth.type) / pkt.payload
            if self._l2_socket is not None:
                self._l2_socket.send(fwd_frame)
            else:
                sendp(fwd_frame, iface=ctx["iface"], verbose=False)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Public Policy API (Block / Guest Mode / Unblock)
    # ------------------------------------------------------------------
    def apply_policy(
        self,
        ip_address: str,
        mac_address: Optional[str] = None,
        mode: str = "block",
        bandwidth_kbps: int = 512,
        lan_isolated: bool = False,
        hostname: str = "Unknown",
        open_ports: Optional[List[int]] = None,
        watch_evasion: bool = True,
    ) -> dict:
        mode_clean = (mode or "block").strip().lower()
        if mode_clean not in ("block", "guest"):
            raise ValueError("Policy mode must be 'block' or 'guest'.")

        ctx = self._resolve_network_context()
        target_mac = self._resolve_target_mac(ip_address, mac_address, ctx["iface"])
        self._validate_target_guardrails(ip_address, target_mac, ctx)

        # Capture behavioral signature snapshot on Block/Throttle for MAC Randomization Watchlist
        ports_snapshot = (
            sorted(set(int(p) for p in open_ports))
            if open_ports is not None
            else _quick_port_fingerprint(ip_address)
        )
        clean_host = (hostname or "").strip()
        if clean_host.lower() in ("", "unknown"):
            clean_host = ""

        now = time.time()
        policy_record = {
            "ip_address": ip_address,
            "mac_address": target_mac,
            "mode": mode_clean,
            "bandwidth_kbps": int(bandwidth_kbps) if mode_clean == "guest" else 0,
            "lan_isolated": bool(lan_isolated) if mode_clean == "guest" else False,
            "hostname": clean_host or "Unknown",
            "open_ports": ports_snapshot,
            "active": True,
            "created_at": now,
        }

        with self._lock:
            self._policies[target_mac] = policy_record
            if mode_clean == "guest":
                if target_mac in self._buckets:
                    self._buckets[target_mac].update_rate(bandwidth_kbps)
                else:
                    self._buckets[target_mac] = TokenBucket(bandwidth_kbps)
            else:
                self._buckets.pop(target_mac, None)

            if watch_evasion:
                self._watchlist[target_mac] = {
                    "mac_address": target_mac,
                    "ip_address": ip_address,
                    "hostname": clean_host,
                    "open_ports": ports_snapshot,
                    "mode": mode_clean,
                    "bandwidth_kbps": policy_record["bandwidth_kbps"],
                    "lan_isolated": policy_record["lan_isolated"],
                    "label": clean_host or ip_address,
                    "offline_since": None,
                    "created_at": now,
                }

        # Transmit immediate initial unicast ARP redirect frames
        f1, f2 = self._build_unicast_redirect_frames(policy_record, ctx)
        sendp([f1, f2], iface=ctx["iface"], verbose=False)
        self._ensure_workers_running(ctx)

        return policy_record

    def remove_policy(self, mac_address: str, clear_watch: bool = True) -> bool:
        clean_mac = _normalize_mac(mac_address)
        with self._lock:
            policy = self._policies.pop(clean_mac, None)
            self._buckets.pop(clean_mac, None)
            if clear_watch:
                self._watchlist.pop(clean_mac, None)
                self._sec006_events = [
                    ev for ev in self._sec006_events
                    if ev.get("watched_mac") != clean_mac and ev.get("suspect_mac") != clean_mac
                ]

        if policy:
            try:
                ctx = self._resolve_network_context()
                self._send_restorative_arp(policy, ctx, bursts=5)
                self._sync_guest_sniffer(ctx)
            except Exception:
                pass
            return True
        return False

    def get_active_policies_map(self) -> Dict[str, dict]:
        with self._lock:
            return {mac: dict(p) for mac, p in self._policies.items() if p.get("active")}

    def get_status_snapshot(self) -> dict:
        with self._lock:
            return {
                "scapy_ready": SCAPY_AVAILABLE,
                "policies": list(self._policies.values()),
                "watchlist": list(self._watchlist.values()),
                "sec006_events": list(self._sec006_events),
            }

    # ------------------------------------------------------------------
    # Feature 2: Active Policy Watchlist (MAC Randomization Evasion)
    # ------------------------------------------------------------------
    def evaluate_evasion_watchlist(self, discovered_devices: List[dict]) -> List[dict]:
        """
        Called after every network scan cycle.
        Only monitors devices explicitly Blocked or Throttled—innocent housemates
        with randomized MACs are never touched.
        """
        now = time.time()
        reachable_by_mac = {
            _normalize_mac(d.get("mac_address", "")): d
            for d in discovered_devices
            if (d.get("status") or "").lower() == "reachable" and d.get("mac_address")
        }

        with self._lock:
            if not self._watchlist:
                return list(self._sec006_events)

            # 1. Update online/offline timing window for watched devices
            for w_mac, watch in self._watchlist.items():
                if w_mac in reachable_by_mac:
                    watch["offline_since"] = None
                elif watch["offline_since"] is None:
                    watch["offline_since"] = now

            watched_macs = set(self._watchlist.keys())
            active_policy_macs = set(self._policies.keys())

            # Candidate newly appeared randomized MACs not currently under policy
            new_random_hosts = [
                dev for mac, dev in reachable_by_mac.items()
                if dev.get("is_randomized")
                and not dev.get("is_trusted")
                and mac not in watched_macs
                and mac not in active_policy_macs
            ]

            for new_dev in new_random_hosts:
                new_mac = _normalize_mac(new_dev.get("mac_address", ""))
                new_ip = new_dev.get("ip_address", "")
                new_host = (new_dev.get("raw_hostname") or new_dev.get("hostname") or "").strip()
                if new_host.lower() == "unknown":
                    new_host = ""

                # Avoid duplicate alerts for the same suspect MAC
                if any(ev.get("suspect_mac") == new_mac for ev in self._sec006_events):
                    continue

                matched_watch = None
                match_reason = None
                auto_enforce = False

                for w_mac, watch in list(self._watchlist.items()):
                    offline_since = watch.get("offline_since")
                    within_window = (offline_since is not None) and ((now - offline_since) <= EVASION_TIMING_WINDOW_SEC)

                    # Check 1: Hostname Signature Match
                    if new_host and watch.get("hostname") and new_host.lower() == watch["hostname"].lower():
                        matched_watch = watch
                        match_reason = f"Hostname signature '{new_host}'"
                        auto_enforce = True
                        break

                    # Check 2: Open Layer 4 Port Signature Match (only if watched device went offline recently)
                    watch_ports = set(watch.get("open_ports") or []) & DISTINCTIVE_SIGNATURE_PORTS
                    if within_window and watch_ports:
                        new_ports = set(_quick_port_fingerprint(new_ip, timeout=0.18))
                        shared_ports = sorted(watch_ports & new_ports)
                        if shared_ports:
                            matched_watch = watch
                            match_reason = f"Layer 4 TCP port signature ({', '.join(map(str, shared_ports))})"
                            auto_enforce = True
                            break

                    # Check 3: Timing Window + Randomized MAC Only (Flag warning with 1-Click Re-Apply)
                    if within_window:
                        matched_watch = watch
                        elapsed_s = int(now - offline_since)
                        match_reason = f"Joined {elapsed_s}s after '{watch['label']}' went offline"
                        auto_enforce = False

                if not matched_watch:
                    continue

                policy_label = (
                    "Block"
                    if matched_watch["mode"] == "block"
                    else f"Guest Mode ({matched_watch['bandwidth_kbps']} Kbps)"
                )

                if auto_enforce:
                    # Transfer enforcement onto the new randomized MAC automatically
                    old_mac = matched_watch["mac_address"]
                    try:
                        self.remove_policy(old_mac, clear_watch=False)
                        self.apply_policy(
                            ip_address=new_ip,
                            mac_address=new_mac,
                            mode=matched_watch["mode"],
                            bandwidth_kbps=matched_watch["bandwidth_kbps"],
                            lan_isolated=matched_watch["lan_isolated"],
                            hostname=new_host or matched_watch.get("hostname") or "Unknown",
                            open_ports=matched_watch.get("open_ports"),
                            watch_evasion=True,
                        )
                        self._watchlist.pop(old_mac, None)
                        self._sec006_events.append({
                            "id": "SEC-006",
                            "type": "critical",
                            "icon": "shield-ban",
                            "title": "SEC-006: MAC Randomization Evasion Blocked",
                            "message": (
                                f"Device '{matched_watch['label']}' rotated to randomized MAC {new_mac} ({new_ip}). "
                                f"Matched via {match_reason}; automatically re-enforced {policy_label}."
                            ),
                            "recommendation": "Active policy has been transferred to the new MAC address automatically.",
                            "watched_mac": new_mac,
                            "suspect_mac": new_mac,
                            "auto_enforced": True,
                            "timestamp": time.strftime("%H:%M:%S"),
                        })
                    except Exception:
                        pass
                else:
                    # Do NOT guess on innocent housemates—surface a 1-click Re-Apply Policy alert
                    self._sec006_events.append({
                        "id": "SEC-006",
                        "type": "warning",
                        "icon": "user-x",
                        "title": "SEC-006: Possible MAC Randomization Evasion",
                        "message": (
                            f"New randomized MAC {new_mac} ({new_ip}) appeared ({match_reason}), "
                            f"without an exact hostname/port match."
                        ),
                        "recommendation": f"Verify if {new_ip} is your target device, then click Re-Apply Policy.",
                        "watched_mac": matched_watch["mac_address"],
                        "suspect_mac": new_mac,
                        "auto_enforced": False,
                        "action": {
                            "type": "reapply_policy",
                            "label": f"Re-Apply {policy_label}",
                            "ip_address": new_ip,
                            "mac_address": new_mac,
                            "mode": matched_watch["mode"],
                            "bandwidth_kbps": matched_watch["bandwidth_kbps"],
                            "lan_isolated": matched_watch["lan_isolated"],
                            "hostname": new_host or matched_watch.get("hostname") or "Unknown",
                            "previous_mac": matched_watch["mac_address"],
                        },
                        "timestamp": time.strftime("%H:%M:%S"),
                    })

            return list(self._sec006_events)

    def dismiss_sec006_event(self, suspect_mac: str) -> None:
        clean = _normalize_mac(suspect_mac)
        with self._lock:
            self._sec006_events = [
                ev for ev in self._sec006_events if ev.get("suspect_mac") != clean
            ]

    # ------------------------------------------------------------------
    # RULE 3: Automatic Rollback on Exit (atexit + SIGINT + SIGTERM)
    # ------------------------------------------------------------------
    def rollback_all(self) -> None:
        with self._lock:
            if self._rolled_back and not self._policies:
                return
            self._rolled_back = True
            policies_snapshot = list(self._policies.values())
            self._policies.clear()
            self._buckets.clear()

        self._stop_event.set()
        if self._sniffer is not None:
            try:
                self._sniffer.stop()
            except Exception:
                pass
            self._sniffer = None

        if policies_snapshot:
            try:
                ctx = self._resolve_network_context()
                for policy in policies_snapshot:
                    self._send_restorative_arp(policy, ctx, bursts=5)
            except Exception:
                pass

        if self._l2_socket is not None:
            try:
                self._l2_socket.close()
            except Exception:
                pass
            self._l2_socket = None


traffic_controller = SurgicalTrafficController()
atexit.register(traffic_controller.rollback_all)


def _install_signal_rollback_handlers() -> None:
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            previous_handler = signal.getsignal(sig)

            def _make_handler(prev):
                def _handler(signum, frame):
                    traffic_controller.rollback_all()
                    if callable(prev):
                        prev(signum, frame)
                    elif prev == signal.SIG_DFL:
                        raise KeyboardInterrupt
                return _handler

            signal.signal(sig, _make_handler(previous_handler))
        except Exception:
            pass


_install_signal_rollback_handlers()