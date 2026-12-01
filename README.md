# AURELIS — Automated Real-Time LAN Intelligence System

**AURELIS** (*derived from Latin `aureus`, meaning golden/luminous*) is a local network intelligence, diagnostics, and active defense appliance built with Python/Flask, Scapy/Npcap, SQLite, and a Vanilla JS + Three.js WebGL interface.

Modern home and small-to-medium local area networks (LANs) often suffer from blind spots: ephemeral mobile devices with randomized MAC addresses, ping-blocking endpoints, unmonitored open TCP services, and transient latency spikes that go undiagnosed with manual CLI tools (`ping`, `arp`, `tracert`). AURELIS unifies passive asset discovery, multi-tier reachability probing, Wireshark `.pcap`/`.pcapng` frame inspection, automated threat modeling, and surgical Layer 2 traffic containment into a single self-hosted dashboard.

---

## 1. System Architecture & Technology Stack

AURELIS follows a decoupled **client-server REST + Server-Sent Events (SSE)** architecture:

```
+-------------------------------------------------------------------------+
|                    Frontend SPA (Vanilla JS / HTML5 / CSS3)             |
|  - Tech Noir & Luxury Light UI, Chart.js Analytics, 2D Dither Canvas    |
|  - Three.js Isometric 3D Topology (topology3d.js)                       |
|  - Bearer Token RBAC Session + Fetch/EventSource API Client (main.js)   |
+------------------------------------+------------------------------------+
                                     | HTTP/JSON + SSE (127.0.0.1:5000)
+------------------------------------v------------------------------------+
|                      Flask REST & Streaming API (app.py)                |
|  - CORS-enabled endpoints, Bearer Auth (itsdangerous + scrypt)          |
|  - Async Background Scanner (run_scan_cycle) + Thread-Safe Scan Cache   |
+------+-----------------------------+-----------------------------+------+
       |                             |                             |
       v                             v                             v
+--------------+           +-------------------+         +----------------+
| Feature      |           | Traffic Control   |         | SQLite WAL     |
| Modules      |           | (Scapy / Npcap)   |         | (aurelis.db)   |
| - Discovery  |           | - Unicast ARP     |         | - Scans        |
| - Ping/Trace |           | - Token-Bucket    |         | - History      |
| - Port Scan  |           |   Guest QoS       |         | - Ping Logs    |
| - PCAP/PDF   |           | - SEC-006 Watch   |         | - Registry/RBAC|
+--------------+           +-------------------+         +----------------+
```

### Technology Stack

| Layer | Technologies & Libraries |
| :--- | :--- |
| **Backend API & Concurrency** | Python 3, Flask, `flask-cors`, `concurrent.futures.ThreadPoolExecutor`, `threading` |
| **Networking & Packet Engine** | Python Standard Library (`socket`, `subprocess`, `ipaddress`, `struct`), **Scapy** + **Npcap** (Layer 2 raw sockets & `AsyncSniffer`) |
| **Database & Persistence** | **SQLite 3** in Write-Ahead Logging (`WAL`) mode via `backend/database/db.py` |
| **Security & Cryptography** | `werkzeug.security` (`scrypt` password hashing), `itsdangerous` (`URLSafeTimedSerializer` signed Bearer tokens), `secrets` |
| **Reporting & Export** | `fpdf2==2.9.0` (A4 PDF audit generation), Python `csv` / `io` |
| **Frontend UI & Graphics** | Semantic HTML5, CSS3 (Glassmorphism + Tech Noir palette), Vanilla ES6+ JavaScript, **Three.js (r128)**, **Tween.js (18.6.4)**, **Chart.js**, **Lucide Icons** |

---

## 2. Database Schema & Persistence Model

All persistent state is stored in `backend/database/aurelis.db` and managed through `backend/database/db.py`. Every connection opened via `get_db_connection()` configures SQLite for safe concurrent background scanning and frontend polling:

* `PRAGMA journal_mode = WAL;` — Allows non-blocking concurrent reads while background scan threads write.
* `PRAGMA synchronous = NORMAL;` — Balances durability and write throughput.
* `PRAGMA foreign_keys = ON;` — Enforces referential integrity across scan snapshots.
* `timeout = 5.0` — Prevents `database is locked` errors under burst writes.

