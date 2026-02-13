"""FastAPI REST API for Chamber SLA Monitor."""

from datetime import datetime
from typing import List, Optional
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
import uvicorn

from .sla_tracker import SLATracker, SLAType
from .violation_detector import ViolationDetector, ViolationAlert
from .report_generator import ReportGenerator


# Pydantic models for API
class MetricRecord(BaseModel):
    """Model for recording a metric."""
    sla_type: str = Field(..., description="SLA type (gpu_uptime, job_queue_time, job_failure_rate)")
    value: float = Field(..., description="Metric value")
    timestamp: Optional[str] = Field(None, description="ISO timestamp (defaults to now)")


class GPUUptimeMetric(BaseModel):
    """Model for GPU uptime calculation."""
    start_time: str = Field(..., description="Start time (ISO format)")
    end_time: str = Field(..., description="End time (ISO format)")
    downtime_minutes: float = Field(..., description="Total GPU-minutes of downtime")
    total_gpus: int = Field(..., description="Number of GPUs in cluster")


class JobQueueMetric(BaseModel):
    """Model for job queue time calculation."""
    queue_times_minutes: List[float] = Field(..., description="List of queue wait times in minutes")


class JobFailureMetric(BaseModel):
    """Model for job failure rate calculation."""
    total_jobs: int = Field(..., description="Total jobs attempted")
    failed_jobs: int = Field(..., description="Failed jobs count")


class ComplianceResponse(BaseModel):
    """Response model for compliance status."""
    sla_name: str
    status: str
    target: float
    actual: Optional[float]
    unit: str
    timestamp: Optional[str] = None
    violation: Optional[bool] = None
    critical: Optional[bool] = None


# Initialize FastAPI app
app = FastAPI(
    title="Chamber SLA Monitor API",
    description="GPU Infrastructure SLA Monitoring and Compliance Tracking",
    version="0.1.0",
)

# Global instances (in production, use dependency injection)
tracker = SLATracker()
detector = ViolationDetector(tracker)
report_gen = ReportGenerator(tracker, detector)


@app.get("/")
async def root():
    """API root endpoint."""
    return {
        "service": "Chamber SLA Monitor",
        "version": "0.1.0",
        "status": "operational",
        "endpoints": {
            "health": "/health",
            "slas": "/slas",
            "compliance": "/compliance",
            "violations": "/violations",
            "metrics": "/metrics",
            "reports": "/reports",
        }
    }


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat(),
    }


@app.get("/slas", response_model=List[dict])
async def get_slas():
    """Get all SLA definitions."""
    return [sla.to_dict() for sla in tracker.slas]


@app.get("/compliance", response_model=List[ComplianceResponse])
async def get_compliance():
    """Get current compliance status for all SLAs."""
    return tracker.get_all_compliance()


@app.get("/compliance/{sla_type}")
async def get_sla_compliance(sla_type: str):
    """Get compliance status for a specific SLA."""
    try:
        sla_enum = SLAType(sla_type)
        return tracker.get_current_compliance(sla_enum)
    except ValueError:
        raise HTTPException(status_code=404, detail=f"SLA type not found: {sla_type}")


