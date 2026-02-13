"""Violation Detector - Real-time SLA breach detection and alerting."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable, Dict, List, Optional
from enum import Enum
import logging
from collections import deque

from .sla_tracker import SLATracker, SLAType, SLADefinition


class AlertSeverity(Enum):
    """Alert severity levels."""
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


@dataclass
class ViolationAlert:
    """Represents an SLA violation alert."""
    
    sla_name: str
    sla_type: SLAType
    severity: AlertSeverity
    target_value: float
    actual_value: float
    unit: str
    timestamp: datetime
    message: str
    consecutive_violations: int = 1
    
    def to_dict(self) -> Dict:
        """Convert to dictionary for serialization."""
        return {
            "sla_name": self.sla_name,
            "sla_type": self.sla_type.value,
            "severity": self.severity.value,
            "target_value": self.target_value,
            "actual_value": self.actual_value,
            "unit": self.unit,
            "timestamp": self.timestamp.isoformat(),
            "message": self.message,
            "consecutive_violations": self.consecutive_violations,
        }


class ViolationDetector:
    """Detects SLA violations in real-time and triggers alerts."""
    
    def __init__(self, tracker: SLATracker, alert_callback: Optional[Callable] = None):
        """
        Initialize violation detector.
        
        Args:
            tracker: SLATracker instance to monitor
            alert_callback: Optional callback function called when violations detected
        """
        self.tracker = tracker
        self.alert_callback = alert_callback or self._default_alert_callback
        self.logger = logging.getLogger(__name__)
        
        # Track violation state
        self.active_violations: Dict[SLAType, ViolationAlert] = {}
        self.violation_history: Dict[SLAType, deque] = {
            sla_type: deque(maxlen=100) for sla_type in SLAType
        }
        self.consecutive_violations: Dict[SLAType, int] = {
            sla_type: 0 for sla_type in SLAType
        }
        
        # Alert throttling
        self.last_alert_time: Dict[SLAType, datetime] = {}
        self.alert_cooldown = timedelta(minutes=5)
    
    def _default_alert_callback(self, alert: ViolationAlert):
        """Default alert handler - logs to console."""
        severity_emoji = {
            AlertSeverity.INFO: "ℹ️",
            AlertSeverity.WARNING: "⚠️",
            AlertSeverity.CRITICAL: "🚨",
        }
        
        emoji = severity_emoji.get(alert.severity, "❗")
        self.logger.warning(
            f"{emoji} SLA VIOLATION [{alert.severity.value.upper()}]: {alert.message}"
        )
    
    def check_violation(self, sla_type: SLAType, actual_value: float, 
                       timestamp: Optional[datetime] = None) -> Optional[ViolationAlert]:
        """
        Check if a metric value violates its SLA.
        
        Args:
            sla_type: Type of SLA to check
            actual_value: Measured value
            timestamp: Timestamp of measurement (defaults to now)
        
        Returns:
            ViolationAlert if violation detected, None otherwise
        """
        if timestamp is None:
            timestamp = datetime.utcnow()
        
        sla = self.tracker.sla_map.get(sla_type)
        if not sla:
            self.logger.error(f"Unknown SLA type: {sla_type}")
            return None
        
        # Check if violated
        is_violated = sla.is_violated(actual_value)
        is_critical = sla.is_critical_violation(actual_value)
        
        if is_violated:
            # Update consecutive violation counter
            self.consecutive_violations[sla_type] += 1
            
            # Determine severity
            if is_critical:
                severity = AlertSeverity.CRITICAL
            elif self.consecutive_violations[sla_type] >= 3:
                severity = AlertSeverity.WARNING
            else:
                severity = AlertSeverity.INFO
            
            # Create alert
            if sla_type == SLAType.GPU_UPTIME:
                message = (f"GPU uptime {actual_value:.2f}% is below target "
                          f"{sla.target_value}% (deficit: {sla.target_value - actual_value:.2f}%)")
            elif sla_type == SLAType.JOB_QUEUE_TIME:
                message = (f"Job queue time {actual_value:.2f} {sla.unit} exceeds target "
                          f"{sla.target_value} {sla.unit} (excess: {actual_value - sla.target_value:.2f} {sla.unit})")
            else:  # JOB_FAILURE_RATE
                message = (f"Job failure rate {actual_value:.2f}% exceeds target "
                          f"{sla.target_value}% (excess: {actual_value - sla.target_value:.2f}%)")
            
            alert = ViolationAlert(
                sla_name=sla.name,
                sla_type=sla_type,
                severity=severity,
                target_value=sla.target_value,
                actual_value=actual_value,
                unit=sla.unit,
                timestamp=timestamp,
                message=message,
                consecutive_violations=self.consecutive_violations[sla_type],
            )
            
            # Store alert
            self.active_violations[sla_type] = alert
            self.violation_history[sla_type].append(alert)
            
            # Trigger callback if not in cooldown
            if self._should_alert(sla_type, timestamp):
                self.alert_callback(alert)
                self.last_alert_time[sla_type] = timestamp
            
            return alert
        
        else:
            # Compliant - reset counter
            if self.consecutive_violations[sla_type] > 0:
                self.logger.info(f"{sla.name} back to compliance after "
                               f"{self.consecutive_violations[sla_type]} violations")
            
            self.consecutive_violations[sla_type] = 0
            
            # Clear active violation
            if sla_type in self.active_violations:
                del self.active_violations[sla_type]
            
            return None
    
    def _should_alert(self, sla_type: SLAType, timestamp: datetime) -> bool:
        """Check if enough time has passed since last alert."""
        if sla_type not in self.last_alert_time:
            return True
        
        time_since_last = timestamp - self.last_alert_time[sla_type]
        return time_since_last >= self.alert_cooldown
    
    def check_all_metrics(self) -> List[ViolationAlert]:
        """
        Check all tracked metrics for violations.
        
        Returns:
            List of violation alerts
        """
        alerts = []
        
        for sla_type in SLAType:
            compliance = self.tracker.get_current_compliance(sla_type)
            
            if compliance["status"] != "no_data" and compliance.get("violation"):
                alert = self.check_violation(
                    sla_type=sla_type,
                    actual_value=compliance["actual"],
                    timestamp=datetime.fromisoformat(compliance["timestamp"]),
                )
                
                if alert:
                    alerts.append(alert)
        
        return alerts
    
    def get_active_violations(self) -> List[ViolationAlert]:
        """Get list of currently active violations."""
        return list(self.active_violations.values())
    
    def get_violation_summary(self) -> Dict:
        """Get summary of violation status."""
        total_violations = sum(len(history) for history in self.violation_history.values())
        
        return {
            "active_violations": len(self.active_violations),
            "total_violations_detected": total_violations,
            "by_sla": {
                sla_type.value: {
                    "active": sla_type in self.active_violations,
                    "consecutive": self.consecutive_violations[sla_type],
                    "total_count": len(self.violation_history[sla_type]),
                }
                for sla_type in SLAType
            },
            "timestamp": datetime.utcnow().isoformat(),
        }
    
    def set_alert_cooldown(self, minutes: int):
        """Set minimum time between alerts for the same SLA."""
        self.alert_cooldown = timedelta(minutes=minutes)