### Tables

1. **`network_scans`** (`schema.sql`)
   * `id` (`INTEGER PRIMARY KEY AUTOINCREMENT`)
   * `timestamp` (`DATETIME DEFAULT CURRENT_TIMESTAMP`)
   * `discovered_count` (`INTEGER`)
   * **Role:** Records each completed discovery sweep for historical audit logs and the Overview performance chart.

2. **`device_history`** (`schema.sql`)
   * `id` (`INTEGER PRIMARY KEY AUTOINCREMENT`)
   * `scan_id` (`INTEGER`, `FOREIGN KEY(scan_id) REFERENCES network_scans(id)`)
   * `ip_address` (`TEXT`), `mac_address` (`TEXT`), `hostname` (`TEXT`), `status` (`TEXT`)
   * **Role:** Stores per-scan host snapshots. `get_persistent_inventory()` uses a `ROW_NUMBER() OVER (PARTITION BY LOWER(mac_address) ORDER BY id DESC)` window query joined with `device_registry` to maintain a persistent hardware inventory across scans.

3. **`ping_logs`** (`schema.sql` + safe `init_db()` migration)
   * `id` (`INTEGER PRIMARY KEY AUTOINCREMENT`)
   * `timestamp` (`DATETIME DEFAULT CURRENT_TIMESTAMP`)
   * `ip_address` (`TEXT`), `status` (`TEXT`), `packet_loss_percent` (`REAL`), `avg_latency_ms` (`REAL`)
   * `probe_method` (`TEXT DEFAULT 'ICMP'`) — Dynamically migrated via `PRAGMA table_info(ping_logs)` to record `ICMP`, `TCP`, `ARP`, `LIVE-ICMP`, `LIVE-TCP`, or `LIVE-ARP`.
   * **Role:** Feeds host performance statistics (`get_network_statistics()`, analyzing the latest 50 samples per IP) and per-host trend charts (`get_ping_trend_for_ip()`).

4. **`device_registry`** (`db.py:init_db()`)
   * `mac_address` (`TEXT PRIMARY KEY`), `custom_name` (`TEXT`), `device_type` (`TEXT`), `is_trusted` (`INTEGER DEFAULT 0`), `last_hostname` (`TEXT`), `updated_at` (`DATETIME DEFAULT CURRENT_TIMESTAMP`)
   * **Role:** Stores user-assigned labels, category overrides, and trusted hardware flags (used to resolve `SEC-001` alerts and carry over aliases across MAC rotations).

5. **`users`** (`db.py:init_db()`)
   * `id` (`INTEGER PRIMARY KEY AUTOINCREMENT`), `username` (`TEXT UNIQUE NOT NULL`), `password_hash` (`TEXT NOT NULL`), `role` (`TEXT NOT NULL DEFAULT 'admin'`), `created_at`, `updated_at`
   * **Role:** Persists the single root Administrator account credentials.

---

## 3. Core Backend Engines & Security Mechanisms

### Multi-Tier Host Discovery & Reachability (`network_discovery.py`, `diagnostics.py`)
Standard ICMP-only scanners miss smartphones in Wi-Fi sleep mode or hosts with ICMP firewalls. AURELIS implements a **3-tier reachability pipeline** (without cross-layer averaging):
1. **Tier 1 — Layer 3 ICMP Echo:** Runs bounded concurrent `ping` sweeps (`MAX_CONCURRENT_PINGS = 48`, `timeout=0.25s`) across the detected `/24` subnet.
2. **Tier 2 — Layer 4 TCP SYN Wake Probe:** For hosts that do not reply to ICMP, `_tcp_probe_host()` probes common wake/service ports (`80, 443, 445, 5353, 62078`). Both a SYN-ACK (`0`) and an active RST (`61, 111, 10061`) prove the IP stack is awake and force OS ARP resolution.
3. **Tier 3 — Layer 2 OS ARP Cache:** `get_arp_table()` parses `arp -a` across Windows and macOS/Linux formats. Uncached hostnames are resolved concurrently via Reverse DNS (`socket.gethostbyaddr`) and Windows NetBIOS (`nbtstat -A`) bounded by `concurrent.futures.wait(..., timeout=0.8)` and backed by an in-memory TTL cache (`_hostname_cache`) plus SQLite `device_registry` reuse.

