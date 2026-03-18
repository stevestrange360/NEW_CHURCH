from __future__ import annotations

import io
import os
from datetime import date, datetime

import pandas as pd
import plotly.express as px
from sqlalchemy import and_, delete, func, select, update
from sqlalchemy.orm import Session

from .models import Attendance, Service


def service_exists(db: Session, service_name: str, service_date: date) -> bool:
    stmt = select(Service.service_id).where(
        and_(Service.service_name == service_name, Service.service_date == service_date)
    )
    return db.execute(stmt).scalar_one_or_none() is not None


def insert_service(
    db: Session,
    *,
    service_name: str,
    service_date: date,
    service_time: str,
    elder_sessions: int,
) -> bool:
    if service_exists(db, service_name, service_date):
        return False

    db.add(
        Service(
            service_name=service_name,
            service_date=service_date,
            service_time=service_time,
            elder_sessions=int(elder_sessions),
        )
    )
    db.commit()
    return True


def get_latest_service(db: Session) -> Service | None:
    stmt = select(Service).order_by(Service.service_id.desc()).limit(1)
    return db.execute(stmt).scalars().first()


def insert_attendance(
    db: Session,
    *,
    service_id: int,
    group_type: str,
    sex: str,
    count: int,
    offerings: int | None = None,
    monthly_offering: int | None = None,
) -> None:
    db.add(
        Attendance(
            service_id=int(service_id),
            group_type=group_type,
            sex=sex,
            count=int(count),
            offerings=None if offerings is None else int(offerings),
            monthly_offering=None if monthly_offering is None else int(monthly_offering),
        )
    )
    db.commit()


def update_attendance(
    db: Session, 
    *, 
    attendance_id: int, 
    new_count: int = 0, 
    new_offering: int = 0, 
    new_monthly_offering: int = 0,
) -> None:
    # First, get the current record to check its type
    current = db.get(Attendance, attendance_id)
    
    # Ensure all values are integers (convert through float to handle '20000.0')
    def to_int(value):
        try:
            return int(float(value))
        except (ValueError, TypeError):
            return 0
    
    new_count = to_int(new_count)
    new_offering = to_int(new_offering)
    new_monthly_offering = to_int(new_monthly_offering)
    
    if current and current.group_type == "Monthly_Offering":
        # For Monthly Offering records, only update monthly_offering
        stmt = (
            update(Attendance)
            .where(Attendance.attendance_id == int(attendance_id))
            .values(
                count=0,
                offerings=0,
                monthly_offering=new_monthly_offering,
            )
        )
    else:
        # For regular attendance records, update all fields
        stmt = (
            update(Attendance)
            .where(Attendance.attendance_id == int(attendance_id))
            .values(
                count=new_count,
                offerings=new_offering,
                monthly_offering=new_monthly_offering,
            )
        )
    
    db.execute(stmt)
    db.commit()
    
    
def delete_attendance(db: Session, *, attendance_id: int) -> None:
    stmt = delete(Attendance).where(Attendance.attendance_id == int(attendance_id))
    db.execute(stmt)
    db.commit()


def get_attendance_df(db: Session) -> pd.DataFrame:
    stmt = (
        select(
            Service.service_id,
            Service.service_name,
            Service.service_date,
            Service.service_time,
            Service.elder_sessions,
            Attendance.attendance_id,
            Attendance.group_type,
            Attendance.sex,
            Attendance.count,
            Attendance.offerings,
            Attendance.monthly_offering,
        )
        .select_from(Service)
        .join(Attendance, Service.service_id == Attendance.service_id)
        .order_by(Service.service_date.desc(), 
                  Attendance.group_type.desc())  # This puts Monthly_Offering first
    )

    rows = db.execute(stmt).all()
    if not rows:
        return pd.DataFrame(
            columns=[
                "service_id",
                "service_name",
                "service_date",
                "service_time",
                "elder_sessions",
                "attendance_id",
                "group_type",
                "sex",
                "count",
                "offerings",
                "monthly_offering",
            ]
        )

    df = pd.DataFrame(rows)
    return df

# =========================================================
# CLEAN OFFERING VALUE
# =========================================================

def _clean_offering(value):
    """
    Convert offering formats like:
    '1,489,050/=' -> 1489050
    '450000' -> 450000
    '' or None -> None
    """

    if value is None:
        return None

    s = str(value).strip()

    if s == "" or s.lower() == "nan":
        return None

    # Remove formatting
    s = s.replace(",", "")
    s = s.replace("/=", "")
    s = s.replace("/", "")
    s = s.replace("=", "")
    s = s.strip()

    try:
        return int(float(s))
    except ValueError:
        return None


# =========================================================
# IMPORT EXCEL DATA
# =========================================================

