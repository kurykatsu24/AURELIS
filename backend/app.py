import concurrent.futures
import ipaddress
import json
import os
import secrets
import threading
import time
from functools import wraps
from flask import Flask, jsonify, request, Response, stream_with_context
from flask_cors import CORS
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from backend.feature_modules.network_discovery import get_local_network_info, get_cached_network_info, discover_devices
from backend.feature_modules.diagnostics import run_ping, run_traceroute, run_single_probe
from backend.database.db import init_db, log_scan, log_ping, get_recent_scans, get_recent_pings, clear_all_history, get_all_scans_for_export, get_all_pings_for_export, get_latest_scan_devices, get_network_statistics, get_device_registry_map, upsert_device_registry, get_db_connection, get_persistent_inventory, delete_inventory_device, delete_ping_logs_for_ip, has_admin_user, create_admin_user, verify_admin_credentials, update_admin_password
from backend.feature_modules.device_classifier import classify_device
from backend.feature_modules.port_scanner import (
    audit_network_ports, detect_arp_spoofing, scan_host_ports,)
from backend.feature_modules.pdf_exporter import generate_audit_pdf
from backend.feature_modules.pcap_analyzer import analyze_pcap_bytes
from backend.feature_modules.traffic_control import traffic_controller

app = Flask(__name__)
# Enable CORS for all routes so the standalone frontend can access the API
CORS(app)
init_db() # Creates the aurelis.db file and tables if they don't exist

# --- APPLIANCE MODEL AUTHENTICATION & RBAC ---
TOKEN_MAX_AGE_SECONDS = 60 * 60 * 8  # 8-hour admin session
SECRET_KEY_PATH = os.path.join(os.path.dirname(__file__), 'backend', 'database', '.aurelis_secret')

def _load_or_create_secret() -> str:
    os.makedirs(os.path.dirname(SECRET_KEY_PATH), exist_ok=True)
    if os.path.exists(SECRET_KEY_PATH):
        with open(SECRET_KEY_PATH, 'r', encoding='utf-8') as f:
            key = f.read().strip()
            if key:
                return key
    key = secrets.token_hex(32)
    with open(SECRET_KEY_PATH, 'w', encoding='utf-8') as f:
        f.write(key)
    return key

app.config['SECRET_KEY'] = _load_or_create_secret()
_auth_serializer = URLSafeTimedSerializer(app.config['SECRET_KEY'], salt='aurelis-rbac-v1')

def _generate_auth_token(user: dict) -> str:
    return _auth_serializer.dumps({
        "id": user["id"],
        "username": user["username"],
        "role": user["role"]
    })

def _decode_auth_token(token: str) -> dict | None:
    if not token:
        return None
    try:
        data = _auth_serializer.loads(token, max_age=TOKEN_MAX_AGE_SECONDS)
        if data.get("role") == "admin":
            return data
    except (BadSignature, SignatureExpired):
        return None
    return None

def get_current_auth_user() -> dict | None:
    auth_header = (request.headers.get("Authorization") or "").strip()
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        return _decode_auth_token(token)
    return None

def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = get_current_auth_user()
        if not user:
            return jsonify({
                "success": False,
                "error": "Administrator authentication required for this action.",
                "auth_required": True
            }), 401
        if user.get("role") != "admin":
            return jsonify({
                "success": False,
                "error": "Insufficient privileges. Administrator role required."
            }), 403
        return fn(*args, **kwargs)
    return wrapper

@app.route('/api/auth/status', methods=['GET'])
def auth_status():
    """Returns first-boot setup state and active session role."""
    setup_needed = not has_admin_user()
    user = get_current_auth_user()
    if user:
        return jsonify({
            "success": True,
            "setup_required": setup_needed,
            "authenticated": True,
            "role": user["role"],
            "username": user["username"]
        }), 200
    return jsonify({
        "success": True,
        "setup_required": setup_needed,
        "authenticated": False,
        "role": "guest",
        "username": "General User"
    }), 200

@app.route('/api/auth/setup', methods=['POST'])
def auth_setup():
    """One-time first-boot root Admin claim."""
    payload = request.get_json(silent=True) or {}
    username = payload.get("username", "")
    password = payload.get("password", "")
    try:
        user = create_admin_user(username, password)
        token = _generate_auth_token(user)
        return jsonify({
            "success": True,
            "token": token,
            "role": user["role"],
            "username": user["username"]
        }), 201
    except ValueError as err:
        return jsonify({"success": False, "error": str(err)}), 400
    except Exception as exc:
        return jsonify({"success": False, "error": str(exc)}), 500

