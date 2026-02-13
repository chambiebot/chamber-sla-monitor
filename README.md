# Chamber SLA Monitor 🚀

GPU Infrastructure SLA Monitoring and Compliance Tracking System

## Overview

Chamber SLA Monitor provides comprehensive SLA tracking and violation detection for GPU infrastructure. Built for production environments where uptime, performance, and reliability matter.

## Features

- **📊 SLA Tracking**: Monitor GPU uptime, job queue times, and failure rates
- **🚨 Real-time Violation Detection**: Instant alerts when SLAs are breached
- **📈 Compliance Reports**: Monthly and weekly SLA compliance reporting
- **🔌 REST API**: FastAPI-based API for integration with monitoring systems
- **⚙️ Configurable SLAs**: Define custom SLAs with targets and thresholds

## Default SLAs

| SLA | Target | Critical Threshold | Description |
|-----|--------|-------------------|-------------|
| GPU Uptime | 99.9% | 98.9% | GPU availability and operational status |
| Job Queue Time | <5 min | <10 min | P95 job wait time before execution |
| Job Failure Rate | <1% | <5% | Infrastructure-related job failures |

## Installation

```bash
# Clone or navigate to the project
cd chamber-sla-monitor

# Install dependencies
pip install -e .

# Or with poetry
poetry install
```

## Quick Start

### Python API

```python
from chamber_sla import SLATracker, ViolationDetector, ReportGenerator
from chamber_sla.sla_tracker import SLAType
from datetime import datetime

# Initialize tracker
tracker = SLATracker()

# Record GPU uptime
tracker.record_metric(SLAType.GPU_UPTIME, 99.95)

# Calculate from raw data
uptime = tracker.calculate_gpu_uptime(
    start_time=datetime(2026, 2, 1),
    end_time=datetime(2026, 2, 2),
    downtime_minutes=8.5,
    total_gpus=32
)
tracker.record_metric(SLAType.GPU_UPTIME, uptime)

# Check compliance
compliance = tracker.get_current_compliance(SLAType.GPU_UPTIME)
print(f"Status: {compliance['status']}")
print(f"Target: {compliance['target']}%, Actual: {compliance['actual']}%")
```

### Violation Detection

```python
# Set up real-time violation detection
def alert_handler(alert):
    print(f"🚨 {alert.severity.value.upper()}: {alert.message}")

detector = ViolationDetector(tracker, alert_callback=alert_handler)

# Check for violations
violation = detector.check_violation(SLAType.GPU_UPTIME, 98.5)
if violation:
    print(f"Violation detected! Consecutive: {violation.consecutive_violations}")

# Get active violations
active = detector.get_active_violations()
print(f"Active violations: {len(active)}")
```

### Generate Reports

```python
# Generate monthly compliance report
generator = ReportGenerator(tracker, detector)
report = generator.generate_monthly_report(2026, 2)

# Export in multiple formats
generator.export_report(report, "report.json", format="json")
generator.export_report(report, "report.md", format="markdown")
generator.export_report(report, "report.html", format="html")
```

## REST API

Start the FastAPI server:

```bash
python -m chamber_sla.api
# Server starts on http://localhost:8000
```

### API Endpoints

#### Health & Status
- `GET /` - API info
- `GET /health` - Health check
- `GET /slas` - List all SLA definitions

#### Compliance
- `GET /compliance` - Current compliance for all SLAs
- `GET /compliance/{sla_type}` - Compliance for specific SLA

#### Metrics
- `POST /metrics/record` - Record a metric
- `POST /metrics/gpu-uptime` - Calculate GPU uptime
- `POST /metrics/job-queue-time` - Calculate P95 queue time
- `POST /metrics/job-failure-rate` - Calculate failure rate

#### Violations
- `GET /violations` - Get active violations
- `GET /violations/{sla_type}` - Violations for specific SLA

#### Reports
- `GET /reports/monthly/{year}/{month}` - Monthly report
- `GET /reports/weekly?start_date=2026-02-01` - Weekly report

### Example API Usage