def import_excel(db: Session, file_like) -> int:

    # Read Excel
    df = pd.read_excel(file_like)

    if df.empty:
        return 0

    # -----------------------------------------------------
    # Validate required columns
    # -----------------------------------------------------

    required_columns = [
        "service_name",
        "service_date",
        "group_type",
        "sex",
        "count"
    ]

    missing_columns = [c for c in required_columns if c not in df.columns]

    if missing_columns:
        raise ValueError(f"Missing columns in Excel file: {missing_columns}")

    # -----------------------------------------------------
    # Ensure service_time column exists
    # -----------------------------------------------------

    if "service_time" not in df.columns:
        df["service_time"] = "Morning"

    inserted_rows = 0

    # -----------------------------------------------------
    # Process each row
    # -----------------------------------------------------

    for _, row in df.iterrows():

        service_name = str(row["service_name"]).strip()

        service_date = pd.to_datetime(
            row["service_date"]
        ).date()

        service_time = str(
            row.get("service_time", "Morning")
        ).strip() or "Morning"

        group_type = str(row["group_type"]).strip()
        sex = str(row["sex"]).strip()

        count = int(row["count"])

        offerings = _clean_offering(
            row.get("offerings", None)
        )
        
        monthly_offering = _clean_offering(
        row.get("monthly_offering", None)
        )

        # -------------------------------------------------
        # Check if service already exists
        # -------------------------------------------------

        stmt = select(Service.service_id).where(
            and_(
                Service.service_name == service_name,
                Service.service_date == service_date
            )
        )

        service_id = db.execute(stmt).scalar_one_or_none()

        # -------------------------------------------------
        # Create service if not exists
        # -------------------------------------------------

        if service_id is None:

            service = Service(
                service_name=service_name,
                service_date=service_date,
                service_time=service_time,
                elder_sessions=1
            )

            db.add(service)
            db.flush()   # get service_id without committing

            service_id = service.service_id

        # -------------------------------------------------
        # Insert attendance
        # -------------------------------------------------

        attendance = Attendance(
            service_id=int(service_id),
            group_type=group_type,
            sex=sex,
            count=count,
            offerings=offerings,
            monthly_offering=monthly_offering
        )

        db.add(attendance)

        inserted_rows += 1

    # -----------------------------------------------------
    # Commit all inserts
    # -----------------------------------------------------

    db.commit()

    return inserted_rows

# service_layer.py

def _style_fig(fig):
    """Apply a dark-theme style so charts are visible on the UI background."""
    if fig is None:
        return None
    fig.update_layout(
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        font_color="#e5e7eb",
        xaxis=dict(gridcolor="rgba(148,163,184,0.3)"),
        yaxis=dict(gridcolor="rgba(148,163,184,0.3)"),
        legend=dict(font=dict(color="#e5e7eb")),
    )
    return fig


