"""Tests for Report Generator."""

import pytest
from datetime import datetime
from chamber_sla.sla_tracker import SLATracker, SLAType
from chamber_sla.violation_detector import ViolationDetector
from chamber_sla.report_generator import ReportGenerator


class TestReportGenerator:
    """Test report generation functionality."""
    
    def test_initialize_generator(self):
        """Test initializing report generator."""
        tracker = SLATracker()
        generator = ReportGenerator(tracker)
        
        assert generator.tracker is tracker
    
    def test_generate_monthly_report(self):
        """Test generating monthly report."""
        tracker = SLATracker()
        detector = ViolationDetector(tracker)
        generator = ReportGenerator(tracker, detector)
        
        # Add some test data
        test_date = datetime(2026, 2, 15, 12, 0)
        tracker.record_metric(SLAType.GPU_UPTIME, 99.95, test_date)
        tracker.record_metric(SLAType.GPU_UPTIME, 99.92, test_date)  # Both above 99.9% target
        tracker.record_metric(SLAType.JOB_QUEUE_TIME, 4.5, test_date)
        
        # Generate report for February 2026
        report = generator.generate_monthly_report(2026, 2)
        
        assert report["report_type"] == "monthly_sla_compliance"
        assert report["period"]["month"] == 2
        assert report["period"]["year"] == 2026
        assert "sla_compliance" in report
        assert "summary" in report
        
        # Check GPU uptime metrics
        gpu_uptime = report["sla_compliance"]["gpu_uptime"]
        assert gpu_uptime["measurements_count"] == 2
        assert gpu_uptime["average"] == 99.94  # (99.95 + 99.92) / 2 = 99.935, rounded to 99.94
        assert gpu_uptime["status"] == "compliant"
    
    def test_report_with_no_data(self):
        """Test generating report with no data."""
        tracker = SLATracker()
        generator = ReportGenerator(tracker)
        
        report = generator.generate_monthly_report(2026, 1)
        
        # All SLAs should show no_data
        for sla_data in report["sla_compliance"].values():
            assert sla_data["status"] == "no_data"
    
    def test_report_with_violations(self):
        """Test report includes violation information."""
        tracker = SLATracker()
        detector = ViolationDetector(tracker)
        generator = ReportGenerator(tracker, detector)
        
        # Add violating metrics
        test_date = datetime(2026, 2, 15)
        tracker.record_metric(SLAType.GPU_UPTIME, 98.0, test_date)  # Violation
        detector.check_violation(SLAType.GPU_UPTIME, 98.0, test_date)
        
        report = generator.generate_monthly_report(2026, 2)
        
        # Check violation is reflected
        assert "violations" in report
        assert report["violations"]["total"] >= 1
    
    def test_export_report_json(self, tmp_path):
        """Test exporting report as JSON."""
        tracker = SLATracker()
        generator = ReportGenerator(tracker)
        
        report = generator.generate_monthly_report(2026, 2)
        output_file = tmp_path / "report.json"
        
        generator.export_report(report, str(output_file), format="json")
        
        assert output_file.exists()
        
        # Read back and verify
        import json
        with open(output_file) as f:
            loaded_report = json.load(f)
        
        assert loaded_report["report_type"] == report["report_type"]
    
    def test_export_report_markdown(self, tmp_path):
        """Test exporting report as Markdown."""
        tracker = SLATracker()
        generator = ReportGenerator(tracker)
        
        # Add some data
        tracker.record_metric(SLAType.GPU_UPTIME, 99.95, datetime(2026, 2, 15))
        
        report = generator.generate_monthly_report(2026, 2)
        output_file = tmp_path / "report.md"
        
        generator.export_report(report, str(output_file), format="markdown")
        
        assert output_file.exists()
        
        # Check content
        content = output_file.read_text()
        assert "SLA Compliance Report" in content
        assert "GPU Uptime" in content
    
    def test_export_report_html(self, tmp_path):
        """Test exporting report as HTML."""
        tracker = SLATracker()
        generator = ReportGenerator(tracker)
        
        report = generator.generate_monthly_report(2026, 2)
        output_file = tmp_path / "report.html"
        
        generator.export_report(report, str(output_file), format="html")
        
        assert output_file.exists()
        
        # Check HTML structure
        content = output_file.read_text()
        assert "<!DOCTYPE html>" in content
        assert "<table>" in content
        assert "SLA Compliance Report" in content
