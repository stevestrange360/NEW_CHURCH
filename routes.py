from __future__ import annotations

import os
from datetime import date

import pandas as pd
import plotly.io as pio
from flask import (
    Blueprint,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from sqlalchemy import select

from . import db as db_module
from .models import Service
from .service_layer import (
    check_admin_password,
    delete_attendance,
    export_report,
    generate_dashboard,
    get_attendance_df,
    get_latest_service,
    import_excel,
    insert_attendance,
    insert_service,
    update_attendance,
)

bp = Blueprint("main", __name__)


def _require_login():
    if not session.get("logged_in"):
        return redirect(url_for("main.login"))
    return None


# -----------------------
# Login / Logout
# -----------------------
@bp.get("/login")
def login():
    if session.get("logged_in"):
        return redirect(url_for("main.home"))
    return render_template("login.html")


@bp.post("/login")
def login_post():
    username = (request.form.get("username") or "").strip()
    password = request.form.get("password") or ""

    expected_user = os.getenv("APP_USERNAME", "Changanyikeni")
    expected_pw = os.getenv("APP_PASSWORD", "1234")

    if username == expected_user and password == expected_pw:
        session["logged_in"] = True
        return redirect(url_for("main.home"))

    flash("Invalid login", "danger")
    return redirect(url_for("main.login"))


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("main.login"))


# -----------------------
# Home Page
# -----------------------
@bp.get("/")
def home():
    gate = _require_login()
    if gate:
        return gate

    with db_module.SessionLocal() as db:
        latest = get_latest_service(db)
        df = get_attendance_df(db)

    total = int(df["count"].fillna(0).sum()) if not df.empty else 0
    return render_template("home.html", latest=latest, total=total)


# -----------------------
# Service Routes
# -----------------------
@bp.get("/services/new")
def add_service():
    gate = _require_login()
    if gate:
        return gate
    today_str = date.today().isoformat()
    return render_template("add_service.html", today=today_str)


@bp.post("/services/new")
def add_service_post():
    gate = _require_login()
    if gate:
        return gate

    service_type = request.form.get("service_type") or "Sunday Service"
    service_date = pd.to_datetime(request.form.get("service_date")).date()
    service_time = request.form.get("service_time") or "Morning"
    custom = (request.form.get("custom") or "").strip()

    service_name = f"{service_type} - {custom}" if custom else service_type
    elder_sessions = 2 if service_type == "Sunday Service" else 1

    with db_module.SessionLocal() as db:
        ok = insert_service(
            db,
            service_name=service_name,
            service_date=service_date,
            service_time=service_time,
            elder_sessions=elder_sessions,
        )

        stmt = select(Service).where(
            Service.service_name == service_name,
            Service.service_date == service_date,
        )
        service = db.execute(stmt).scalars().first()
        service_id = service.service_id if service else None

    if ok:
        flash("Service saved successfully!", "success")
    else:
        flash(
            "That service already exists for this date. Please choose a different date or service.",
            "warning",
        )
        return redirect(url_for("main.add_service"))

    return redirect(url_for("main.add_attendance", service_id=service_id))


# -----------------------
# Attendance Routes
# -----------------------
@bp.get("/attendance/new")
def add_attendance():
    gate = _require_login()
    if gate:
        return gate

    service_id_param = request.args.get("service_id")
    last_total = request.args.get("last_total")
    with db_module.SessionLocal() as db:
        selected_service = None
        if service_id_param:
            try:
                selected_service = db.get(Service, int(service_id_param))
            except ValueError:
                selected_service = None

        if selected_service is None:
            selected_service = get_latest_service(db)

    return render_template("add_attendance.html", latest=selected_service, last_total=last_total)


