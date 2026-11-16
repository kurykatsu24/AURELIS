import threading
import time
from flask import Flask, jsonify
from flask_cors import CORS
from backend.feature_modules.network_discovery import get_local_network_info, discover_devices
from backend.feature_modules.diagnostics import run_ping
from backend.database.db import init_db, log_scan, log_ping, get_recent_scans, get_recent_pings, clear_all_history, get_all_scans_for_export, get_all_pings_for_export, get_latest_scan_devices, get_network_statistics, get_device_registry_map, upsert_device_registry
from backend.feature_modules.device_classifier import classify_device

app = Flask(__name__)
# Enable CORS for all routes so the standalone frontend can access the API
CORS(app)
init_db() # Creates the aurelis.db file and tables if they don't exist

# --- BACKGROUND SCANNER DAEMON ---
latest_scan_cache = {
    "devices": [],
    "last_scanned": None,
    "is_scanning": False,
    "gateway_health": {"latency": 0.0, "loss": 0.0}
}
cache_lock = threading.Lock()

def run_scan_cycle():
    """Executes a single asynchronous scan and gateway health check."""
    with cache_lock:
        latest_scan_cache["is_scanning"] = True
    try:
        # 1. Device Discovery
        devices = discover_devices(timeout=1.0)
        log_scan(devices)
        
        # 2. Gateway Health Ping (Provides lightweight latency/loss metrics for the Overview tab)
        net_info = get_local_network_info()
        gateway_ip = net_info.get("gateway_ip") or (net_info.get("network_cidr", "192.168.1.0/24").split('/')[0].rsplit('.', 1)[0] + '.1')
        
        ping_res = run_ping(gateway_ip, count=2) # Only 2 packets to prevent network strain
        log_ping(
            ip_address=ping_res.get("target"),
            status=ping_res.get("status"),
            loss=ping_res.get("packet_loss_percent"),
            latency=ping_res.get("avg_latency_ms")
        )

        with cache_lock:
            latest_scan_cache["devices"] = devices
            latest_scan_cache["last_scanned"] = time.time()
            latest_scan_cache["gateway_health"] = {
                "latency": ping_res.get("avg_latency_ms", 0.0),
                "loss": ping_res.get("packet_loss_percent", 0.0)
            }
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
        info = get_local_network_info()
        return jsonify({
            "success": True,
            "local_ip": info.get("local_ip"),
            "network_cidr": info.get("network_cidr"),
            "gateway_ip": info.get("gateway_ip")
        }), 200
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/devices', methods=['GET'])
def get_devices():
    """Phase 4: Return network snapshot and trigger scans synchronously with UI polling."""
    from flask import request
    
    # Listen for the frontend dictating a new scan cycle
    trigger = request.args.get('trigger') == 'true'
    
    with cache_lock:
        is_scanning = latest_scan_cache["is_scanning"]
    
    # Spawn the scanner thread ONLY if requested and not already running
    if trigger and not is_scanning:
        threading.Thread(target=run_scan_cycle, daemon=True).start()
        is_scanning = True
        time.sleep(0.1) # Brief pause to allow the lock to engage

    net_info = get_local_network_info()
    with cache_lock:
        return jsonify({
            "success": True,
            "count": len(latest_scan_cache["devices"]),
            "devices": latest_scan_cache["devices"],
            "gateway_ip": net_info.get("gateway_ip"),
            "last_scanned": latest_scan_cache["last_scanned"],
            "gateway_health": latest_scan_cache["gateway_health"],
            "is_scanning": latest_scan_cache["is_scanning"] or is_scanning
        }), 200

