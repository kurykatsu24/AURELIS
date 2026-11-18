"""
pdf_exporter.py
Generates branded AURELIS Network Diagnostic & Security Audit PDF reports.
"""

from datetime import datetime
from fpdf import FPDF


def _safe(text) -> str:
    """Sanitizes strings to Latin-1 for standard PDF core fonts."""
    if text is None:
        return ""
    cleaned = (
        str(text)
        .replace("•", "-")
        .replace("—", "-")
        .replace("–", "-")
        .replace("’", "'")
        .replace("“", '"')
        .replace("”", '"')
    )
    return cleaned.encode("latin-1", "replace").decode("latin-1")


class AurelisReportPDF(FPDF):
    def header(self):
        # Dark slate banner header
        self.set_fill_color(18, 20, 28)
        self.rect(0, 0, 210, 26, "F")

        self.set_xy(12, 7)
        self.set_font("Helvetica", "B", 15)
        self.set_text_color(234, 123, 148)  # AURELIS Pink accent
        self.cell(60, 7, "AURELIS", ln=0)

        self.set_font("Helvetica", "", 9)
        self.set_text_color(210, 214, 224)
        self.cell(0, 7, "NETWORK INTELLIGENCE & SECURITY DIAGNOSTIC REPORT", align="R", ln=1)

        self.set_x(12)
        self.set_font("Courier", "", 8)
        self.set_text_color(150, 156, 170)
        self.cell(0, 5, f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", ln=1)
        self.ln(8)

    def footer(self):
        self.set_y(-13)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(130, 130, 130)
        self.cell(0, 8, f"AURELIS Automated Network Audit  |  Page {self.page_no()}", align="C")


def generate_audit_pdf(
    net_info: dict,
    devices: list[dict],
    stats: list[dict],
    security_alerts: list[dict],
    security_score: int,
    gateway_health: dict,
) -> bytes:
    """Builds the complete PDF report and returns raw PDF bytes."""
    pdf = AurelisReportPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()

    # 1. Network Environment & Posture Summary
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(25, 28, 36)
    pdf.cell(0, 7, "1. EXECUTIVE NETWORK & SECURITY SUMMARY", ln=1)
    pdf.set_draw_color(234, 123, 148)
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(3)

    reachable_count = sum(1 for d in devices if d.get("status") == "reachable")
    unreachable_count = len(devices) - reachable_count

    summary_rows = [
        ("Active Subnet (CIDR)", net_info.get("network_cidr", "Unknown"), "Host IP Address", net_info.get("local_ip", "Unknown")),
        ("Gateway / Router IP", net_info.get("gateway_ip", "Unknown"), "Security Posture Score", f"{security_score} / 100"),
        ("Total Discovered Hosts", str(len(devices)), "Reachable / Unreachable", f"{reachable_count} Online / {unreachable_count} Offline"),
        ("Gateway Avg Latency", f"{gateway_health.get('latency', 0.0)} ms", "Gateway Packet Loss", f"{gateway_health.get('loss', 0.0)}%"),
    ]

    pdf.set_font("Helvetica", "", 9)
    for k1, v1, k2, v2 in summary_rows:
        pdf.set_fill_color(244, 245, 248)
        pdf.set_text_color(80, 85, 95)
        pdf.cell(44, 7, _safe(k1), border=1, fill=True)
        pdf.set_font("Courier", "B", 9)
        pdf.set_text_color(20, 22, 28)
        pdf.cell(51, 7, _safe(v1), border=1)

        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(80, 85, 95)
        pdf.cell(44, 7, _safe(k2), border=1, fill=True)
        pdf.set_font("Courier", "B", 9)
        pdf.set_text_color(20, 22, 28)
        pdf.cell(51, 7, _safe(v2), border=1, ln=1)
        pdf.set_font("Helvetica", "", 9)

    pdf.ln(6)

    # 2. Active Security Recommendations
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(25, 28, 36)
    pdf.cell(0, 7, "2. SECURITY AUDIT FINDINGS & RECOMMENDATIONS", ln=1)
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(3)

    for alert in security_alerts:
        severity = alert.get("type", "info").upper()
        if severity == "CRITICAL":
            pdf.set_text_color(200, 35, 65)
        elif severity == "WARNING":
            pdf.set_text_color(205, 115, 15)
        elif severity == "SUCCESS":
            pdf.set_text_color(25, 135, 84)
        else:
            pdf.set_text_color(45, 110, 195)

        pdf.set_x(pdf.l_margin)
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.cell(pdf.epw, 5.5, _safe(f"[{alert.get('id', 'SEC')}] {alert.get('title', '')} ({severity})"), new_x="LMARGIN", new_y="NEXT")

        pdf.set_x(pdf.l_margin)
        pdf.set_font("Helvetica", "", 8.5)
        pdf.set_text_color(45, 48, 56)
        pdf.multi_cell(pdf.epw, 4.5, _safe(f"Finding: {alert.get('message', '')}"), new_x="LMARGIN", new_y="NEXT")

        pdf.set_x(pdf.l_margin)
        pdf.set_text_color(85, 90, 100)
        pdf.multi_cell(pdf.epw, 4.5, _safe(f"Recommendation: {alert.get('recommendation', '')}"), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)

    pdf.ln(4)

    # 3. Discovered Device Inventory
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(25, 28, 36)
    pdf.cell(0, 7, f"3. DISCOVERED DEVICE INVENTORY ({len(devices)} HOSTS)", ln=1)
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(3)

    col_widths = [52, 34, 40, 26, 20, 18]
    headers = ["Device / Hostname", "IP Address", "MAC Address", "Category", "Status", "Trust"]
    pdf.set_fill_color(25, 28, 38)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 8)
    for w, h in zip(col_widths, headers):
        pdf.cell(w, 6.5, h, border=1, fill=True)
    pdf.ln()

    pdf.set_font("Courier", "", 8)
    pdf.set_text_color(25, 28, 36)
    if not devices:
        pdf.cell(sum(col_widths), 6.5, "No devices recorded in active scan cache.", border=1, ln=1)
    else:
        for dev in devices:
            status = str(dev.get("status", "unknown")).upper()
            trust = "YES" if dev.get("is_trusted") else "NO"
            row_vals = [
                _safe(dev.get("hostname", "Unknown"))[:26],
                _safe(dev.get("ip_address", "")),
                _safe(dev.get("mac_address", "")),
                _safe(dev.get("device_type", "mobile")).upper(),
                _safe(status),
                trust,
            ]
            for w, val in zip(col_widths, row_vals):
                pdf.cell(w, 6, val, border=1)
            pdf.ln()

    pdf.ln(6)

    # 4. Host Performance Statistics
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(25, 28, 36)
    pdf.cell(0, 7, "4. HISTORICAL PING PERFORMANCE STATISTICS", ln=1)
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(3)

    stat_widths = [48, 30, 38, 38, 36]
    stat_headers = ["Target IP", "Total Tests", "Avg Latency", "Max Latency", "Packet Loss"]
    pdf.set_fill_color(25, 28, 38)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 8)
    for w, h in zip(stat_widths, stat_headers):
        pdf.cell(w, 6.5, h, border=1, fill=True)
    pdf.ln()

    pdf.set_font("Courier", "", 8)
    pdf.set_text_color(25, 28, 36)
    if not stats:
        pdf.cell(sum(stat_widths), 6.5, "No ping diagnostics recorded yet.", border=1, ln=1)
    else:
        for s in stats:
            vals = [
                _safe(s.get("ip_address", "")),
                str(s.get("total_tests", 0)),
                f"{s.get('avg_latency', 0)} ms",
                f"{s.get('max_latency', 0)} ms",
                f"{s.get('avg_packet_loss', 0)}%",
            ]
            for w, val in zip(stat_widths, vals):
                pdf.cell(w, 6, val, border=1)
            pdf.ln()

    return bytes(pdf.output())