@app.route('/api/auth/login', methods=['POST'])
def auth_login():
    """Authenticate an Administrator and issue a signed session token."""
    payload = request.get_json(silent=True) or {}
    username = payload.get("username", "")
    password = payload.get("password", "")
    user = verify_admin_credentials(username, password)
    if not user:
        return jsonify({"success": False, "error": "Invalid administrator credentials."}), 401
    token = _generate_auth_token(user)
    return jsonify({
        "success": True,
        "token": token,
        "role": user["role"],
        "username": user["username"]
    }), 200

@app.route('/api/auth/password', methods=['POST'])
@admin_required
def auth_change_password():
    """Allow an authenticated Administrator to rotate their password."""
    user = get_current_auth_user()
    payload = request.get_json(silent=True) or {}
    current_pw = payload.get("current_password", "")
    new_pw = payload.get("new_password", "")
    try:
        updated = update_admin_password(user["username"], current_pw, new_pw)
        if not updated:
            return jsonify({"success": False, "error": "Current password is incorrect."}), 401
        return jsonify({"success": True, "message": "Administrator password updated."}), 200
    except ValueError as err:
        return jsonify({"success": False, "error": str(err)}), 400
# ----------------------------------------------

# --- BACKGROUND SCANNER DAEMON ---
latest_scan_cache = {
    "devices": [],
    "last_scanned": None,
    "is_scanning": False,
    "gateway_health": {"latency": 0.0, "loss": 0.0}
}
cache_lock = threading.Lock()

VIRTUAL_MAC_PREFIXES = ("00:50:56", "00:0c:29", "00:05:69", "08:00:27", "00:15:5d")

def _is_network_connected(net_info: dict, devices: list | None = None) -> bool:
    """Returns False when Wi-Fi/LAN is disconnected or Windows falls back to a virtual-only NIC."""
    local_ip = (net_info.get("local_ip") or "").strip()
    gateway_ip = (net_info.get("gateway_ip") or "").strip()

    if not local_ip or local_ip.startswith("127.") or local_ip.startswith("169.254.") or local_ip == "0.0.0.0":
        return False

    if devices is not None:
        reachable = [d for d in devices if (d.get("status") or "").lower() == "reachable"]
        # Only 1 reachable device which is a VMware/VirtualBox/Hyper-V adapter and no real gateway
        if len(reachable) <= 1:
            if not reachable:
                return False
            only_dev = reachable[0]
            mac = (only_dev.get("mac_address") or "").lower()
            if any(mac.startswith(prefix) for prefix in VIRTUAL_MAC_PREFIXES) and (
                not gateway_ip or gateway_ip == local_ip
            ):
                return False

    return True

def run_scan_cycle():
    """Executes a single asynchronous scan and gateway health check."""
    with cache_lock:
        latest_scan_cache["is_scanning"] = True
    try:
        net_info = get_local_network_info() or get_cached_network_info()
        if not _is_network_connected(net_info):
            with cache_lock:
                latest_scan_cache["devices"] = []
                latest_scan_cache["last_scanned"] = time.time()
                latest_scan_cache["gateway_health"] = {"latency": 0.0, "loss": 100.0}
                latest_scan_cache["network_connected"] = False
            return

        gateway_ip = net_info.get("gateway_ip") or (
            net_info.get("network_cidr", "192.168.1.0/24").split('/')[0].rsplit('.', 1)[0] + '.1'
        )

        # 1 & 2. Run Device Discovery (fast 0.25s ping sweep) and Gateway Health Ping concurrently
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            fut_devices = executor.submit(discover_devices, 0.25)
            fut_ping = executor.submit(run_ping, gateway_ip, 2)
            devices = fut_devices.result()
            # Evaluate MAC Randomization Evasion Watchlist & attach active traffic policies
            traffic_controller.evaluate_evasion_watchlist(devices)
            active_policies = traffic_controller.get_active_policies_map()
            for dev in devices:
                mac_key = (dev.get("mac_address") or "").lower()
                dev["traffic_policy"] = active_policies.get(mac_key)
            ping_res = fut_ping.result()

        connected = _is_network_connected(net_info, devices)
        if not connected:
            with cache_lock:
                latest_scan_cache["devices"] = []
                latest_scan_cache["last_scanned"] = time.time()
                latest_scan_cache["gateway_health"] = {"latency": 0.0, "loss": 100.0}
                latest_scan_cache["network_connected"] = False
            return

        log_scan(devices)
        log_ping(
            ip_address=ping_res.get("target"),
            status=ping_res.get("status"),
            loss=ping_res.get("packet_loss_percent"),
            latency=ping_res.get("avg_latency_ms"),
            probe_method=ping_res.get("probe_method", "ICMP")
        )

        with cache_lock:
            latest_scan_cache["devices"] = devices
            latest_scan_cache["last_scanned"] = time.time()
            latest_scan_cache["gateway_health"] = {
                "latency": ping_res.get("avg_latency_ms", 0.0),
                "loss": ping_res.get("packet_loss_percent", 0.0),
                "probe_method": ping_res.get("probe_method", "ICMP")
            }
            latest_scan_cache["network_connected"] = True
    except Exception as e:
        print(f"Scan error: {e}")
    finally:
        with cache_lock:
            latest_scan_cache["is_scanning"] = False