@app.post("/metrics/record")
async def record_metric(metric: MetricRecord):
    """Record a metric measurement."""
    try:
        sla_type = SLAType(metric.sla_type)
        timestamp = datetime.fromisoformat(metric.timestamp) if metric.timestamp else None
        
        tracker.record_metric(sla_type, metric.value, timestamp)
        
        # Check for violations
        violation = detector.check_violation(sla_type, metric.value, timestamp)
        
        return {
            "status": "recorded",
            "sla_type": metric.sla_type,
            "value": metric.value,
            "violation_detected": violation is not None,
            "violation": violation.to_dict() if violation else None,
        }
    
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/metrics/gpu-uptime")
async def calculate_gpu_uptime(metric: GPUUptimeMetric):
    """Calculate and record GPU uptime."""
    try:
        start_time = datetime.fromisoformat(metric.start_time)
        end_time = datetime.fromisoformat(metric.end_time)
        
        uptime_pct = tracker.calculate_gpu_uptime(
            start_time=start_time,
            end_time=end_time,
            downtime_minutes=metric.downtime_minutes,
            total_gpus=metric.total_gpus,
        )
        
        tracker.record_metric(SLAType.GPU_UPTIME, uptime_pct, end_time)
        violation = detector.check_violation(SLAType.GPU_UPTIME, uptime_pct, end_time)
        
        return {
            "uptime_percentage": uptime_pct,
            "violation_detected": violation is not None,
            "violation": violation.to_dict() if violation else None,
        }
    
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/metrics/job-queue-time")
async def calculate_job_queue_time(metric: JobQueueMetric):
    """Calculate and record job queue time (P95)."""
    try:
        p95_time = tracker.calculate_job_queue_time(metric.queue_times_minutes)
        
        tracker.record_metric(SLAType.JOB_QUEUE_TIME, p95_time)
        violation = detector.check_violation(SLAType.JOB_QUEUE_TIME, p95_time)
        
        return {
            "p95_queue_time_minutes": p95_time,
            "violation_detected": violation is not None,
            "violation": violation.to_dict() if violation else None,
        }
    
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/metrics/job-failure-rate")
async def calculate_job_failure_rate(metric: JobFailureMetric):
    """Calculate and record job failure rate."""
    try:
        failure_rate = tracker.calculate_job_failure_rate(
            total_jobs=metric.total_jobs,
            failed_jobs=metric.failed_jobs,
        )
        
        tracker.record_metric(SLAType.JOB_FAILURE_RATE, failure_rate)
        violation = detector.check_violation(SLAType.JOB_FAILURE_RATE, failure_rate)
        
        return {
            "failure_rate_percentage": failure_rate,
            "violation_detected": violation is not None,
            "violation": violation.to_dict() if violation else None,
        }
    
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/violations")
async def get_violations():
    """Get all active violations."""
    active = detector.get_active_violations()
    summary = detector.get_violation_summary()
    
    return {
        "active_violations": [v.to_dict() for v in active],
        "summary": summary,
    }


@app.get("/violations/{sla_type}")
async def get_sla_violations(sla_type: str):
    """Get violations for a specific SLA."""
    try:
        sla_enum = SLAType(sla_type)
        history = detector.violation_history.get(sla_enum, [])
        
        return {
            "sla_type": sla_type,
            "violation_count": len(history),
            "violations": [v.to_dict() for v in history],
        }
    
    except ValueError:
        raise HTTPException(status_code=404, detail=f"SLA type not found: {sla_type}")


@app.get("/reports/monthly/{year}/{month}")
async def get_monthly_report(year: int, month: int, format: str = Query("json")):
    """Generate monthly SLA compliance report."""
    try:
        report = report_gen.generate_monthly_report(year, month)
        
        if format == "json":
            return report
        
        elif format == "markdown":
            md_content = report_gen._report_to_markdown(report)
            return JSONResponse(content={"format": "markdown", "content": md_content})
        
        elif format == "html":
            html_content = report_gen._report_to_html(report)
            return JSONResponse(content={"format": "html", "content": html_content})
        
        else:
            raise HTTPException(status_code=400, detail=f"Unsupported format: {format}")
    
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/reports/weekly")
async def get_weekly_report(start_date: str = Query(..., description="Start date (ISO format)")):
    """Generate weekly SLA compliance report."""
    try:
        start = datetime.fromisoformat(start_date)
        report = report_gen.generate_weekly_report(start)
        return report
    
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/export/metrics")
async def export_metrics(filepath: str = Query(..., description="Export file path")):
    """Export metrics history to file."""
    try:
        tracker.export_metrics(filepath)
        return {"status": "exported", "filepath": filepath}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/import/metrics")
async def import_metrics(filepath: str = Query(..., description="Import file path")):
    """Import metrics history from file."""
    try:
        tracker.import_metrics(filepath)
        return {"status": "imported", "filepath": filepath}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


def start_server(host: str = "0.0.0.0", port: int = 8000):
    """Start the API server."""
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    start_server()