@app.route('/api/devices/registry', methods=['POST'])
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
    """Phase 3: Execute targeted ICMP ping diagnostics against a specific IP."""
    from flask import request
    data = request.get_json() or {}
    ip_address = data.get("ip_address")
    count = data.get("count", 4)

    if not ip_address:
        return jsonify({
            "success": False,
            "error": "Missing 'ip_address' in request body."
        }), 400

    try:
        # Enforce reasonable packet count limits to prevent abuse/timeouts
        count = max(1, min(int(count), 10))
        result = run_ping(ip_address, count=count)

        # Log the ping test to the SQLite database
        log_ping(
            ip_address=result.get("target"),
            status=result.get("status"),
            loss=result.get("packet_loss_percent"),
            latency=result.get("avg_latency_ms")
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
    from flask import Response
    try:
        scans = get_all_scans_for_export()
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(['Scan ID', 'Timestamp', 'Discovered Count'])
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
    from flask import Response
    try:
        pings = get_all_pings_for_export()
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(['Timestamp', 'Target IP', 'Status', 'Packet Loss (%)', 'Avg Latency (ms)'])
        for p in pings:
            writer.writerow([p['timestamp'], p['ip_address'], p['status'], p['packet_loss_percent'], p['avg_latency_ms']])
        
        return Response(
            output.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment;filename=ping_diagnostics_history.csv"}
        )
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/security/alerts', methods=['GET'])
def security_alerts():
    """Phase 6: Automated Security & Health Rule Engine"""
    try:
        devices = get_latest_scan_devices()
        pings = get_recent_pings(limit=10)
        
        # Determine Gateway IP for contextual rules
        net_info = get_local_network_info()
        gateway_ip = net_info.get("network_cidr", "192.168.1.0/24").split('/')[0]
        gateway_ip = gateway_ip.rsplit('.', 1)[0] + '.1'
        
        alerts = []
        
        # 1. Unrecognized Devices Check (Excludes user-trusted or custom-named devices)
        by_mac, _ = get_device_registry_map()
        unverified_unknowns = []
        for d in devices:
            mac = (d.get('mac_address') or '').lower()
            reg = by_mac.get(mac, {})
            is_trusted = bool(reg.get('is_trusted')) or bool(reg.get('custom_name'))
            if d.get('hostname', 'Unknown') == 'Unknown' and not is_trusted:
                unverified_unknowns.append(d)

        if unverified_unknowns:
            alerts.append({
                "id": "SEC-001", "type": "warning", "icon": "shield-alert",
                "title": "Unrecognized Devices on Network",
                "message": f"Detected {len(unverified_unknowns)} unverified device(s) with unresolved hostnames.",
                "recommendation": "Open Device Inventory (or click the Router pin in Network Map) and click the edit/trust icon next to any device to assign a recognizable name and mark trusted hardware."
            })
            
        # 2. Unreachable Hosts (Minimum Requirement)
        unreachable_count = sum(1 for d in devices if d.get('status') in ['unreachable', 'offline', 'error'])
        if unreachable_count > 0:
            alerts.append({
                "id": "SEC-002", "type": "info", "icon": "wifi-off",
                "title": "Unreachable Hosts Detected",
                "message": f"{unreachable_count} previously discovered device(s) are currently unreachable.",
                "recommendation": "If these devices should be active, verify their power state. Otherwise, they may be battery-saving mobile devices."
            })
            
        # 3. Weak Connectivity Alerts (Minimum Requirement)
        high_latency = [p for p in pings if p.get('avg_latency_ms', 0) > 100 or p.get('packet_loss_percent', 0) > 0]
        if high_latency:
            alerts.append({
                "id": "SEC-003", "type": "critical", "icon": "activity",
                "title": "Weak Connectivity Alert",
                "message": "Detected latency over 100ms or packet loss in recent diagnostic tests.",
                "recommendation": "Check for bandwidth hogs, ISP throttling, or excessive wireless interference."
            })
            
        # 4. Basic Firewall Recommendations (Minimum Requirement)
        alerts.append({
            "id": "SEC-004", "type": "warning", "icon": "lock",
            "title": "Basic Firewall Configuration",
            "message": f"AURELIS detects you are operating on the {net_info.get('network_cidr')} subnet.",
            "recommendation": "Ensure your router's SPI (Stateful Packet Inspection) firewall is active and UPnP is disabled to prevent unauthorized external access."
        })
        
        # 5. Password Security Reminders (Minimum Requirement)
        common_gateways = ["192.168.1.1", "192.168.0.1", "10.0.0.1", "192.168.86.1"]
        if gateway_ip in common_gateways:
            alerts.append({
                "id": "SEC-005", "type": "info", "icon": "key",
                "title": "Password Security Reminder",
                "message": f"Your gateway IP ({gateway_ip}) is a common factory default.",
                "recommendation": "Ensure you have changed the default admin password on your router, and consider updating your Wi-Fi password if it hasn't been changed recently."
            })
            
        # Clean bill of health fallback
        if not alerts:
            alerts.append({
                "id": "SEC-OK", "type": "success", "icon": "shield-check",
                "title": "Network Secure",
                "message": "No immediate security vulnerabilities or performance anomalies detected.",
                "recommendation": "Continue standard baseline monitoring."
            })
            
        return jsonify({"success": True, "data": alerts}), 200
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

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

if __name__ == '__main__':
    # Run the server on port 5000 with debug mode enabled for development
    app.run(debug=True, host='127.0.0.1', port=5000)