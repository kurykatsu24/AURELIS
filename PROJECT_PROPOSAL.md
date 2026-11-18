# AURELIS: Project Proposal

## 1. Project Title & Concept Overview
* **Project Name:** AURELIS (AUtomated REal-time LAN Intelligence System).
* **Concept Purpose:** Proposes a lightweight, agentless Network Monitoring and Performance Analysis platform designed to discover connected LAN assets, assess connection latency, audit exposed attack surfaces, and surface real-time security intelligence without enterprise software bloat.
* **Name Etymology:** Derived from the Latin *aureus* (golden, luminous), symbolizing clarity, enlightened visibility, and high-fidelity insight brought into dark, unmapped network spaces.
* **Design Philosophy:** Luxury Tech Noir aesthetic combining deep obsidian glassmorphism, restrained neon backdrops, and luminous rose-gold/amber telemetry accents to elevate network observability into an executive-grade visual experience.

## 2. Problem Statement
* **Visibility Gaps on Local Subnets:** Modern home and small-to-medium enterprise networks suffer from blind spots, where ephemeral devices and unmanaged endpoints connect without administrative awareness.
* **Fragmented and Manual CLI Workflows:** Network diagnosis currently depends on disjointed, archaic terminal tools (`ping`, `arp`, `netstat`, `nmap`) that lack unified data correlation and visual synthesis.
* **Inaccessible Security Auditing:** Existing vulnerability assessment frameworks (e.g., enterprise SIEM/EDR) are prohibitively complex and resource-heavy, leaving small networks without automated port audits or plain-language hardening recommendations.
* **Transient Telemetry Loss:** Intermittent connectivity drops and latency spikes often evade diagnosis due to a lack of lightweight, persistent historical baseline logging.

## 3. Objectives
### General Objective
* To design and engineer **AURELIS**, an agentless, full-stack network intelligence platform that provides automated device discovery, targeted diagnostic benchmarks, vulnerability scanning, and real-time topology visualization through a cohesive Tech Noir interface.

### Specific Objectives
* **Automate LAN Asset Discovery:** To implement non-disruptive subnet sweeps that rapidly resolve active IP/MAC bindings, detect hostnames, and classify device hardware profiles.
* **Deliver Low-Overhead Diagnostics:** To engineer real-time ICMP ping routines that benchmark round-trip latency (min/avg/max), quantify packet loss, and evaluate connection stability.
* **Audit Service Attack Surfaces:** To build a multi-threaded TCP port probing engine that identifies exposed ports and maps them to known service risks.
* **Provide Interactive Topological Visualization:** To construct dynamic 2D and 3D WebGL network graph layouts that intuitively illustrate gateway-to-node relationships.
* **Enable Telemetry Persistence & Rule-Based Auditing:** To persist diagnostic time-series data via SQLite for historical trend reporting and deploy a heuristic rule engine that generates actionable security recommendations.

## 4. Proposed Core Features
* **Automated LAN Device Discovery & Classification:** Sweeps authorized local CIDR subnets to catalogue connected hardware, resolving IP-to-MAC associations, hostnames, and vendor categories.
* **Targeted ICMP Ping Diagnostics:** Executes configurable ICMP telemetry checks to capture packet transmission success, packet loss percentages, and sub-millisecond latency distribution.
* **TCP Port & Service Vulnerability Scanner:** Concurrently probes common service ports across selected endpoints to detect exposed entry points and potential misconfigurations.
* **Interactive 3D/2D Network Topology Map:** Projects logical network architecture into a force-directed, interactive visual topology highlighting active nodes, offline hosts, and gateway links.
* **Historical Telemetry & Analytics:** Records longitudinal scan cycles and diagnostic sessions into persistent storage, powering Chart.js trend charts and downloadable CSV/text audit summaries.
* **Live Security Recommendations:** Evaluates live network posture through automated heuristic rules, flagging unverified nodes, degraded latency paths, and open vulnerable ports.

## 5. Proposed Technology Stack & Architecture
* **Backend Application Framework:** Python with Flask serving as a modular, lightweight RESTful API service orchestrating background scanning routines.
* **Probing & Scanner Core:** Python Standard Library (`socket`, `subprocess`, `concurrent.futures`, `ipaddress`) providing non-blocking, multi-threaded socket and OS-level execution without third-party network drivers.
* **Persistence Layer:** Embedded SQLite database operating in Write-Ahead Logging (WAL) mode for resilient, concurrent time-series metric logging and device inventory tracking.
* **Frontend Presentation Layer:** Semantic HTML5, modern CSS3 (responsive grid/flexbox, custom glassmorphism, Tech Noir dark palette), and modular vanilla JavaScript (ES6+).
* **Data Visualization & Graphics:** Chart.js for real-time telemetry curves and Three.js / HTML5 Canvas for interactive 2D/3D spatial topology graphs.

## 6. Scope & Limitations
* **Local Subnet Boundary:** Network discovery and port auditing are strictly scoped to the host machine's authorized local broadcast domain (typically a `/24` IPv4 subnet) and do not route across external multi-hop networks.
* **Agentless Operation:** The system operates purely via non-intrusive network probing and public socket interaction, requiring no specialized client software or background agents on monitored devices.
* **Diagnostic & Hardening Focus:** Security analysis is oriented around surface exposure identification and basic heuristic evaluation, consciously excluding invasive penetration payloads or deep packet inspection (DPI).
* **Privilege Footprint:** Probing methods are optimized for user-space execution to ensure wide portability without requiring specialized kernel drivers or elevated administrative rights.

## 7. Expected Output

At the completion of the project, the team will deliver the following outputs:

- **Web-Based Network Monitoring System (AURELIS):** A functional, locally hosted client-server application capable of discovering and tracking active devices across a local subnet without requiring endpoint agents.
- **Luxury Tech Noir Visual Dashboard:** A responsive dark-glass interface featuring real-time KPI telemetry, interactive 2D/3D network topology mapping, and automated device classification.
- **Integrated Diagnostic & Security Audit Suite:** Built-in tools for targeted ICMP ping latency/packet-loss testing, multi-threaded TCP port and service scanning, ARP conflict checks, and live security recommendations.
- **Persistent Telemetry & Reporting Module:** A SQLite-backed logging engine that records scan and ping histories to generate time-series analytics and downloadable audit reports.
- **Technical Documentation & User Guide:** Complete system architecture documentation, source code repository, and setup instructions for deployment and testing.