@bp.post("/attendance/new")
def add_attendance_post():
    gate = _require_login()
    if gate:
        return gate

    service_id_param = request.args.get("service_id")
    total_attendance = 0
    
    with db_module.SessionLocal() as db:
        latest = None
        if service_id_param:
            try:
                latest = db.get(Service, int(service_id_param))
            except ValueError:
                latest = None

        if latest is None:
            latest = get_latest_service(db)

        if not latest:
            flash("Please add a service before recording attendance.", "warning")
            return redirect(url_for("main.add_service"))

        service_id = latest.service_id
        elder_sessions = int(latest.elder_sessions)

        # Children - NO MONTHLY OFFERING HERE
        c_male = int(request.form.get("c_male") or 0)
        c_female = int(request.form.get("c_female") or 0)
        total_attendance += c_male + c_female
        insert_attendance(db, service_id=service_id, group_type="Children", sex="Male", count=c_male)
        insert_attendance(db, service_id=service_id, group_type="Children", sex="Female", count=c_female)

        # Elders - NO MONTHLY OFFERING HERE
        if elder_sessions == 2:
            e1_male = int(request.form.get("e1_male") or 0)
            e1_female = int(request.form.get("e1_female") or 0)
            offering1 = int(request.form.get("offering1") or 0)
            e2_male = int(request.form.get("e2_male") or 0)
            e2_female = int(request.form.get("e2_female") or 0)
            offering2 = int(request.form.get("offering2") or 0)

            total_attendance += e1_male + e1_female + e2_male + e2_female

            # Session 1 - NO monthly_offering
            insert_attendance(db, service_id=service_id, group_type="Elders_Session1", sex="Male", count=e1_male)
            insert_attendance(db, service_id=service_id, group_type="Elders_Session1", sex="Female", 
                            count=e1_female, offerings=offering1)
            
            # Session 2 - NO monthly_offering
            insert_attendance(db, service_id=service_id, group_type="Elders_Session2", sex="Male", count=e2_male)
            insert_attendance(db, service_id=service_id, group_type="Elders_Session2", sex="Female", 
                            count=e2_female, offerings=offering2)
        else:
            e_male = int(request.form.get("e_male") or 0)
            e_female = int(request.form.get("e_female") or 0)
            offering = int(request.form.get("offering") or 0)

            total_attendance += e_male + e_female

            # Elders - NO monthly_offering
            insert_attendance(db, service_id=service_id, group_type="Elders", sex="Male", count=e_male)
            insert_attendance(db, service_id=service_id, group_type="Elders", sex="Female", 
                            count=e_female, offerings=offering)
        
        # MONTHLY OFFERING - Create as SEPARATE, INDEPENDENT record
        monthly_offering_value = int(request.form.get("monthly_offering") or 0)
        if monthly_offering_value > 0:
            insert_attendance(
                db, 
                service_id=service_id, 
                group_type="Monthly_Offering", 
                sex="N/A",  # Not applicable
                count=0,  # No attendance
                offerings=0,  # No regular offering
                monthly_offering=monthly_offering_value  # ONLY this has value
            )
            flash(f"Monthly offering of {monthly_offering_value} recorded as independent record.", "info")

    flash(f"Attendance saved (Total: {total_attendance})", "success")
    return redirect(url_for("main.add_attendance", service_id=service_id, last_total=total_attendance))

# -----------------------
# Edit / Update / Delete Records
# -----------------------
@bp.get("/records/edit")
def edit_records():
    gate = _require_login()
    if gate:
        return gate

    with db_module.SessionLocal() as db:
        df = get_attendance_df(db)

    if df.empty:
        flash("No records available.", "warning")
        return render_template("edit_records.html", df=None)

    df["service_date"] = pd.to_datetime(df["service_date"])
    df["year"] = df["service_date"].dt.year
    df["month"] = df["service_date"].dt.month

    years = sorted(df["year"].unique(), reverse=True)
    selected_year = int(request.args.get("year") or years[0])
    df_year = df[df["year"] == selected_year]

    months = sorted(df_year["month"].unique())
    selected_month = int(request.args.get("month") or months[0])
    
    # Filter by selected month
    df_filtered = df_year[df_year["month"] == selected_month].copy()

    if df_filtered.empty:
        flash("No records found for this period.", "warning")
        return render_template(
            "edit_records.html",
            df=[],
            years=years,
            months=months,
            selected_year=selected_year,
            selected_month=selected_month,
            record=None,
        )

    # Separate Monthly Offering records from regular records
    monthly_offering_records = df_filtered[df_filtered["group_type"] == "Monthly_Offering"].copy()
    regular_records = df_filtered[df_filtered["group_type"] != "Monthly_Offering"].copy()
    
    # Create labels for regular records
    if not regular_records.empty:
        regular_records["label"] = (
            regular_records["service_name"]
            + " | "
            + regular_records["service_date"].dt.strftime("%Y-%m-%d")
            + " | "
            + regular_records["group_type"].astype(str)
            + " | "
            + regular_records["sex"].astype(str)
        )
    else:
        regular_records["label"] = []
    
    # Create labels for Monthly Offering records (clearly marked as independent)
    if not monthly_offering_records.empty:
        monthly_offering_records["label"] = (
            "🔵 MONTHLY OFFERING | "
            + monthly_offering_records["service_name"]
            + " | "
            + monthly_offering_records["service_date"].dt.strftime("%Y-%m-%d")
            + " | Amount: "
            + monthly_offering_records["monthly_offering"].fillna(0).astype(int).astype(str)
        )
    else:
        monthly_offering_records["label"] = []
    
    # Combine both types, with Monthly Offering records first (or at top)
    df_combined = pd.concat([monthly_offering_records, regular_records], ignore_index=True)
    
    # If no records at all
    if df_combined.empty:
        flash("No records found for this period.", "warning")
        return render_template(
            "edit_records.html",
            df=[],
            years=years,
            months=months,
            selected_year=selected_year,
            selected_month=selected_month,
            record=None,
        )

    records = df_combined[
        ["attendance_id", "label", "count", "offerings", "monthly_offering", 
         "service_name", "service_date", "group_type", "sex"]
    ].to_dict(orient="records")

    selected_attendance_id = request.args.get("attendance_id")
    record = next((r for r in records if str(r["attendance_id"]) == str(selected_attendance_id)), None)

    return render_template(
        "edit_records.html",
        df=records,
        years=years,
        months=months,
        selected_year=selected_year,
        selected_month=selected_month,
        record=record,
    )