# ---------------------------------

@app.route('/api/health', methods=['GET'])
def health_check():
    """Phase 1: Simple liveness check to ensure Flask is running."""
    return jsonify({"success": True, "status": "healthy"}), 200

@app.route('/api/network/info', methods=['GET'])
def network_info():
    """Phase 2: Retrieve active outbound IP and CIDR subnet block."""
    try:
        info = get_local_network_info() or get_cached_network_info()
        connected = _is_network_connected(info)
        return jsonify({
            "success": True,
            "connected": connected,
            "local_ip": info.get("local_ip"),
            "network_cidr": info.get("network_cidr"),
            "gateway_ip": info.get("gateway_ip")
        }), 200
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/devices', methods=['GET'])
def get_devices():
    """Phase 4: Return network snapshot and trigger scans synchronously with UI polling."""
    trigger = request.args.get('trigger') == 'true'
    
    with cache_lock:
        is_scanning = latest_scan_cache["is_scanning"]
    
    if trigger and not is_scanning:
        threading.Thread(target=run_scan_cycle, daemon=True).start()
        is_scanning = True
        time.sleep(0.1)

    net_info = get_local_network_info() or get_cached_network_info()
    base_connected = _is_network_connected(net_info)

    with cache_lock:
        cached_devices = latest_scan_cache["devices"] if base_connected else []
        connected = base_connected and latest_scan_cache.get("network_connected", True)
        return jsonify({
            "success": True,
            "network_connected": connected,
            "local_ip": net_info.get("local_ip"),
            "network_cidr": net_info.get("network_cidr"),
            "count": len(cached_devices),
            "devices": cached_devices,
            "gateway_ip": net_info.get("gateway_ip") if connected else None,
            "last_scanned": latest_scan_cache["last_scanned"],
            "gateway_health": latest_scan_cache["gateway_health"] if connected else {"latency": 0.0, "loss": 100.0},
            "is_scanning": latest_scan_cache["is_scanning"] or is_scanning
        }), 200