`diagnostics.py` exposes `run_ping()` (multi-tier burst diagnostics) and `run_single_probe()` (used by the 1-second Continuous Live Ping SSE stream).

### Device Classification & Randomized MAC Detection (`device_classifier.py`)
`classify_device()` categorizes every discovered host into `mobile`, `laptop`, `iot`, `other`, or `randomized` using a 5-step priority chain:
1. **IEEE 802 LAA Check (`is_randomized_mac`):** Inspects the second hex character of the first MAC octet (`2`, `6`, `a`, or `e`) to flag locally administered / randomized MAC addresses.
2. **Explicit User Override:** Applies manual category overrides from `device_registry`.
3. **Keyword Rules:** Matches custom aliases and resolved hostnames against curated `KEYWORD_RULES`.
4. **OUI Vendor Lookup:** Maps the first 3 octets against `OUI_CATEGORIES` (Apple, Samsung, Xiaomi, Intel, Dell, Lenovo, Espressif, Raspberry Pi, consoles, printers, etc.).
5. **Fallbacks:** Unresolved randomized MACs render as green-aqua pyramids (`randomized`); others default to `mobile`.

### Active Traffic Control & Evasion Defense (`traffic_control.py`)
`SurgicalTrafficController` provides active Layer 2 containment using Scapy/Npcap with strict infrastructure guardrails:
* **Strict Unicast-Only ARP Redirects:** `_build_unicast_redirect_frames()` sends unicast Ethernet frames addressed *only* to the target device MAC and the gateway MAC—never to `ff:ff:ff:ff:ff:ff`.
* **Infrastructure Guardrails (`_validate_target_guardrails`):** Blocks targeting broadcast/multicast MACs, loopback/link-local/out-of-subnet IPs, the Gateway/Router, or the AURELIS host machine itself.
* **Single-Host Block Mode:** Intercepts target-to-gateway traffic without forwarding, isolating the host.
* **Router Guest Mode (Token-Bucket QoS + LAN Isolation):** Captures target traffic via Scapy `AsyncSniffer` (`ip and (host ...)`), enforces optional **LAN Isolation** (dropping peer-to-peer subnet traffic while permitting gateway/WAN routing), and throttles throughput using a thread-safe byte-level `TokenBucket` (`64` Kbps minimum, 1-second burst capacity) before Layer 2 forwarding.
* **MAC Randomization Evasion Watchlist (`SEC-006`):** Captures a Layer 4 TCP port fingerprint (`SIGNATURE_PROBE_PORTS`) when a device is blocked or throttled. If that device disappears and a new randomized MAC joins within `EVASION_TIMING_WINDOW_SEC` (`120s`), AURELIS automatically transfers the policy on an exact hostname or distinctive port signature match, or surfaces a 1-click **Re-Apply Policy** alert.
* **Automatic Rollback:** Registered via `atexit`, `SIGINT`, and `SIGTERM` to transmit 5 restorative ARP bursts on exit.

### TCP Port Scanner & Layer 3 Traceroute (`port_scanner.py`, `diagnostics.py`)
* **TCP Port & Service Scanner (`scan_host_ports`):** Supports **Quick Audit** (17 high-impact ports in `COMMON_PORTS` with `20` workers) and **Deep Scan** (ports `1–1024` with `100` workers, Admin-only), performing lightweight non-intrusive banner grabbing (`_grab_banner`) and risk tagging (`high`, `medium`, `low`).
* **Security Audit Helpers:** `audit_network_ports()` sweeps up to 8 reachable hosts across 8 sensitive ports for `SEC-004`/`SEC-005`, while `detect_arp_spoofing()` inspects `arp -a` for multi-MAC IP conflicts (`SEC-002`).
* **Hop-by-Hop Traceroute (`run_traceroute`):** Executes numeric `tracert -d` (Windows) or `traceroute -n` (Unix) up to 30 hops, parsing RTT samples and classifying each hop (`Local Gateway`, `Private / ISP Core`, `Public WAN`, `Destination`, or `ICMP Filtered / Timeout`).

