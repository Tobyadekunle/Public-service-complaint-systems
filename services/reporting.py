"""Analytics and CSV export for administrators."""
import csv
import io
from datetime import timezone

from models import Complaint, Department, Escalation, Transfer
from services.escalation import ACTIVE_ESCALATION_STATUSES
from services.workflow import OPEN_STATUSES, is_overdue


def _as_utc(dt):
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def build_summary():
    """Return overall, per-department, and per-category complaint metrics."""
    complaints = Complaint.query.all()
    departments = Department.query.order_by(Department.department_name).all()
    active_escalations = Escalation.query.filter(
        Escalation.status.in_(ACTIVE_ESCALATION_STATUSES)
    ).all()
    escalated_complaint_ids = {e.complaint_id for e in active_escalations}

    resolution_hours = []
    for c in complaints:
        if c.status == "Resolved" and c.resolved_at and c.created_at:
            delta = _as_utc(c.resolved_at) - _as_utc(c.created_at)
            resolution_hours.append(max(delta.total_seconds() / 3600.0, 0.0))

    avg_hours = round(sum(resolution_hours) / len(resolution_hours), 1) if resolution_hours else None

    totals = {
        "total": len(complaints),
        "open": sum(c.status in OPEN_STATUSES for c in complaints),
        "overdue": sum(is_overdue(c) for c in complaints),
        "resolved": sum(c.status == "Resolved" for c in complaints),
        "unassigned": sum(c.current_department_id is None for c in complaints),
        "active_escalations": len(active_escalations),
        "transfers": Transfer.query.count(),
        "avg_resolution_hours": avg_hours,
    }

    dept_rows = []
    for dept in departments:
        dept_complaints = [c for c in complaints if c.current_department_id == dept.id]
        dept_rows.append({
            "department": dept,
            "total": len(dept_complaints),
            "open": sum(c.status in OPEN_STATUSES for c in dept_complaints),
            "overdue": sum(is_overdue(c) for c in dept_complaints),
            "resolved": sum(c.status == "Resolved" for c in dept_complaints),
            "escalations": sum(c.id in escalated_complaint_ids for c in dept_complaints),
        })

    category_map = {}
    for c in complaints:
        row = category_map.setdefault(
            c.category, {"category": c.category, "total": 0, "open": 0, "resolved": 0}
        )
        row["total"] += 1
        if c.status in OPEN_STATUSES:
            row["open"] += 1
        elif c.status == "Resolved":
            row["resolved"] += 1

    category_rows = sorted(category_map.values(), key=lambda r: (-r["total"], r["category"]))
    return {"totals": totals, "departments": dept_rows, "categories": category_rows}


def _safe_csv_cell(value):
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def export_complaints_csv():
    """Return a UTF-8 CSV string of all complaints for reporting."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Reference", "Title", "Category", "Department", "Location",
        "Status", "Overdue", "Resident", "Created (UTC)", "Deadline (UTC)", "Resolved (UTC)",
    ])
    complaints = Complaint.query.order_by(Complaint.created_at.desc()).all()
    for c in complaints:
        writer.writerow([
            _safe_csv_cell(c.reference_number),
            _safe_csv_cell(c.title),
            _safe_csv_cell(c.category),
            _safe_csv_cell(c.current_department.department_name if c.current_department else "Unassigned"),
            _safe_csv_cell(c.location),
            _safe_csv_cell(c.status),
            "Yes" if is_overdue(c) else "No",
            _safe_csv_cell(c.resident.email if c.resident else ""),
            c.created_at.strftime("%Y-%m-%d %H:%M") if c.created_at else "",
            c.deadline.strftime("%Y-%m-%d %H:%M") if c.deadline else "",
            c.resolved_at.strftime("%Y-%m-%d %H:%M") if c.resolved_at else "",
        ])
    return output.getvalue()
