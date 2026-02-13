"""Tests for Violation Detector."""

import pytest
from datetime import datetime, timedelta
from chamber_sla.sla_tracker import SLATracker, SLAType
from chamber_sla.violation_detector import ViolationDetector, AlertSeverity


class TestViolationDetector:
    """Test violation detection functionality."""
    
    def test_initialize_detector(self):
        """Test initializing detector."""
        tracker = SLATracker()
        detector = ViolationDetector(tracker)
        
        assert detector.tracker is tracker
        assert len(detector.active_violations) == 0
    
    def test_detect_violation(self):
        """Test detecting a violation."""
        tracker = SLATracker()
        detector = ViolationDetector(tracker)
        
        # Record compliant metric - no violation
        violation = detector.check_violation(SLAType.GPU_UPTIME, 99.95)
        assert violation is None
        
        # Record violating metric
        violation = detector.check_violation(SLAType.GPU_UPTIME, 99.0)
        
        assert violation is not None
        assert violation.sla_type == SLAType.GPU_UPTIME
        assert violation.actual_value == 99.0
        assert violation.severity == AlertSeverity.INFO  # First violation
    
    def test_consecutive_violations(self):
        """Test tracking consecutive violations."""
        tracker = SLATracker()
        detector = ViolationDetector(tracker)
        
        # First violation
        v1 = detector.check_violation(SLAType.GPU_UPTIME, 99.5)
        assert v1.consecutive_violations == 1
        assert v1.severity == AlertSeverity.INFO
        
        # Second consecutive violation
        v2 = detector.check_violation(SLAType.GPU_UPTIME, 99.4)
        assert v2.consecutive_violations == 2
        
        # Third consecutive violation - escalates to WARNING
        v3 = detector.check_violation(SLAType.GPU_UPTIME, 99.3)
        assert v3.consecutive_violations == 3
        assert v3.severity == AlertSeverity.WARNING
    
    def test_critical_violation(self):
        """Test critical violation detection."""
        tracker = SLATracker()
        detector = ViolationDetector(tracker)
        
        # Record critical violation (below 98.9% for 99.9% target)
        violation = detector.check_violation(SLAType.GPU_UPTIME, 98.0)
        
        assert violation is not None
        assert violation.severity == AlertSeverity.CRITICAL
    
    def test_violation_recovery(self):
        """Test violation counter resets on compliance."""
        tracker = SLATracker()
        detector = ViolationDetector(tracker)
        
        # Create consecutive violations
        detector.check_violation(SLAType.GPU_UPTIME, 99.5)
        detector.check_violation(SLAType.GPU_UPTIME, 99.4)
        
        assert detector.consecutive_violations[SLAType.GPU_UPTIME] == 2
        
        # Return to compliance
        violation = detector.check_violation(SLAType.GPU_UPTIME, 99.95)
        
        assert violation is None
        assert detector.consecutive_violations[SLAType.GPU_UPTIME] == 0
        assert SLAType.GPU_UPTIME not in detector.active_violations
    
    def test_alert_cooldown(self):
        """Test alert cooldown mechanism."""
        tracker = SLATracker()
        alerts_triggered = []
        
        def test_callback(alert):
            alerts_triggered.append(alert)
        
        detector = ViolationDetector(tracker, alert_callback=test_callback)
        detector.set_alert_cooldown(5)  # 5 minutes
        
        now = datetime.utcnow()
        
        # First violation - should trigger alert
        detector.check_violation(SLAType.GPU_UPTIME, 99.0, now)
        assert len(alerts_triggered) == 1
        
        # Second violation 2 minutes later - should not trigger (cooldown)
        detector.check_violation(SLAType.GPU_UPTIME, 99.0, now + timedelta(minutes=2))
        assert len(alerts_triggered) == 1  # Still only 1
        
        # Third violation 6 minutes later - should trigger (past cooldown)
        detector.check_violation(SLAType.GPU_UPTIME, 99.0, now + timedelta(minutes=6))
        assert len(alerts_triggered) == 2
    
    def test_check_all_metrics(self):
        """Test checking all metrics at once."""
        tracker = SLATracker()
        detector = ViolationDetector(tracker)
        
        # Record metrics
        tracker.record_metric(SLAType.GPU_UPTIME, 99.0)  # Violation
        tracker.record_metric(SLAType.JOB_QUEUE_TIME, 8.0)  # Violation
        tracker.record_metric(SLAType.JOB_FAILURE_RATE, 0.5)  # Compliant
        
        # Check all
        violations = detector.check_all_metrics()
        
        assert len(violations) == 2
        assert any(v.sla_type == SLAType.GPU_UPTIME for v in violations)
        assert any(v.sla_type == SLAType.JOB_QUEUE_TIME for v in violations)
    
    def test_get_violation_summary(self):
        """Test getting violation summary."""
        tracker = SLATracker()
        detector = ViolationDetector(tracker)
        
        # Create some violations
        detector.check_violation(SLAType.GPU_UPTIME, 99.0)
        detector.check_violation(SLAType.JOB_QUEUE_TIME, 8.0)
        
        summary = detector.get_violation_summary()
        
        assert summary["active_violations"] == 2
        assert summary["total_violations_detected"] == 2
        assert summary["by_sla"][SLAType.GPU_UPTIME.value]["active"]
        assert summary["by_sla"][SLAType.JOB_QUEUE_TIME.value]["active"]