@app.route('/api/devices/registry', methods=['POST'])
@admin_required
def update_device_registry():
    """Save custom alias, device type override, and trusted status for a MAC address."""
    from flask import request
    data = request.get_json() or {}
    mac_address = (data.get("mac_address") or "").strip().lower()
    if not mac_address:
        return jsonify({"success": False, "error": "Missing mac_address"}), 400

    custom_name = data.get("custom_name")
    device_type = data.get("device_type")
    is_trusted = bool(data.get("is_trusted", False))
    raw_hostname = data.get("raw_hostname")

    try:
        upsert_device_registry(
            mac_address=mac_address,
            custom_name=custom_name,
            device_type=device_type,
            is_trusted=is_trusted,
            last_hostname=raw_hostname if raw_hostname and raw_hostname != "Unknown" else None
        )

        # Update live in-memory scan cache immediately so UI refreshes without waiting for next sweep
        with cache_lock:
            for dev in latest_scan_cache["devices"]:
                if dev.get("mac_address", "").lower() == mac_address:
                    base_host = dev.get("raw_hostname") or dev.get("hostname", "Unknown")
                    dev["custom_name"] = custom_name.strip() if custom_name and custom_name.strip() else None
                    dev["hostname"] = dev["custom_name"] if dev["custom_name"] else base_host
                    dev["is_trusted"] = is_trusted
                    meta = classify_device(mac_address, base_host, dev["custom_name"], device_type)
                    dev["device_type"] = meta["device_type"]
                    dev["vendor"] = meta["vendor"]
                    dev["is_randomized"] = meta["is_randomized"]

        return jsonify({"success": True}), 200
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/diagnostics/ping', methods=['POST'])
def diagnostic_ping():
    """Phase 3: Execute targeted Multi-Tier burst ping diagnostics against a specific IP."""
    data = request.get_json() or {}
    ip_address = (data.get("ip_address") or "").strip()
    count = data.get("count", 4)

    if not ip_address:
        return jsonify({
            "success": False,
            "error": "Missing 'ip_address' in request body."
        }), 400

    try:
        count = max(1, min(int(count), 10))
        result = run_ping(ip_address, count=count)

        log_ping(
            ip_address=result.get("target"),
            status=result.get("status"),
            loss=result.get("packet_loss_percent"),
            latency=result.get("avg_latency_ms"),
            probe_method=result.get("probe_method", "ICMP")
        )

        return jsonify({
            "success": True,
            "data": result
        }), 200
    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500


@app.route('/api/diagnostics/ping/stream', methods=['GET'])
def diagnostic_ping_stream():
    """Continuous Live Ping SSE stream (streams in memory; commits 1 summary row on Stop)."""
    ip_address = (request.args.get("ip_address") or "").strip()
    try:
        ipaddress.ip_address(ip_address)
    except ValueError:
        return jsonify({"success": False, "error": "Invalid target IP address."}), 400

    def event_stream():
        seq = 0
        sent = 0
        received = 0
        rtts = []
        jitter_ms = 0.0
        prev_rtt = None
        last_method = "ICMP"

        while True:
            tick_start = time.monotonic()
            seq += 1
            sent += 1
            probe = run_single_probe(ip_address, timeout=1.0)

            if probe["reachable"] and probe["rtt_ms"] is not None:
                received += 1
                rtt = float(probe["rtt_ms"])
                rtts.append(rtt)
                last_method = probe["probe_method"]
                if prev_rtt is not None:
                    diff = abs(rtt - prev_rtt)
                    jitter_ms = round(jitter_ms + (diff - jitter_ms) / 4.0, 2)
                prev_rtt = rtt
                status = "reachable"
            else:
                rtt = None
                status = "unreachable"

            loss_pct = round(((sent - received) / sent) * 100.0, 1)
            avg_ms = round(sum(rtts) / len(rtts), 1) if rtts else 0.0
            min_ms = round(min(rtts), 1) if rtts else 0.0
            max_ms = round(max(rtts), 1) if rtts else 0.0

            payload = {
                "seq": seq,
                "target": ip_address,
                "status": status,
                "probe_method": last_method if received > 0 else "NONE",
                "rtt_ms": rtt,
                "jitter_ms": jitter_ms,
                "min_latency_ms": min_ms,
                "avg_latency_ms": avg_ms,
                "max_latency_ms": max_ms,
                "packets_sent": sent,
                "packets_received": received,
                "packet_loss_percent": loss_pct,
                "timestamp": time.strftime("%H:%M:%S")
            }
            yield f"data: {json.dumps(payload)}\n\n"

            elapsed = time.monotonic() - tick_start
            sleep_for = max(0.15, 1.0 - elapsed)
            time.sleep(sleep_for)

    headers = {
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no"
    }
    return Response(stream_with_context(event_stream()), headers=headers)


@app.route('/api/diagnostics/ping/commit', methods=['POST'])
def diagnostic_ping_commit():
    """Persists 1 aggregated summary log when a Continuous Live Ping session stops."""
    data = request.get_json(silent=True) or {}
    ip_address = (data.get("ip_address") or "").strip()
    sent = int(data.get("packets_sent", 0))

    if not ip_address or sent <= 0:
        return jsonify({"success": False, "error": "No live ping samples to record."}), 400

    received = int(data.get("packets_received", 0))
    status = "reachable" if received > 0 else "unreachable"
    loss = round(float(data.get("packet_loss_percent", 100.0)), 1)
    avg_lat = round(float(data.get("avg_latency_ms", 0.0)), 1)
    base_method = (data.get("probe_method") or "ICMP").upper()
    tag = f"LIVE-{base_method}" if base_method != "NONE" else "LIVE"

    try:
        log_ping(
            ip_address=ip_address,
            status=status,
            loss=loss,
            latency=avg_lat,
            probe_method=tag
        )
        return jsonify({"success": True}), 200
    except Exception as exc:
        return jsonify({"success": False, "error": str(exc)}), 500


