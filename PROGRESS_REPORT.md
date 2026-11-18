# AURELIS — Network Monitoring and Performance Analysis System
**Date:** November 17, 2026

---

## 1. System Design

* **Client-Server REST Architecture:**
  * A Flask web service acts as the central API backend, running locally on port 5000 and serving structured JSON telemetry endpoints (`/api/...`).
  * The frontend operates as a decoupled single-page application (SPA), polling backend endpoints to update dashboard views without full page reloads.

* **Backend Feature Modules:**
  * **Network Discovery (`network_discovery.py`):** Identifies active IPv4 network interface details, computes local `/24` subnet CIDR boundaries, and queries the host ARP table.
  * **ICMP Diagnostics (`diagnostics.py`):** Runs configurable ping tests against specific IP targets to calculate round-trip time (min, avg, max latency) and packet loss percentage.
  * **Device Classification (`device_classifier.py`):** Analyzes MAC address prefixes (OUIs) and hostname patterns to automatically categorize discovered hardware (e.g., routers, workstations, phones, IoT devices).
  * **Port & Security Auditing (`port_scanner.py`):** Uses a multi-threaded worker pool to probe common TCP ports (e.g., SSH, HTTP, SMB) and flags risky open services or unverified hosts.

* **Persistence & Telemetry Layer:**
  * Utilizes an embedded SQLite database (`aurelis.db`) managed via `backend/database/db.py`.
  * Runs in Write-Ahead Logging (WAL) mode to allow concurrent reads and background logging without database lock errors.
  * Stores historical records across dedicated tables: `network_scans` (scan metadata), `device_history` (individual host snapshots), and `ping_logs` (connectivity telemetry).

* **Visualization & UI Layer:**
  * Built using semantic HTML5, custom CSS3, and modular vanilla JavaScript with a dark "Tech Noir" aesthetic.
  * Embeds Chart.js to render latency curves and packet loss bar charts based on historical database records.
  * Renders interactive 2D canvas and 3D WebGL (Three.js) network topology diagrams to show gateway-to-client link relationships.


---

## 3. Remaining Tasks

### Phase B: Export to PDF & Wireshark `.pcap`/`.pcapng` Traffic Analyzer
*(Implements two bonus features from the course specification)*
* **Branded PDF Audit Report Export (`fpdf2`):**
  * Generates a clean, downloadable PDF report that compiles high-level KPIs, current device inventory, active security findings, and ping latency metrics.
  * Formats data into a structured layout with dark-themed styling, summary tables, and print-friendly security recommendations.
* **Wireshark `.pcap` / `.pcapng` Packet Analyzer:**
  * Built using Python's standard `struct` module to parse raw packet capture files without requiring external packet drivers like WinPcap or Npcap.
  * Decodes core Ethernet, IPv4, ARP, TCP, and UDP frame headers directly from uploaded files.
  * Generates visual protocol breakdown charts, identifies top network talkers, and flags suspicious activity like cleartext credentials and basic port scan patterns.

### Phase C: Demo Showpiece Enhancements
* **3D Topology Map Quick Actions:**
  * Connect click-to-inspect interaction directly on 3D node meshes, allowing users to select a node and immediately view its IP, MAC, open ports, or trigger a ping test.
* **Hop-by-Hop Traceroute:**
  * Integrate an interactive traceroute utility into the Network Diagnostics tab to trace intermediate gateway hops and latency steps out to external destinations.

---