def generate_dashboard(df: pd.DataFrame, year_option, selected_date: date):
    """
    Generate dashboard charts for attendance.

    Returns:
        total: int, total attendance count
        fig_trend: plotly line chart for trend
        fig_monthly: plotly bar chart for monthly attendance
        fig_elders: plotly pie chart for elders
        fig_children: plotly pie chart for children
        debug_info: list of debug strings
    """
    import plotly.express as px
    import pandas as pd
    from datetime import datetime

    debug_info = []

    if df.empty:
        debug_info.append("DataFrame is empty.")
        fig_empty = px.line(x=[0], y=[0], title="No Data")
        fig_empty = _style_fig(fig_empty)
        return 0, fig_empty, fig_empty, fig_empty, fig_empty, debug_info

    df = df.copy()
    # Ensure service_date is datetime
    df["service_date"] = pd.to_datetime(df["service_date"], errors="coerce")
    debug_info.append(f"Service dates range: {df['service_date'].min()} to {df['service_date'].max()}")

    # Ensure count is numeric
    df["count"] = pd.to_numeric(df["count"], errors="coerce").fillna(0)
    total = int(df["count"].sum())
    debug_info.append(f"Total attendance: {total}")

    # -------------------------
    # TREND CHART
    # -------------------------
    if year_option == "Default (Recent Weeks)":
        max_dt = df["service_date"].max()
        if pd.isna(max_dt):
            max_dt = pd.Timestamp(datetime.today().date())
        start_dt = max_dt - pd.Timedelta(days=56)

        df_trend = df[df["service_date"] >= start_dt].copy()
        debug_info.append(f"Trend date range: {df_trend['service_date'].min()} to {df_trend['service_date'].max()}")

        if df_trend.empty:
            df_trend = pd.DataFrame({"week_start": [start_dt], "count": [0]})
            fig_trend = px.line(
                df_trend,
                x="week_start",
                y="count",
                title="Recent Attendance Trend (Weekly) [No Data]",
            )
        else:
            df_trend["week_start"] = df_trend["service_date"].dt.to_period("W").apply(lambda p: p.start_time)
            trend = df_trend.groupby("week_start")["count"].sum().reset_index().sort_values("week_start")
            fig_trend = px.line(
                trend,
                x="week_start",
                y="count",
                title="Recent Attendance Trend (Weekly)",
            )

        df_month = df.copy()
    else:
        year_int = int(year_option)
        df_year = df[df["service_date"].dt.year == year_int].copy()
        title_suffix = str(year_int) if not df_year.empty else "All Years"
        if df_year.empty:
            df_year = df.copy()

        df_trend = df_year.copy()
        if df_trend.empty:
            df_trend = pd.DataFrame({"month_start": [datetime.today()], "count": [0]})
            fig_trend = px.line(
                df_trend,
                x="month_start",
                y="count",
                title=f"Attendance Trend for {title_suffix} [No Data]",
            )
        else:
            df_trend["month_start"] = df_trend["service_date"].dt.to_period("M").dt.to_timestamp()
            trend = df_trend.groupby("month_start")["count"].sum().reset_index().sort_values("month_start")
            fig_trend = px.line(
                trend,
                x="month_start",
                y="count",
                title=f"Attendance Trend for {title_suffix}",
            )

        df_month = df_year

    # -------------------------
    # MONTHLY BAR CHART
    # -------------------------
    if df_month.empty:
        monthly = pd.DataFrame({"month_start": [datetime.today()], "count": [0]})
        fig_monthly = px.bar(
            monthly,
            x="month_start",
            y="count",
            title="Monthly Attendance [No Data]",
        )
    else:
        df_month["month_start"] = df_month["service_date"].dt.to_period("M").dt.to_timestamp()
        monthly = df_month.groupby("month_start")["count"].sum().reset_index().sort_values("month_start")
        fig_monthly = px.bar(
            monthly,
            x="month_start",
            y="count",
            title="Monthly Attendance",
        )

    # -------------------------
    # PIE CHARTS FOR SELECTED DATE
    # -------------------------
    selected_dt = pd.to_datetime(selected_date)
    df_date = df[df["service_date"].dt.date == selected_dt.date()].copy()
    debug_info.append(f"Selected date: {selected_dt.date()}, Records: {len(df_date)}")

    df_date["group_type_clean"] = df_date["group_type"].astype(str).str.strip().str.title()

    # Elders
    elders = df_date[df_date["group_type_clean"].str.contains("Elders")]
    elders_gender = elders.groupby("sex")["count"].sum().reset_index()
    if elders_gender.empty:
        fig_elders = px.pie(
            names=["No Data"],
            values=[0],
            title=f"Elders Distribution ({selected_dt.date()})",
        )
    else:
        fig_elders = px.pie(
            elders_gender, names="sex", values="count",
            title=f"Elders Distribution by Sex ({selected_dt.date()})"
        )

    # Children
    children = df_date[df_date["group_type_clean"] == "Children"]
    children_gender = children.groupby("sex")["count"].sum().reset_index()
    if children_gender.empty:
        fig_children = px.pie(
            names=["No Data"],
            values=[0],
            title=f"Children Distribution ({selected_dt.date()})",
        )
    else:
        fig_children = px.pie(
            children_gender,
            names="sex",
            values="count",
            title=f"Children Distribution by Sex ({selected_dt.date()})",
        )

    # Apply dark theme styling so they contrast with the app background
    fig_trend = _style_fig(fig_trend)
    fig_monthly = _style_fig(fig_monthly)
    fig_elders = _style_fig(fig_elders)
    fig_children = _style_fig(fig_children)

    return total, fig_trend, fig_monthly, fig_elders, fig_children, debug_info

def export_report(df: pd.DataFrame, selected_year: int) -> io.BytesIO:
    df = df.copy()
    df["service_date"] = pd.to_datetime(df["service_date"])
    df = df[df["service_date"].dt.year == int(selected_year)]

    if "offerings" in df.columns:
        df["offerings"] = df["offerings"].fillna("")
        df["offerings"] = df["offerings"].apply(lambda x: f"{int(x):,}/=" if x != "" else "")

    df = df.drop(columns=["service_id", "attendance_id", "elder_sessions"], errors="ignore")

    df = df.rename(
        columns={
            "service_name": "Service",
            "service_date": "Date",
            "service_time": "Time",
            "group_type": "Group",
            "sex": "Gender",
            "count": "Attendance",
            "offerings": "Offering",
            "monthly_offering": "Monthly Offering",
        }
    )

    summary = df.groupby(["Service", "Date"])["Attendance"].sum().reset_index()

    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="xlsxwriter") as writer:
        df.to_excel(writer, index=False, sheet_name="Attendance")
        summary.to_excel(writer, index=False, sheet_name="Summary")

    buffer.seek(0)
    return buffer


def check_admin_password(password: str | None) -> bool:
    admin_pw = os.getenv("ADMIN_PASSWORD", "1234")
    return bool(password) and password == admin_pw

