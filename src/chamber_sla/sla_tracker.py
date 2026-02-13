"""SLA Tracker - Define and track GPU infrastructure SLAs."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Dict, List, Optional
import json


class SLAType(Enum):
    """Types of SLA metrics."""
    GPU_UPTIME = "gpu_uptime"
    JOB_QUEUE_TIME = "job_queue_time"
    JOB_FAILURE_RATE = "job_failure_rate"


@dataclass
class SLADefinition:
    """Definition of an SLA with target and measurement parameters."""
    
    name: str
    sla_type: SLAType
    target_value: float
    unit: str
    description: str
    measurement_window: timedelta = field(default_factory=lambda: timedelta(days=30))
    critical_threshold: float = 0.0  # Additional threshold for critical violations
    
    def __post_init__(self):
        """Validate SLA definition."""
        if self.target_value < 0:
            raise ValueError(f"Target value must be non-negative: {self.target_value}")
        
        # Set reasonable critical thresholds if not specified
        if self.critical_threshold == 0.0:
            if self.sla_type == SLAType.GPU_UPTIME:
                self.critical_threshold = self.target_value - 1.0  # 98.9% for 99.9% target
            elif self.sla_type == SLAType.JOB_QUEUE_TIME:
                self.critical_threshold = self.target_value * 2  # 10min for 5min target
            elif self.sla_type == SLAType.JOB_FAILURE_RATE:
                self.critical_threshold = self.target_value * 5  # 5% for 1% target
    
    def is_violated(self, actual_value: float) -> bool:
        """Check if actual value violates the SLA."""
        if self.sla_type == SLAType.GPU_UPTIME:
            return actual_value < self.target_value
        else:  # For queue time and failure rate, lower is better
            return actual_value > self.target_value
    
    def is_critical_violation(self, actual_value: float) -> bool:
        """Check if violation is critical."""
        if not self.is_violated(actual_value):
            return False
        
        if self.sla_type == SLAType.GPU_UPTIME:
            return actual_value < self.critical_threshold
        else:
            return actual_value > self.critical_threshold
    
    def to_dict(self) -> Dict:
        """Convert to dictionary for serialization."""
        return {
            "name": self.name,
            "sla_type": self.sla_type.value,
            "target_value": self.target_value,
            "unit": self.unit,
            "description": self.description,
            "measurement_window_days": self.measurement_window.days,
            "critical_threshold": self.critical_threshold,
        }


class SLATracker:
    """Tracks SLA metrics and calculates compliance."""
    
    # Standard GPU infrastructure SLAs
    DEFAULT_SLAS = [
        SLADefinition(
            name="GPU Uptime",
            sla_type=SLAType.GPU_UPTIME,
            target_value=99.9,
            unit="%",
            description="GPU availability and operational status",
            measurement_window=timedelta(days=30),
            critical_threshold=98.9,
        ),
        SLADefinition(
            name="Job Queue Time",
            sla_type=SLAType.JOB_QUEUE_TIME,
            target_value=5.0,
            unit="minutes",
            description="Maximum time jobs wait in queue before execution",
            measurement_window=timedelta(days=7),
            critical_threshold=10.0,
        ),
        SLADefinition(
            name="Job Failure Rate",
            sla_type=SLAType.JOB_FAILURE_RATE,
            target_value=1.0,
            unit="%",
            description="Percentage of jobs that fail due to infrastructure issues",
            measurement_window=timedelta(days=30),
            critical_threshold=5.0,
        ),
    ]
    
    def __init__(self, slas: Optional[List[SLADefinition]] = None):
        """Initialize tracker with SLA definitions."""
        self.slas = slas or self.DEFAULT_SLAS
        self.sla_map = {sla.sla_type: sla for sla in self.slas}
        self.metrics_history: Dict[SLAType, List[Dict]] = {
            sla_type: [] for sla_type in SLAType
        }
    
    def record_metric(self, sla_type: SLAType, value: float, timestamp: Optional[datetime] = None):
        """Record a metric measurement."""
        if timestamp is None:
            timestamp = datetime.utcnow()
        
        self.metrics_history[sla_type].append({
            "value": value,
            "timestamp": timestamp.isoformat(),
        })
    
    def calculate_gpu_uptime(self, start_time: datetime, end_time: datetime, 
                            downtime_minutes: float, total_gpus: int) -> float:
        """
        Calculate GPU uptime percentage.
        
        Args:
            start_time: Start of measurement period
            end_time: End of measurement period
            downtime_minutes: Total GPU-minutes of downtime
            total_gpus: Number of GPUs in the cluster
        
        Returns:
            Uptime percentage
        """
        duration = (end_time - start_time).total_seconds() / 60  # minutes
        total_gpu_minutes = duration * total_gpus
        
        if total_gpu_minutes == 0:
            return 100.0
        
        uptime_pct = ((total_gpu_minutes - downtime_minutes) / total_gpu_minutes) * 100
        return max(0.0, min(100.0, uptime_pct))
    
    def calculate_job_queue_time(self, queue_times_minutes: List[float]) -> float:
        """
        Calculate P95 job queue time.
        
        Args:
            queue_times_minutes: List of queue wait times in minutes
        
        Returns:
            P95 queue time in minutes
        """
        if not queue_times_minutes:
            return 0.0
        
        sorted_times = sorted(queue_times_minutes)
        p95_index = int(len(sorted_times) * 0.95)
        return sorted_times[min(p95_index, len(sorted_times) - 1)]
    
    def calculate_job_failure_rate(self, total_jobs: int, failed_jobs: int) -> float:
        """
        Calculate job failure rate percentage.
        
        Args:
            total_jobs: Total number of jobs attempted
            failed_jobs: Number of jobs that failed
        
        Returns:
            Failure rate percentage
        """
        if total_jobs == 0:
            return 0.0
        
        return (failed_jobs / total_jobs) * 100
    
    def get_current_compliance(self, sla_type: SLAType) -> Dict:
        """
        Get current compliance status for an SLA.
        
        Returns:
            Dictionary with compliance status and latest metrics
        """
        if sla_type not in self.sla_map:
            raise ValueError(f"Unknown SLA type: {sla_type}")
        
        sla = self.sla_map[sla_type]
        history = self.metrics_history[sla_type]
        
        if not history:
            return {
                "sla_name": sla.name,
                "status": "no_data",
                "target": sla.target_value,
                "actual": None,
                "unit": sla.unit,
            }
        
        # Get most recent measurement
        latest = history[-1]
        actual_value = latest["value"]
        
        status = "compliant"
        if sla.is_critical_violation(actual_value):
            status = "critical_violation"
        elif sla.is_violated(actual_value):
            status = "violation"
        
        return {
            "sla_name": sla.name,
            "status": status,
            "target": sla.target_value,
            "actual": actual_value,
            "unit": sla.unit,
            "timestamp": latest["timestamp"],
            "violation": sla.is_violated(actual_value),
            "critical": sla.is_critical_violation(actual_value),
        }
    
    def get_all_compliance(self) -> List[Dict]:
        """Get compliance status for all SLAs."""
        return [self.get_current_compliance(sla_type) for sla_type in SLAType]
    
    def export_metrics(self, filepath: str):
        """Export metrics history to JSON file."""
        export_data = {
            "exported_at": datetime.utcnow().isoformat(),
            "slas": [sla.to_dict() for sla in self.slas],
            "metrics": {
                sla_type.value: history 
                for sla_type, history in self.metrics_history.items()
            }
        }
        
        with open(filepath, 'w') as f:
            json.dump(export_data, f, indent=2)
    
    def import_metrics(self, filepath: str):
        """Import metrics history from JSON file."""
        with open(filepath, 'r') as f:
            data = json.load(f)
        
        for sla_type_str, history in data.get("metrics", {}).items():
            sla_type = SLAType(sla_type_str)
            self.metrics_history[sla_type] = history
