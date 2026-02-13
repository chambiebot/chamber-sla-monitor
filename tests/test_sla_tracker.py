"""Tests for SLA Tracker."""

import pytest
from datetime import datetime, timedelta
from chamber_sla.sla_tracker import SLATracker, SLADefinition, SLAType


class TestSLADefinition:
    """Test SLA definition and validation."""
    
    def test_create_sla_definition(self):
        """Test creating an SLA definition."""
        sla = SLADefinition(
            name="Test SLA",
            sla_type=SLAType.GPU_UPTIME,
            target_value=99.9,
            unit="%",
            description="Test description",
        )
        
        assert sla.name == "Test SLA"
        assert sla.target_value == 99.9
        assert sla.critical_threshold == 98.9  # Auto-calculated
    
    def test_sla_violation_detection_uptime(self):
        """Test violation detection for uptime (higher is better)."""
        sla = SLADefinition(
            name="GPU Uptime",
            sla_type=SLAType.GPU_UPTIME,
            target_value=99.9,
            unit="%",
            description="GPU uptime",
        )
        
        assert not sla.is_violated(99.95)  # Above target
        assert not sla.is_violated(99.9)   # At target
        assert sla.is_violated(99.5)       # Below target
        assert sla.is_violated(98.0)       # Well below
    
    def test_sla_violation_detection_queue_time(self):
        """Test violation detection for queue time (lower is better)."""
        sla = SLADefinition(
            name="Queue Time",
            sla_type=SLAType.JOB_QUEUE_TIME,
            target_value=5.0,
            unit="minutes",
            description="Job queue time",
        )
        
        assert not sla.is_violated(4.0)  # Below target (good)
        assert not sla.is_violated(5.0)  # At target
        assert sla.is_violated(6.0)      # Above target (bad)
        assert sla.is_violated(10.0)     # Well above


class TestSLATracker:
    """Test SLA Tracker functionality."""
    
    def test_initialize_with_defaults(self):
        """Test initializing tracker with default SLAs."""
        tracker = SLATracker()
        
        assert len(tracker.slas) == 3
        assert SLAType.GPU_UPTIME in tracker.sla_map
        assert SLAType.JOB_QUEUE_TIME in tracker.sla_map
        assert SLAType.JOB_FAILURE_RATE in tracker.sla_map
    
    def test_record_metric(self):
        """Test recording metrics."""
        tracker = SLATracker()
        
        tracker.record_metric(SLAType.GPU_UPTIME, 99.95)
        tracker.record_metric(SLAType.GPU_UPTIME, 99.8)
        
        assert len(tracker.metrics_history[SLAType.GPU_UPTIME]) == 2
    
    def test_calculate_gpu_uptime(self):
        """Test GPU uptime calculation."""
        tracker = SLATracker()
        
        start = datetime(2026, 1, 1, 0, 0)
        end = datetime(2026, 1, 1, 1, 0)  # 1 hour = 60 minutes
        
        # 10 GPUs, 1 hour, 30 GPU-minutes downtime
        # Total: 600 GPU-minutes, uptime: 570, percentage: 95%
        uptime = tracker.calculate_gpu_uptime(start, end, 30, 10)
        
        assert uptime == 95.0
    
    def test_calculate_job_queue_time(self):
        """Test P95 queue time calculation."""
        tracker = SLATracker()
        
        # Create sample data
        queue_times = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0,
                      11.0, 12.0, 13.0, 14.0, 15.0, 16.0, 17.0, 18.0, 19.0, 20.0]
        
        p95 = tracker.calculate_job_queue_time(queue_times)
        
        # P95 of 20 items should be around 19th item
        assert p95 >= 18.0
        assert p95 <= 20.0
    
    def test_calculate_job_failure_rate(self):
        """Test failure rate calculation."""
        tracker = SLATracker()
        
        # 100 jobs, 2 failed = 2%
        failure_rate = tracker.calculate_job_failure_rate(100, 2)
        assert failure_rate == 2.0
        
        # 1000 jobs, 5 failed = 0.5%
        failure_rate = tracker.calculate_job_failure_rate(1000, 5)
        assert failure_rate == 0.5
    
    def test_get_current_compliance(self):
        """Test getting compliance status."""
        tracker = SLATracker()
        
        # No data initially
        compliance = tracker.get_current_compliance(SLAType.GPU_UPTIME)
        assert compliance["status"] == "no_data"
        
        # Record compliant metric
        tracker.record_metric(SLAType.GPU_UPTIME, 99.95)
        compliance = tracker.get_current_compliance(SLAType.GPU_UPTIME)
        
        assert compliance["status"] == "compliant"
        assert compliance["actual"] == 99.95
        assert not compliance["violation"]
        
        # Record violating metric
        tracker.record_metric(SLAType.GPU_UPTIME, 98.0)
        compliance = tracker.get_current_compliance(SLAType.GPU_UPTIME)
        
        assert compliance["status"] == "critical_violation"
        assert compliance["violation"]
        assert compliance["critical"]
    
    def test_export_import_metrics(self, tmp_path):
        """Test exporting and importing metrics."""
        tracker = SLATracker()
        
        # Record some metrics
        tracker.record_metric(SLAType.GPU_UPTIME, 99.95)
        tracker.record_metric(SLAType.JOB_QUEUE_TIME, 4.5)
        
        # Export
        export_file = tmp_path / "metrics.json"
        tracker.export_metrics(str(export_file))
        
        assert export_file.exists()
        
        # Import into new tracker
        new_tracker = SLATracker()
        new_tracker.import_metrics(str(export_file))
        
        assert len(new_tracker.metrics_history[SLAType.GPU_UPTIME]) == 1
        assert len(new_tracker.metrics_history[SLAType.JOB_QUEUE_TIME]) == 1