@app.route("/api/diagnostics/ports", methods=["POST"])
def run_port_scan():
    payload = request.get_json(silent=True) or {}
    ip_address = (payload.get("ip_address") or "").strip()
    mode = (payload.get("mode") or "common").strip().lower()

    if mode == "extended" and not get_current_auth_user():
        return jsonify({
            "success": False,
            "error": "Deep port scans (1–1024) require Administrator privileges."
        }), 403

    if not ip_address:
        return jsonify({"success": False, "error": "Target IP address is required."}), 400

    try:
        result = scan_host_ports(ip_address, mode=mode)
        return jsonify({"success": True, "data": result}), 200
    except Exception as exc:
        return jsonify({"success": False, "error": str(exc)}), 500

@app.route('/api/history/scans', methods=['GET'])
def history_scans():
    try:
        scans = get_recent_scans()
        return jsonify({"success": True, "data": scans}), 200
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/history/pings', methods=['GET'])
def history_pings():
    try:
        pings = get_recent_pings()
        return jsonify({"success": True, "data": pings}), 200
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/history/clear', methods=['POST'])
@admin_required
def clear_history():
    try:
        clear_all_history()
        return jsonify({"success": True, "message": "History cleared successfully."}), 200
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route('/api/history/export/scans', methods=['GET'])
def export_scans_csv():
    import csv
    import io
    try:
        scans = get_all_scans_for_export()
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(['Scan ID', 'Timestamp', 'Discovered Devices'])
        for s in scans:
            writer.writerow([s['id'], s['timestamp'], s['discovered_count']])
        
        return Response(
            output.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment;filename=network_scans_history.csv"}
        )
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route('/api/history/export/pings', methods=['GET'])
def export_pings_csv():
    import csv
    import io
    try:
        pings = get_all_pings_for_export()
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(['Timestamp', 'Target IP', 'Status', 'Probe Method', 'Packet Loss (%)', 'Avg Latency (ms)'])
        for p in pings:
            writer.writerow([p['timestamp'], p['ip_address'], p['status'], p.get('probe_method', 'ICMP'), p['packet_loss_percent'], p['avg_latency_ms']])
        
        return Response(
            output.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment;filename=ping_diagnostics_history.csv"}
        )
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