```bash
# Record GPU uptime
curl -X POST "http://localhost:8000/metrics/gpu-uptime" \
  -H "Content-Type: application/json" \
  -d '{
    "start_time": "2026-02-12T00:00:00",
    "end_time": "2026-02-12T01:00:00",
    "downtime_minutes": 5.5,
    "total_gpus": 32
  }'

# Get compliance status
curl "http://localhost:8000/compliance"

# Get monthly report
curl "http://localhost:8000/reports/monthly/2026/2?format=json"
```

## Configuration

### Custom SLAs

```python
from chamber_sla.sla_tracker import SLADefinition, SLAType
from datetime import timedelta

custom_sla = SLADefinition(
    name="Custom GPU Uptime",
    sla_type=SLAType.GPU_UPTIME,
    target_value=99.99,  # Four nines
    unit="%",
    description="Premium GPU uptime SLA",
    measurement_window=timedelta(days=30),
    critical_threshold=99.9,
)

tracker = SLATracker(slas=[custom_sla])
```

### Alert Cooldown

```python
# Prevent alert spam - minimum 10 minutes between alerts
detector.set_alert_cooldown(10)
```

## Integration Examples

### Prometheus Integration

```python
from prometheus_client import Gauge, start_http_server

# Define metrics
gpu_uptime_gauge = Gauge('gpu_uptime_percent', 'GPU uptime percentage')
sla_violation_gauge = Gauge('sla_violations', 'Active SLA violations', ['sla_type'])

def update_prometheus():
    for sla_type in SLAType:
        compliance = tracker.get_current_compliance(sla_type)
        if compliance['actual']:
            if sla_type == SLAType.GPU_UPTIME:
                gpu_uptime_gauge.set(compliance['actual'])
            
            violation = 1 if compliance['violation'] else 0
            sla_violation_gauge.labels(sla_type=sla_type.value).set(violation)

# Start Prometheus exporter
start_http_server(9090)
```

### Slack Alerts

```python
import requests

def slack_alert_handler(alert):
    webhook_url = "https://hooks.slack.com/services/YOUR/WEBHOOK/URL"
    
    color = {
        "info": "#36a64f",
        "warning": "#ff9900",
        "critical": "#ff0000"
    }[alert.severity.value]
    
    message = {
        "attachments": [{
            "color": color,
            "title": f"SLA Violation: {alert.sla_name}",
            "text": alert.message,
            "fields": [
                {"title": "Target", "value": f"{alert.target_value} {alert.unit}", "short": True},
                {"title": "Actual", "value": f"{alert.actual_value} {alert.unit}", "short": True},
                {"title": "Severity", "value": alert.severity.value.upper(), "short": True},
                {"title": "Consecutive", "value": str(alert.consecutive_violations), "short": True},
            ],
            "footer": "Chamber SLA Monitor",
            "ts": int(alert.timestamp.timestamp())
        }]
    }
    
    requests.post(webhook_url, json=message)

detector = ViolationDetector(tracker, alert_callback=slack_alert_handler)
```

## Testing

```bash
# Run all tests
pytest

# With coverage
pytest --cov=chamber_sla --cov-report=html

# Run specific test file
pytest tests/test_sla_tracker.py -v
```

## Project Structure

```
chamber-sla-monitor/
├── src/chamber_sla/
│   ├── __init__.py
│   ├── sla_tracker.py        # Core SLA definitions and tracking
│   ├── violation_detector.py # Real-time violation detection
│   ├── report_generator.py   # Report generation
│   └── api.py                # FastAPI REST API
├── tests/
│   ├── test_sla_tracker.py
│   ├── test_violation_detector.py
│   └── test_report_generator.py
├── README.md
└── pyproject.toml
```

## Development

```bash
# Install development dependencies
pip install -e ".[dev]"

# Format code
black src/ tests/

# Lint
ruff check src/ tests/

# Type checking
mypy src/
```

## License

MIT

## Contributing

Contributions welcome! Please:
1. Fork the repository
2. Create a feature branch
3. Add tests for new functionality
4. Ensure all tests pass
5. Submit a pull request

---

Built with ❤️ for reliable GPU infrastructure monitoring