### Native Wireshark Capture Analyzer & PDF Exporter (`pcap_analyzer.py`, `pdf_exporter.py`)
* **`.pcap` / `.pcapng` Decoder (`analyze_pcap_bytes`):** Pure-Python `struct`-based parser supporting little/big-endian `.pcap` (microsecond and nanosecond), `.cap`, and `.pcapng` (IDB, EPB, OPB, SPB) up to 25 MB across Ethernet II (with 802.1Q VLAN), Npcap/BSD Loopback, Raw IP, Linux SLL/SLL2, and 802.11 headers. Decodes IPv4, IPv6, ARP, TCP (flags, window size, retransmissions, ZeroWindow), UDP, QUIC, DNS, and TLS ClientHello SNI, and flags SYN bursts (`>= 15` unanswered SYNs) and cleartext Telnet/FTP/HTTP traffic.
* **PDF Report Generator (`generate_audit_pdf`):** Uses `fpdf2` to render a branded A4 PDF containing the Executive Summary, Security Audit Findings, Discovered Device Inventory, and Historical Ping Statistics.

---

## 4. Two-Tier Role-Based Access Control (RBAC) & Authentication

AURELIS implements an **Appliance Security Model** separating passive observation from network-altering operations:

1. **First-Boot Root Claim (`/api/auth/setup`):** On initial launch before any `admin` row exists in `users`, `GET /api/auth/status` returns `setup_required: true`. The first user claims the root Administrator account (`username >= 3 chars`, `password >= 6 chars`).
2. **Cryptographic Hashing & Session Persistence:** Passwords are hashed using `werkzeug.security.generate_password_hash()` (scrypt) and verified with `check_password_hash()`. Authenticated sessions receive an `itsdangerous.URLSafeTimedSerializer` Bearer token signed with a persistent 256-bit secret stored in `backend/database/.aurelis_secret` (`TOKEN_MAX_AGE_SECONDS = 28800` / 8 hours).
3. **Password Rotation:** Authenticated Administrators can rotate their password via `POST /api/auth/password`.
4. **Privilege Boundaries:**
   * **General User (Read-Only / Guest):** Can view all dashboards, run passive network scans (`GET /api/devices`), run standard ICMP/TCP/ARP pings, Quick 17-port audits, Traceroutes, `.pcap` analysis, and export CSV/TXT/PDF reports.
   * **Administrator (`@admin_required`):** Required for mutating persistent state or executing active network defense—editing/trusting devices in the registry, deleting inventory or host statistics, clearing database history, running Deep Port Scans (`1–1024`), applying/removing ARP traffic policies, and rotating admin credentials.

---

## 5. REST API Reference