def _compute_security_audit():
    alerts = []
    score = 100

    net_info = get_cached_network_info()
    gateway_ip = net_info.get("gateway_ip")
    subnet = net_info.get("network_cidr", "Unknown")

    with cache_lock:
        devices = list(latest_scan_cache.get("devices", []))

    reachable_ips = [
        d["ip_address"]
        for d in devices
        if d.get("status") == "reachable" and d.get("ip_address")
    ]

    # 1. SEC-001: Unverified / Unrecognized Devices
    unverified = [
        d for d in devices
        if not d.get("is_trusted") and (d.get("hostname") == "Unknown" or d.get("is_randomized"))
    ]
    if unverified:
        sample_ips = ", ".join(d["ip_address"] for d in unverified[:4])
        extra = f" (+{len(unverified) - 4} more)" if len(unverified) > 4 else ""
        alerts.append({
            "id": "SEC-001",
            "type": "warning",
            "icon": "shield-alert",
            "title": "Unrecognized or Randomized Devices Detected",
            "message": f"Found {len(unverified)} unverified host(s) on {subnet}: {sample_ips}{extra}.",
            "recommendation": "Open Device Inventory (or click the Gateway pin on Network Map) to label and mark trusted hardware."
        })
        score -= min(20, len(unverified) * 3)
    else:
        alerts.append({
            "id": "SEC-001",
            "type": "success",
            "icon": "shield-check",
            "title": "All Active Devices Verified",
            "message": "Every discovered host on the subnet is either named or verified in the Trusted Hardware Registry.",
            "recommendation": "Continue auditing new MAC addresses whenever unfamiliar devices join the network."
        })

    # 2. SEC-002: Live ARP Spoofing / Duplicate IP Conflict Check
    arp_conflicts = detect_arp_spoofing()
    if arp_conflicts:
        conflict_desc = "; ".join(
            f"{c['ip_address']} claimed by {', '.join(c['mac_addresses'])}" for c in arp_conflicts
        )
        alerts.append({
            "id": "SEC-002",
            "type": "critical",
            "icon": "siren",
            "title": "ARP Spoofing / IP Address Conflict Detected",
            "message": f"Multiple MAC addresses are responding for the same IP: {conflict_desc}.",
            "recommendation": "Inspect conflicting hosts immediately; enable Dynamic ARP Inspection (DAI) or isolate rogue devices."
        })
        score -= 30
    else:
        alerts.append({
            "id": "SEC-002",
            "type": "success",
            "icon": "check-circle-2",
            "title": "ARP Cache Integrity Verified",
            "message": "No duplicate IP-to-MAC address collisions or ARP spoofing anomalies detected on the local segment.",
            "recommendation": "ARP bindings remain consistent across the active gateway and client nodes."
        })

    # 3. SEC-003: Host-Specific Latency & Packet Loss Attribution
    degraded_hosts = []
    try:
        conn = get_db_connection()
        rows = conn.execute(
            """
            SELECT ip_address,
                   ROUND(AVG(avg_latency_ms), 1) AS mean_lat,
                   ROUND(AVG(packet_loss_percent), 1) AS mean_loss
            FROM ping_logs
            GROUP BY ip_address
            HAVING mean_lat > 100 OR mean_loss > 0
            ORDER BY mean_loss DESC, mean_lat DESC
            LIMIT 3
            """
        ).fetchall()
        conn.close()
        degraded_hosts = [dict(r) for r in rows]
    except Exception:
        degraded_hosts = []

    if degraded_hosts:
        host_summary = ", ".join(
            f"{h['ip_address']} ({h['mean_lat']}ms avg, {h['mean_loss']}% loss)"
            for h in degraded_hosts
        )
        alerts.append({
            "id": "SEC-003",
            "type": "critical" if any(h["mean_loss"] >= 20 for h in degraded_hosts) else "warning",
            "icon": "activity",
            "title": "Host-Level Connectivity Degradation",
            "message": f"Performance anomalies recorded on: {host_summary}.",
            "recommendation": "Check wireless channel interference, weak RSSI signal, or heavy background traffic on the listed host(s)."
        })
        score -= 15

    # 4. SEC-004: Live TCP Open Port & Exposed Service Audit
    port_findings = audit_network_ports(gateway_ip, reachable_ips)
    high_risk_ports = [p for p in port_findings if p["risk"] == "high"]
    med_risk_ports = [p for p in port_findings if p["risk"] == "medium"]

    if high_risk_ports:
        exposed_list = ", ".join(
            f"{p['ip_address']}:{p['port']} ({p['service']})" for p in high_risk_ports[:5]
        )
        alerts.append({
            "id": "SEC-004",
            "type": "critical",
            "icon": "door-open",
            "title": "High-Risk TCP Services Exposed on LAN",
            "message": f"Active TCP socket probe detected sensitive open ports: {exposed_list}.",
            "recommendation": "Disable unencrypted services (Telnet/FTP), restrict SMB/RDP firewall rules, and re-test in Network Diagnostics."
        })
        score -= min(25, len(high_risk_ports) * 10)
    elif med_risk_ports:
        exposed_list = ", ".join(
            f"{p['ip_address']}:{p['port']} ({p['service']})" for p in med_risk_ports[:5]
        )
        alerts.append({
            "id": "SEC-004",
            "type": "warning",
            "icon": "lock-open",
            "title": "Unencrypted Web / RPC Ports Detected",
            "message": f"Open administrative or legacy ports found: {exposed_list}.",
            "recommendation": "Enforce HTTPS (Port 443) for router/device admin panels and disable UPnP if unneeded."
        })
        score -= 10
    else:
        alerts.append({
            "id": "SEC-004",
            "type": "success",
            "icon": "shield",
            "title": "No High-Risk TCP Ports Exposed",
            "message": "Active socket audit found zero exposed Telnet, FTP, SMB, or RDP listeners across scanned hosts.",
            "recommendation": "Keep host firewalls enabled and periodically scan new devices via Network Diagnostics."
        })

    # 5. SEC-005: Gateway & Admin Plane Hardening
    gw_http_open = any(p["is_gateway"] and p["port"] in (80, 8080) for p in port_findings)
    if gateway_ip and gw_http_open:
        alerts.append({
            "id": "SEC-005",
            "type": "info",
            "icon": "key-round",
            "title": "Gateway Admin Interface Accessible via HTTP",
            "message": f"Gateway ({gateway_ip}) responds on unencrypted HTTP, exposing admin logins to local sniffing.",
            "recommendation": "Enable HTTPS-only management on your router and verify default admin credentials have been replaced."
        })
        score -= 5

    # 6. SEC-006: MAC Randomization Evasion Tracking (Active Policy Watchlist)
    sec006_events = traffic_controller.get_status_snapshot().get("sec006_events", [])
    for ev in sec006_events:
        alerts.append(ev)
        score -= 10 if ev.get("auto_enforced") else 5

    score = max(0, min(100, score))
    return score, alerts


