"""Report Generator - Generate SLA compliance reports."""

from datetime import datetime, timedelta
from typing import Dict, List, Optional
from pathlib import Path
import json

from .sla_tracker import SLATracker, SLAType
from .violation_detector import ViolationDetector


class ReportGenerator:
    """Generates SLA compliance reports in various formats."""
    
    def __init__(self, tracker: SLATracker, detector: Optional[ViolationDetector] = None):
        """
        Initialize report generator.
        
        Args:
            tracker: SLATracker instance with metrics data
            detector: Optional ViolationDetector for violation history
        """
        self.tracker = tracker
        self.detector = detector
    
    def generate_monthly_report(self, year: int, month: int) -> Dict:
        """
        Generate monthly SLA compliance report.
        
        Args:
            year: Year (e.g., 2026)
            month: Month (1-12)
        
        Returns:
            Report dictionary with compliance metrics
        """
        # Calculate date range
        start_date = datetime(year, month, 1)
        if month == 12:
            end_date = datetime(year + 1, 1, 1)
        else:
            end_date = datetime(year, month + 1, 1)
        
        report = {
            "report_type": "monthly_sla_compliance",
            "period": {
                "start": start_date.isoformat(),
                "end": end_date.isoformat(),
                "month": month,
                "year": year,
            },
            "generated_at": datetime.utcnow().isoformat(),
            "sla_compliance": {},
            "summary": {},
        }
        
        # Analyze each SLA
        for sla_type in SLAType:
            sla = self.tracker.sla_map[sla_type]
            history = self.tracker.metrics_history[sla_type]
            
            # Filter measurements in date range
            period_measurements = [
                m for m in history
                if start_date <= datetime.fromisoformat(m["timestamp"]) < end_date
            ]
            
            if not period_measurements:
                report["sla_compliance"][sla_type.value] = {
                    "sla_name": sla.name,
                    "target": sla.target_value,
                    "unit": sla.unit,
                    "status": "no_data",
                    "measurements_count": 0,
                }
                continue
            
            # Calculate statistics
            values = [m["value"] for m in period_measurements]
            violations = [v for v in values if sla.is_violated(v)]
            
            if sla_type == SLAType.GPU_UPTIME:
                avg_value = sum(values) / len(values)
                best_value = max(values)
                worst_value = min(values)
            else:  # For queue time and failure rate
                avg_value = sum(values) / len(values)
                best_value = min(values)
                worst_value = max(values)
            
            compliance_pct = ((len(values) - len(violations)) / len(values)) * 100
            
            report["sla_compliance"][sla_type.value] = {
                "sla_name": sla.name,
                "target": sla.target_value,
                "unit": sla.unit,
                "average": round(avg_value, 2),
                "best": round(best_value, 2),
                "worst": round(worst_value, 2),
                "measurements_count": len(values),
                "violations_count": len(violations),
                "compliance_percentage": round(compliance_pct, 2),
                "status": "compliant" if len(violations) == 0 else "violated",
            }
        
        # Add violation history if detector available
        if self.detector:
            violation_counts = {
                sla_type.value: len([
                    v for v in self.detector.violation_history[sla_type]
                    if start_date <= v.timestamp < end_date
                ])
                for sla_type in SLAType
            }
            
            report["violations"] = {
                "total": sum(violation_counts.values()),
                "by_sla": violation_counts,
            }
        
        # Summary
        compliant_slas = sum(
            1 for v in report["sla_compliance"].values()
            if v.get("status") == "compliant"
        )
        total_slas = len([v for v in report["sla_compliance"].values() if v.get("status") != "no_data"])
        
        report["summary"] = {
            "overall_compliance": f"{compliant_slas}/{total_slas} SLAs met",
            "compliant_slas": compliant_slas,
            "violated_slas": total_slas - compliant_slas,
            "total_slas": total_slas,
        }
        
        return report
    
    def generate_weekly_report(self, start_date: datetime) -> Dict:
        """
        Generate weekly SLA compliance report.
        
        Args:
            start_date: Start of week
        
        Returns:
            Report dictionary
        """
        end_date = start_date + timedelta(days=7)
        
        report = {
            "report_type": "weekly_sla_compliance",
            "period": {
                "start": start_date.isoformat(),
                "end": end_date.isoformat(),
            },
            "generated_at": datetime.utcnow().isoformat(),
            "sla_status": {},
        }
        
        # Get current compliance for all SLAs
        for sla_type in SLAType:
            compliance = self.tracker.get_current_compliance(sla_type)
            report["sla_status"][sla_type.value] = compliance
        
        return report
    
    def export_report(self, report: Dict, output_path: str, format: str = "json"):
        """
        Export report to file.
        
        Args:
            report: Report dictionary
            output_path: Output file path
            format: Output format ('json', 'markdown', 'html')
        """
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        
        if format == "json":
            with open(path, 'w') as f:
                json.dump(report, f, indent=2)
        
        elif format == "markdown":
            md_content = self._report_to_markdown(report)
            with open(path, 'w') as f:
                f.write(md_content)
        
        elif format == "html":
            html_content = self._report_to_html(report)
            with open(path, 'w') as f:
                f.write(html_content)
        
        else:
            raise ValueError(f"Unsupported format: {format}")
    
    def _report_to_markdown(self, report: Dict) -> str:
        """Convert report to Markdown format."""
        lines = [
            f"# SLA Compliance Report",
            f"",
            f"**Report Type:** {report['report_type']}",
            f"**Generated:** {report['generated_at']}",
            f"",
        ]
        
        # Period info
        if "period" in report:
            period = report["period"]
            lines.extend([
                f"## Reporting Period",
                f"",
                f"- Start: {period['start']}",
                f"- End: {period['end']}",
                f"",
            ])
        
        # Summary
        if "summary" in report:
            summary = report["summary"]
            lines.extend([
                f"## Summary",
                f"",
                f"- **Overall:** {summary['overall_compliance']}",
                f"- Compliant: {summary['compliant_slas']}",
                f"- Violated: {summary['violated_slas']}",
                f"",
            ])
        
        # SLA Compliance
        lines.extend([
            f"## SLA Compliance Details",
            f"",
        ])
        
        for sla_name, sla_data in report.get("sla_compliance", {}).items():
            status_emoji = "✅" if sla_data.get("status") == "compliant" else "❌"
            lines.extend([
                f"### {status_emoji} {sla_data['sla_name']}",
                f"",
                f"- **Target:** {sla_data['target']} {sla_data['unit']}",
            ])
            
            if sla_data.get("status") != "no_data":
                lines.extend([
                    f"- **Average:** {sla_data.get('average', 'N/A')} {sla_data['unit']}",
                    f"- **Best:** {sla_data.get('best', 'N/A')} {sla_data['unit']}",
                    f"- **Worst:** {sla_data.get('worst', 'N/A')} {sla_data['unit']}",
                    f"- **Measurements:** {sla_data.get('measurements_count', 0)}",
                    f"- **Violations:** {sla_data.get('violations_count', 0)}",
                    f"- **Compliance:** {sla_data.get('compliance_percentage', 'N/A')}%",
                ])
            else:
                lines.append(f"- **Status:** No data available")
            
            lines.append(f"")
        
        # Violations
        if "violations" in report:
            violations = report["violations"]
            lines.extend([
                f"## Violations Summary",
                f"",
                f"- **Total Violations:** {violations['total']}",
                f"",
            ])
            
            for sla_name, count in violations.get("by_sla", {}).items():
                lines.append(f"- {sla_name}: {count}")
        
        return "\n".join(lines)
    
    def _report_to_html(self, report: Dict) -> str:
        """Convert report to HTML format."""
        html = f"""<!DOCTYPE html>
<html>
<head>
    <title>SLA Compliance Report</title>
    <style>
        body {{ font-family: Arial, sans-serif; margin: 40px; }}
        h1 {{ color: #333; }}
        h2 {{ color: #666; margin-top: 30px; }}
        .compliant {{ color: green; }}
        .violated {{ color: red; }}
        table {{ border-collapse: collapse; width: 100%; margin-top: 20px; }}
        th, td {{ border: 1px solid #ddd; padding: 12px; text-align: left; }}
        th {{ background-color: #f2f2f2; }}
        .summary {{ background-color: #f9f9f9; padding: 15px; border-radius: 5px; }}
    </style>
</head>
<body>
    <h1>SLA Compliance Report</h1>
    <p><strong>Report Type:</strong> {report['report_type']}</p>
    <p><strong>Generated:</strong> {report['generated_at']}</p>
"""
        
        if "summary" in report:
            summary = report["summary"]
            html += f"""
    <div class="summary">
        <h2>Summary</h2>
        <p><strong>Overall:</strong> {summary['overall_compliance']}</p>
        <p>Compliant: {summary['compliant_slas']} | Violated: {summary['violated_slas']}</p>
    </div>
"""
        
        html += """
    <h2>SLA Compliance Details</h2>
    <table>
        <tr>
            <th>SLA</th>
            <th>Target</th>
            <th>Average</th>
            <th>Compliance %</th>
            <th>Status</th>
        </tr>
"""
        
        for sla_name, sla_data in report.get("sla_compliance", {}).items():
            status_class = "compliant" if sla_data.get("status") == "compliant" else "violated"
            status_text = sla_data.get("status", "N/A").upper()
            
            html += f"""
        <tr>
            <td>{sla_data['sla_name']}</td>
            <td>{sla_data['target']} {sla_data['unit']}</td>
            <td>{sla_data.get('average', 'N/A')} {sla_data['unit']}</td>
            <td>{sla_data.get('compliance_percentage', 'N/A')}%</td>
            <td class="{status_class}">{status_text}</td>
        </tr>
"""
        
        html += """
    </table>
</body>
</html>
"""
        
        return html