| Method | Endpoint | Required Role | Purpose |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/auth/status` | General User | Returns first-boot `setup_required` flag and current session role (`guest` / `admin`). |
| `POST` | `/api/auth/setup` | Public (1st Boot) | Creates the initial root Administrator account and returns a signed Bearer token. |
| `POST` | `/api/auth/login` | Public | Authenticates Administrator credentials and issues an 8-hour Bearer token. |
| `POST` | `/api/auth/password` | **Administrator** | Verifies current password and updates Administrator credentials. |
| `GET` | `/api/health` | General User | Simple liveness check returning `{"status": "healthy"}`. |
| `GET` | `/api/network/info` | General User | Returns local IP, `/24` CIDR subnet, gateway IP, and NIC connectivity status. |
| `GET` | `/api/devices` | General User | Returns cached device snapshot & gateway health; `?trigger=true` starts async `run_scan_cycle()`. |
| `POST` | `/api/devices/registry` | **Administrator** | Saves custom alias, device type override, and trusted status for a MAC address. |
| `GET` | `/api/devices/inventory` | General User | Returns persistent cross-scan hardware inventory from SQLite. |
| `DELETE` | `/api/devices/inventory/<mac_address>` | **Administrator** | Removes a device from `device_history` and `device_registry`. |
| `POST` | `/api/diagnostics/ping` | General User | Executes multi-tier burst ping (`count` 1–10) and logs the result to `ping_logs`. |
| `GET` | `/api/diagnostics/ping/stream` | General User | Streams live 1-second Server-Sent Events (SSE) probe RTT, jitter, and loss metrics. |
| `POST` | `/api/diagnostics/ping/commit` | General User | Commits 1 aggregated `LIVE-*` summary row to `ping_logs` when live ping stops. |
| `POST` | `/api/diagnostics/ports` | General / **Admin** (`extended`) | Scans target TCP ports (`common` 17 ports or **Admin-only** `extended` 1–1024). |
| `POST` | `/api/diagnostics/traceroute` | General User | Runs cross-platform numeric hop-by-hop Layer 3 traceroute (1–30 hops). |
| `GET` | `/api/history/scans` | General User | Returns the 15 most recent network scan records. |
| `GET` | `/api/history/pings` | General User | Returns the 15 most recent ping diagnostic log entries. |
| `POST` | `/api/history/clear` | **Administrator** | Clears all scan, device history, and ping log tables and resets ID sequences. |
| `GET` | `/api/history/export/scans` | General User | Exports all recorded network scans as `network_scans_history.csv`. |
| `GET` | `/api/history/export/pings` | General User | Exports all ping diagnostic logs as `ping_diagnostics_history.csv`. |
| `GET` | `/api/security/alerts` | General User | Evaluates `SEC-001`–`SEC-006` rules and returns posture score (`/100`) and alerts. |
| `GET` | `/api/reports/export/pdf` | General User | Generates and downloads a branded A4 PDF diagnostic & security audit report. |
| `POST` | `/api/pcap/analyze` | General User | Parses an uploaded `.pcap`/`.pcapng`/`.cap` capture (≤ 25 MB) and returns traffic analytics. |
| `GET` | `/api/reports/statistics` | General User | Returns aggregated latency & packet loss stats (latest 50 pings per IP). |
| `DELETE` | `/api/reports/statistics/<ip_address>` | **Administrator** | Deletes all `ping_logs` records for a specific target IP. |
| `GET` | `/api/reports/trend/<ip_address>` | General User | Returns the last 25 ping samples for a target IP for trend charts. |
| `GET` | `/api/network/performance` | General User | Returns the last 10 scan device counts and timestamps for the Overview chart. |
| `GET` | `/api/traffic/status` | General User | Returns Scapy readiness, active traffic policies, evasion watchlist, and `SEC-006` alerts. |
| `POST` | `/api/traffic/policy` | **Administrator** | Enforces Single-Host Block or Router Guest Mode (Token-Bucket QoS + LAN Isolation). |
| `DELETE` | `/api/traffic/policy/<mac_address>` | **Administrator** | Removes an active traffic policy and transmits restorative unicast ARP frames. |

---

## 6. Frontend Interface & Feature Modules

The AURELIS dashboard is built as a single-page application (`frontend/index.html`, `frontend/css/style.css`, `frontend/js/main.js`) styled in a **Luxury Tech Noir** dark palette (`#08090C` base, `#EA7B94` rose-pink accents, `#51A7F8` ice-blue online telemetry, `Unbounded` headings, and `Space Mono` monospace data), with a full **Luxury Light** theme toggle (`[data-theme="light"]`).

### Visual FX & Top Telemetry Bar
* **Background & Pointer FX (`cursor-dither-fx.js`):** Renders a pre-softened multi-lobe `.atmospheric-glow` behind a `dpr = 1` 2D `<canvas id="aurelis-dither-layer">` that masks a stationary `10×10` alternating `+` checkerboard inside an offscreen-cached organic water-blob stamp, stopping `requestAnimationFrame` automatically once the cursor settles. Includes a bell-curve scroll progress indicator (`#scroll-bell-marker`) on the right edge.
* **Top Navigation Bar:** Displays the active subnet & host IP (`SUBNET: <CIDR> (HOST: <IP>)`), Light/Dark theme toggle (`#theme-toggle`), RBAC role badge (`GENERAL USER` or `ADMIN • <username>`), Login/Logout button (`#auth-nav-btn`), live NIC connectivity dot, and `Last Scan` timestamp.

### Navigation Sections

1. **Overview (`#overview`)**
   * **KPI Metric Cards:** `Discovered Devices`, `Reachable Devices`, `Average Latency` (router gateway RTT), and `Packet Loss`.
   * **Network Performance Chart:** Chart.js line chart with `neonGlowPlugin` tracking discovered device counts across the last 10 scans and pushing live scan updates.
   * **Device Status Semi-Donut:** 180-degree doughnut chart displaying live `Reachable` vs. `Unreachable` counts with dynamically positioned floating glass labels.
   * **Recent Activity & Discovered Devices Preview:** Real-time scan event feed and a top-10 live device table showing device type icons, reachability tiers (`ICMP`, `TCP`, `ARP`), `TRUSTED` / `BLOCKED` / `GUEST` pills, and an Admin `Verify` action.