@app.route("/api/security/alerts", methods=["GET"])
def security_alerts():
    score, alerts = _compute_security_audit()
    return jsonify({"success": True, "score": score, "data": alerts}), 200


@app.route("/api/reports/export/pdf", methods=["GET"])
def export_pdf_report():
    """Bonus Feature: Download branded PDF Network Diagnostic & Security Report."""
    try:
        net_info = get_cached_network_info()
        with cache_lock:
            devices = list(latest_scan_cache.get("devices", []))
            gw_health = dict(latest_scan_cache.get("gateway_health", {"latency": 0.0, "loss": 0.0}))
        stats = get_network_statistics()
        score, alerts = _compute_security_audit()

        pdf_bytes = generate_audit_pdf(
            net_info=net_info,
            devices=devices,
            stats=stats,
            security_alerts=alerts,
            security_score=score,
            gateway_health=gw_health,
        )
        filename = f"Aurelis_Diagnostic_Report_{int(time.time())}.pdf"
        return Response(
            pdf_bytes,
            mimetype="application/pdf",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )
    except Exception as exc:
        return jsonify({"success": False, "error": str(exc)}), 500


@app.route("/api/pcap/analyze", methods=["POST"])
def analyze_pcap_upload():
    """Bonus Feature: Parse uploaded Wireshark .pcap / .pcapng capture files."""
    if "file" not in request.files:
        return jsonify({"success": False, "error": "No capture file uploaded."}), 400

    uploaded = request.files["file"]
    filename = uploaded.filename or "capture.pcap"
    raw_bytes = uploaded.read()

    if len(raw_bytes) > 25 * 1024 * 1024:
        return jsonify({"success": False, "error": "Capture file exceeds 25 MB limit."}), 400

    try:
        analysis = analyze_pcap_bytes(raw_bytes, filename=filename)
        return jsonify({"success": True, "data": analysis}), 200
    except ValueError as val_err:
        return jsonify({"success": False, "error": str(val_err)}), 400
    except Exception as exc:
        return jsonify({"success": False, "error": f"Failed to parse capture: {exc}"}), 500


@app.route('/api/reports/statistics', methods=['GET'])
def reports_statistics():
    """Phase 7: Network Statistics Aggregation"""
    try:
        stats = get_network_statistics()
        return jsonify({"success": True, "data": stats}), 200
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/reports/trend/<string:ip_address>', methods=['GET'])
def reports_latency_trend_ip(ip_address):
    """Phase 7: Fetch historical ping latencies for a specific target IP."""
    from backend.database.db import get_ping_trend_for_ip
    try:
        pings = get_ping_trend_for_ip(ip_address, limit=25)
        pings.reverse() # Oldest to newest for left-to-right charting
        
        labels = [p['timestamp'] for p in pings]
        latency_data = [p['avg_latency_ms'] for p in pings]
        loss_data = [p['packet_loss_percent'] for p in pings]
        
        return jsonify({
            "success": True, 
            "labels": labels,
            "latency": latency_data,
            "loss": loss_data
        }), 200
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/network/performance', methods=['GET'])
def network_performance_chart():
    """Phase 10: Fetch historical device counts for the Overview line chart."""
    try:
        scans = get_recent_scans(limit=10) # Only pull the last 10
        scans.reverse() # Oldest to newest
        
        # Return the full raw timestamp string, frontend will parse it
        labels = [s['timestamp'] for s in scans]
        data = [s['discovered_count'] for s in scans]
        
        return jsonify({
            "success": True, 
            "labels": labels,
            "data": data
        }), 200
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route("/api/diagnostics/traceroute", methods=["POST"])
def diagnostic_traceroute():
    """Phase C: Execute hop-by-hop path traceroute to a LAN IP or external host."""
    payload = request.get_json(silent=True) or {}
    target = (payload.get("target") or "").strip()
    max_hops = payload.get("max_hops", 15)

    if not target:
        return jsonify({"success": False, "error": "Target IP address or domain is required."}), 400

    try:
        result = run_traceroute(target, max_hops=max_hops)
        if result.get("error"):
            return jsonify({"success": False, "error": result["error"]}), 400
        return jsonify({"success": True, "data": result}), 200
    except Exception as exc:
        return jsonify({"success": False, "error": str(exc)}), 500