@bp.post("/records/update")
def update_record_post():
    gate = _require_login()
    if gate:
        return gate

    attendance_id = int(request.form.get("attendance_id"))
    
    # Helper function to safely convert to int, handling decimals and empty strings
    def safe_int_conversion(value):
        if value is None or value == "":
            return 0
        try:
            # Convert to float first, then to int (handles '20000.0', '20,000', etc.)
            # Remove any commas and convert to float
            clean_value = str(value).replace(',', '').strip()
            if clean_value == "":
                return 0
            return int(float(clean_value))
        except (ValueError, TypeError):
            return 0
    
    # Get the current record to check its type
    with db_module.SessionLocal() as db:
        from .models import Attendance
        current_record = db.get(Attendance, attendance_id)
        is_monthly_offering = current_record and current_record.group_type == "Monthly_Offering"
    
    # Safely convert all values
    new_count = safe_int_conversion(request.form.get("new_count"))
    new_offering = safe_int_conversion(request.form.get("new_offering"))
    new_monthly_offering = safe_int_conversion(request.form.get("new_monthly_offering"))
    
    password = request.form.get("admin_password")

    if not check_admin_password(password):
        flash("Wrong password.", "danger")
        return redirect(request.referrer or url_for("main.edit_records"))

    with db_module.SessionLocal() as db:
        # For monthly offering records, only update monthly_offering, keep count and offerings as 0
        if is_monthly_offering:
            update_attendance(
                db, 
                attendance_id=attendance_id, 
                new_count=0,  # Monthly offering records don't have attendance
                new_offering=0,  # Monthly offering records don't have regular offering
                new_monthly_offering=new_monthly_offering
            )
            flash("Monthly offering updated successfully.", "success")
        else:
            update_attendance(
                db, 
                attendance_id=attendance_id, 
                new_count=new_count, 
                new_offering=new_offering, 
                new_monthly_offering=new_monthly_offering
            )
            flash("Record updated successfully.", "success")

    return redirect(url_for("main.edit_records"))

@bp.post("/records/delete")
def delete_record_post():
    gate = _require_login()
    if gate:
        return gate

    attendance_id = int(request.form.get("attendance_id"))
    password = request.form.get("admin_password")
    confirm = request.form.get("confirm_delete") == "on"

    if not confirm:
        flash("Please confirm deletion first.", "warning")
        return redirect(request.referrer or url_for("main.edit_records"))

    if not check_admin_password(password):
        flash("Wrong password.", "danger")
        return redirect(request.referrer or url_for("main.edit_records"))

    with db_module.SessionLocal() as db:
        delete_attendance(db, attendance_id=attendance_id)

    flash("Record deleted successfully.", "success")
    return redirect(url_for("main.edit_records"))

# -----------------------
# Import / Export
# -----------------------
@bp.get("/import")
def import_page():
    gate = _require_login()
    if gate:
        return gate
    return render_template("import.html")


@bp.post("/import")
def import_post():
    gate = _require_login()
    if gate:
        return gate

    f = request.files.get("file")
    if not f:
        flash("Please choose an Excel file.", "warning")
        return redirect(url_for("main.import_page"))

    with db_module.SessionLocal() as db:
        inserted = import_excel(db, f)

    flash(f"Data imported successfully ({inserted} rows).", "success")
    return redirect(url_for("main.import_page"))


@bp.get("/export")
def export_page():
    gate = _require_login()
    if gate:
        return gate

    with db_module.SessionLocal() as db:
        df = get_attendance_df(db)

    if df.empty:
        flash("No data available.", "warning")
        return render_template("export.html", years=[])

    df["service_date"] = pd.to_datetime(df["service_date"])
    years = sorted(df["service_date"].dt.year.unique().tolist())
    return render_template("export.html", years=years)