2. **Device Inventory (`#inventory`)**
   * Persistent cross-scan hardware register hydrated immediately from `localStorage` and synchronized with SQLite (`/api/devices/inventory`).
   * Tracks a 3-state device lifecycle: `Reachable` → `Unreachable` (1–2 missed scans) → `Offline` (`>= 3` missed scans).
   * Administrators can open the **Verify & Label Hardware** modal (`#device-verify-modal`) to assign custom names, override device categories, mark hardware as trusted, or delete inactive devices.

3. **Network Diagnostics (`#diagnostics`)**
   * Includes searchable custom IP dropdowns populated from discovered devices (pinning the active Gateway at the top).
   * **Targeted Ping Test:** Switchable between **Burst (4 Pings)** and **Continuous Live** (1-second SSE stream plotting real-time RTT and jitter on `#live-ping-chart`, saving 1 aggregated `LIVE-*` summary row on `Stop & Save`).
   * **TCP Port & Service Scanner:** Runs Quick Audit (17 ports) or Admin-only Deep Scan (`1–1024`), displaying open ports, service banners, and risk pills.
   * **Hop-by-Hop Route Tracer:** One-click presets (`Gateway`, `1.1.1.1`, `8.8.8.8`) or custom domain/IP input rendering a Layer 3 hop timeline with zone labels and proportional RTT bars.

4. **Network Map (`#map`)**
   * Powered by `Topology3D` (`frontend/js/topology3d.js`) using **Three.js (r128)** orthographic isometric rendering and **Tween.js** entry/hover animations.
   * **Visual Encoding:** Pink router cylinder at top level with a projected 2D pinned marker (`#router-pin-marker`); client nodes arranged in a centered diamond grid below, color-coded by device type (Blue = Phone/Tablet, Orange = Laptop/PC, Purple = IoT, Yellow/Pink = Other, Green-Aqua Pyramid = Randomized MAC; Amber/Muted for Unreachable/Offline).
   * **HUD Controls & Inspector:** `Live` vs. `All` node filter (`24`-client cap), hover tooltips, and a **Click-to-Inspect** card (`#map-node-inspector`) with quick jumps to `Ping Host`, `Scan Ports`, `Trace Route`, `Edit / Trust`, plus Admin-only **Traffic Control & Guest Mode** (`Block Host`, `Apply Guest` at `256 Kbps` / `512 Kbps` / `1 Mbps` with optional `Isolate Guest from Local LAN Peers`, and `Release Policy`).

5. **Packet Analyzer (`#pcap`)**
   * Uploads `.pcap`, `.pcapng`, or `.cap` captures (up to 25 MB) to `/api/pcap/analyze`.
   * Displays 4 KPIs (`Total Packets`, `Capture Volume`, `Capture Window`, `Top Protocol`), automated anomaly cards, a Protocol Breakdown doughnut chart, Top Bandwidth Flows table, and a searchable **Decoded Frame Inspector** with protocol filter pills (`All`, `TCP`, `UDP`, `TLS/HTTP`, `DNS`, `ARP`, `ICMP`).

6. **Network History (`#history`)**
   * Displays the **Live Audit Stream** indicator, the last 25 network scans, and the last 25 ping diagnostic logs (tagged with `ICMP`, `TCP`, `ARP`, or `LIVE-*` probe methods).
   * Supports CSV export (`Export CSV`) and Admin-only `Clear History`.

7. **Analytics & Reports (`#reports`)**
   * **Host Performance Statistics:** Aggregated per-IP latency and packet loss table (pinning active and historical Gateways at the top with procedural per-IP accent colors) and Admin-only scoped host deletion.
   * **Trend Charts:** Clicking any host row updates the `Target Latency Trend (ms)` line chart (`dynamicGlowPlugin`) and `Packet Loss Analysis (%)` bar chart.
   * **Exports:** `Export TXT` (client-side text summary) and `Export PDF Report` (server-generated branded A4 PDF).