@app.route('/api/devices/inventory', methods=['GET'])
def api_get_persistent_inventory():
    try:
        devices = get_persistent_inventory()
        return jsonify({"success": True, "devices": devices})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route('/api/devices/inventory/<path:mac_address>', methods=['DELETE'])
@admin_required
def api_delete_inventory_device(mac_address):
    try:
        delete_inventory_device(mac_address)
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route('/api/reports/statistics/<path:ip_address>', methods=['DELETE'])
@admin_required
def api_delete_host_statistics(ip_address):
    try:
        deleted = delete_ping_logs_for_ip(ip_address)
        return jsonify({"success": True, "deleted_count": deleted})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/traffic/status", methods=["GET"])
def traffic_status():
    """Return active single-host policies, evasion watchlist, and SEC-006 alerts."""
    return jsonify({"success": True, **traffic_controller.get_status_snapshot()}), 200


@app.route("/api/traffic/policy", methods=["POST"])
@admin_required
def set_traffic_policy():
    """Apply Single-Host Block or Router Guest Mode (Token-Bucket QoS + LAN Isolation)."""
    payload = request.get_json(silent=True) or {}
    ip_address = (payload.get("ip_address") or "").strip()
    mac_address = (payload.get("mac_address") or "").strip().lower()
    mode = (payload.get("mode") or "block").strip().lower()
    bandwidth_kbps = int(payload.get("bandwidth_kbps") or 512)
    lan_isolated = bool(payload.get("lan_isolated", False))
    hostname = (payload.get("hostname") or "Unknown").strip()
    previous_mac = (payload.get("previous_mac") or "").strip().lower()

    if not ip_address:
        return jsonify({"success": False, "error": "Target IP address is required."}), 400

    try:
        if previous_mac and previous_mac != mac_address:
            traffic_controller.remove_policy(previous_mac, clear_watch=True)
        if mac_address:
            traffic_controller.dismiss_sec006_event(mac_address)

        record = traffic_controller.apply_policy(
            ip_address=ip_address,
            mac_address=mac_address or None,
            mode=mode,
            bandwidth_kbps=bandwidth_kbps,
            lan_isolated=lan_isolated,
            hostname=hostname,
        )

        # Immediately update in-memory cache so UI reflects policy without waiting for next scan
        with cache_lock:
            for dev in latest_scan_cache["devices"]:
                if (dev.get("mac_address") or "").lower() == record["mac_address"]:
                    dev["traffic_policy"] = record

        return jsonify({"success": True, "policy": record}), 200
    except ValueError as guard_err:
        return jsonify({"success": False, "error": str(guard_err)}), 403
    except Exception as exc:
        return jsonify({"success": False, "error": str(exc)}), 500


@app.route("/api/traffic/policy/<path:mac_address>", methods=["DELETE"])
@admin_required
def delete_traffic_policy(mac_address):
    """Unblock or disable Guest Mode and send immediate restorative ARP packets."""
    try:
        clean_mac = mac_address.strip().lower()
        traffic_controller.remove_policy(clean_mac, clear_watch=True)
        with cache_lock:
            for dev in latest_scan_cache["devices"]:
                if (dev.get("mac_address") or "").lower() == clean_mac:
                    dev["traffic_policy"] = None
        return jsonify({"success": True}), 200
    except Exception as exc:
        return jsonify({"success": False, "error": str(exc)}), 500
        

if __name__ == '__main__':
    app.run(host='127.0.0.1', port=5000, debug=True, use_reloader=False)