@bp.post("/export")
def export_post():
    gate = _require_login()
    if gate:
        return gate

    selected_year = int(request.form.get("year"))

    with db_module.SessionLocal() as db:
        df = get_attendance_df(db)

    buffer = export_report(df, selected_year)

    return send_file(
        buffer,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"attendance_report_{selected_year}.xlsx",
    )


# -----------------------
# Dashboard (fixed)
# -----------------------
@bp.get("/dashboard")
def dashboard():
    gate = _require_login()
    if gate:
        return gate

    with db_module.SessionLocal() as db:
        df = get_attendance_df(db)

    if df.empty:
        flash("No data available.", "warning")
        return render_template("dashboard.html", empty=True)

    df["service_date"] = pd.to_datetime(df["service_date"])
    years = sorted(df["service_date"].dt.year.unique().tolist())

    year_option = request.args.get("year_option") or "Default (Recent Weeks)"
    if year_option != "Default (Recent Weeks)":
        year_option = int(year_option)

    available_dates = sorted(df["service_date"].dt.date.unique().tolist(), reverse=True)
    selected_date = request.args.get("selected_date")
    selected_date = pd.to_datetime(selected_date).date() if selected_date else available_dates[0]

    total, fig_trend, fig_monthly, fig_elders, fig_children, debug_info = generate_dashboard(
        df, year_option, selected_date
    )

    # Optional: print debug info for troubleshooting
    for line in debug_info:
        print(line)

    charts = {
        # Include Plotly.js with the first chart snippet so the scripts have the
        # library available when they run; others can omit it to avoid duplication.
        "trend": pio.to_html(fig_trend, include_plotlyjs="cdn", full_html=False) if fig_trend else None,
        "monthly": pio.to_html(fig_monthly, include_plotlyjs=False, full_html=False) if fig_monthly else None,
        "elders": pio.to_html(fig_elders, include_plotlyjs=False, full_html=False) if fig_elders else None,
        "children": pio.to_html(fig_children, include_plotlyjs=False, full_html=False) if fig_children else None,
    }

    return render_template(
        "dashboard.html",
        empty=False,
        total=total,
        years=years,
        year_option=year_option,
        available_dates=available_dates,
        selected_date=selected_date,
        charts=charts,
    )

@bp.route("/records/by-date", methods=["GET"], endpoint="records_by_date")
def records_by_date():
    gate = _require_login()
    if gate:
        return gate

    with db_module.SessionLocal() as db:
        df = get_attendance_df(db)

    if df.empty:
        flash("No records available.", "warning")
        return render_template("records_by_date.html", empty=True)

    df["service_date"] = pd.to_datetime(df["service_date"])
    available_dates = sorted(df["service_date"].dt.date.unique().tolist(), reverse=True)
    selected = request.args.get("selected")
    selected = pd.to_datetime(selected).date() if selected else available_dates[0]

    result = df[df["service_date"] == pd.to_datetime(selected)].copy()
    result = result.drop(columns=["service_id", "attendance_id"], errors="ignore").drop_duplicates()

    summary = (
        result.groupby(["service_name", "group_type", "sex"], dropna=False)
        .agg(Attendance=("count", "sum"), Offering=("offerings", "sum"), MonthlyOffering=("monthly_offering", "sum"),)
        .reset_index()
        .rename(columns={"service_name": "Service", "group_type": "Group", "sex": "Sex"})
    )

    # Handle Offering zeros (replace with empty string but keep total calculation)
    summary["Offering"] = summary["Offering"].fillna(0).astype(int)
    offering_total = int(summary["Offering"].sum())
    summary["Offering"] = summary["Offering"].replace(0, "")
    
    # Handle Monthly Offering zeros the same way
    summary["MonthlyOffering"] = summary["MonthlyOffering"].fillna(0).astype(int)
    monthly_offering_total = int(summary["MonthlyOffering"].sum())  # If you want to display this total
    summary["MonthlyOffering"] = summary["MonthlyOffering"].replace(0, "")

    attendance_total = int(summary["Attendance"].fillna(0).sum())

    rows = summary.to_dict(orient="records")

    return render_template(
        "records_by_date.html",
        empty=False,
        available_dates=available_dates,
        selected=selected,
        rows=rows,
        attendance_total=attendance_total,
        offering_total=offering_total,
        monthly_offering_total=monthly_offering_total,  # Optional: if you want to display monthly offering total
    )  