8. **Security Recommendations & Settings (`#security`, `#settings`)**
   * **Security Recommendations:** Displays the live **Posture Score (`/100`)** and `SEC-001` through `SEC-006` audit cards, including Admin 1-click `Re-Apply Policy` buttons for MAC randomization evasion alerts.
   * **System Settings:** Theme selector (`Tech Noir` / `Luxury Light`), Ambient & Crosshair FX selector (`Full FX`, `Balanced`, `Performance Mode`), Scan Rest Interval (`0s`, `15s`, `30s`, `Manual`), Session Access Control elevation/logout, Admin password rotation, and Factory Reset.

---

## 7. Setup, Installation & Execution Guide

### Prerequisites
* **Python 3.10+** (tested on Python 3.14).
* **Npcap** (Windows only, required by Scapy for Layer 2 ARP containment and `AsyncSniffer` Guest QoS): Download from [npcap.com](https://npcap.com/) and install with **"Install Npcap in WinPcap API-compatible Mode"** enabled.
* **Administrator / Root Privileges:** Required when using active Layer 2 traffic control (`Block Host` / `Router Guest Mode`). Passive discovery, diagnostics, PCAP analysis, and reporting work under standard user privileges.

### Step-by-Step Local Setup

1. **Clone the repository and enter the project root:**
   ```powershell
   cd C:\path\to\AURELIS
   ```

2. **Create and activate a Python virtual environment:**
   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   ```
   *(On macOS/Linux: `source venv/bin/activate`)*

3. **Install backend dependencies:**
   ```powershell
   pip install -r requirements.txt
   ```

4. **Start the Flask backend (run terminal as Administrator for Traffic Control features):**
   ```powershell
   python -m backend.app
   ```
   The API initializes `backend/database/aurelis.db` automatically and listens on `http://127.0.0.1:5000`.

5. **Launch the Frontend:**
   Open `frontend/index.html` directly in a modern Chromium/Firefox browser (or serve `frontend/` via a local static server such as `python -m http.server 5500 --directory frontend`).

---

## 8. Recommended Live Demo & Video Presentation Flow

1. **Initial Boot & General User (Read-Only) Tier**
   * Open the dashboard and dismiss the Auth Gate using **Continue as General User (Read-Only)**.
   * Point out the `GENERAL USER` badge, active subnet detection in the top bar, and the automatic first network sweep populating the **Overview** KPIs, semi-donut chart, and live device preview.
2. **Multi-Tier Diagnostics & Visualization**
   * Open **Network Diagnostics**, run a **Continuous Live** ping against the Gateway to show real-time RTT/jitter streaming, then click **Stop & Save**.
   * Run a **Quick Audit (17 Common Ports)** and a **Hop-by-Hop Route Tracer** (`1.1.1.1`) to show Layer 3 transit classification.
   * Open **Packet Analyzer**, upload a sample `.pcap` / `.pcapng` trace, and filter decoded frames by protocol.
3. **Administrator Elevation & Trust Management**
   * Click **Admin Login** (or claim the root Administrator account on first boot) to unlock `[data-admin-only]` controls.
   * In **Device Inventory**, label an unrecognized device and mark it as **Trusted Hardware**—then switch to **Security Recommendations** to show `SEC-001` resolved and the Posture Score increase.
4. **3D Network Map & Active Layer 2 Defense**
   * Switch to **Network Map**, toggle `Live` vs. `All` nodes, and click a test client node (e.g., a secondary phone/laptop) to open the **Click-to-Inspect** card.
   * Demonstrate **Router Guest Mode** (`512 Kbps` + **Isolate Guest from Local LAN Peers**) or **Block Host**, then click **Release Policy** to show immediate restorative ARP rollback.
5. **Audit Trail & Branded Reporting**
   * Visit **Network History** and **Analytics & Reports**, select a host row to inspect its trend charts, and click **Export PDF Report** to download the final audit document.

---

## 9. Development Team

* **Kurt Allen R. Alorro:** Architecture, Frontend, Backend Integration
* **Duke Salfred B. Bocala:** Network Discovery & Diagnostics Modules
* **Jazylle Mae B. Senibalo:** Documentation, Reporting & Frontend Performance Optimizations
