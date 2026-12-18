import hashlib
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_user, logout_user
from flask_wtf import FlaskForm
from wtforms import EmailField, PasswordField, SubmitField
from wtforms.validators import DataRequired, Email

from app import STOCKS, db
from app.models import ActivityLog, AIRecommendation, Admin, LoginHistory, Transaction, User


admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


class AdminLoginForm(FlaskForm):
    email = EmailField("Administrator email", validators=[DataRequired(), Email()])
    password = PasswordField("Password", validators=[DataRequired()])
    submit = SubmitField("Sign in")


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for("admin.login", next=request.full_path))
        if not isinstance(current_user._get_current_object(), Admin):
            flash("Administrator access is required.", "error")
            return redirect(url_for("admin.login"))
        return view(*args, **kwargs)

    return wrapped


@admin_bp.route("/login", methods=["GET", "POST"])
def login():
    if isinstance(current_user._get_current_object(), Admin):
        return redirect(url_for("admin.dashboard"))
    form = AdminLoginForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        identifier_hash = hashlib.sha256(email.encode("utf-8")).hexdigest()
        ip_hash = hashlib.sha256((request.remote_addr or "unknown").encode("utf-8")).hexdigest()
        window_start = datetime.now(timezone.utc) - timedelta(minutes=15)
        recent_failures = LoginHistory.query.filter_by(
            identifier_hash=identifier_hash,
            ip_hash=ip_hash,
            successful=False,
        ).filter(LoginHistory.created_at >= window_start).count()
        admin = Admin.query.filter_by(email=email).first()
        if recent_failures >= 5:
            flash("Sign-in is temporarily unavailable. Please try again in 15 minutes.", "error")
        elif admin and admin.is_active and admin.check_password(form.password.data):
            LoginHistory.query.filter_by(identifier_hash=identifier_hash, ip_hash=ip_hash, successful=False).delete()
            login_user(admin, remember=False, fresh=True)
            db.session.add(LoginHistory(
                identifier_hash=identifier_hash,
                ip_hash=ip_hash,
                successful=True,
            ))
            db.session.add(ActivityLog(actor=admin.email, action="admin_login", details="Administrator signed in."))
            db.session.commit()
            return redirect(url_for("admin.dashboard"))
        else:
            db.session.add(LoginHistory(
                identifier_hash=identifier_hash,
                ip_hash=ip_hash,
                successful=False,
            ))
            db.session.commit()
            flash("Administrator email or password is incorrect.", "error")
    return render_template("admin/login.html", form=form, configured=bool(current_app.config.get("ADMIN_EMAIL")))


@admin_bp.route("/logout", methods=["POST"])
@admin_required
def logout():
    db.session.add(ActivityLog(actor=current_user.email, action="admin_logout", details="Administrator signed out."))
    db.session.commit()
    logout_user()
    return redirect(url_for("admin.login"))


@admin_bp.route("/")
@admin_required
def dashboard():
    users = User.query.order_by(User.created_at.desc()).limit(100).all()
    recommendations = AIRecommendation.query.order_by(AIRecommendation.created_at.desc()).limit(12).all()
    activity = ActivityLog.query.order_by(ActivityLog.created_at.desc()).limit(20).all()
    total_users = User.query.count()
    active_users = User.query.filter_by(is_active=True).count()
    total_transactions = Transaction.query.count()
    successful_logins = LoginHistory.query.filter_by(successful=True).count()
    return render_template(
        "admin/dashboard.html",
        users=users,
        recommendations=recommendations,
        activity=activity,
        total_users=total_users,
        active_users=active_users,
        total_transactions=total_transactions,
        total_stocks=len(STOCKS),
        successful_logins=successful_logins,
        market_data_configured=bool(current_app.config.get("MARKET_DATA_API_KEY")),
    )


@admin_bp.route("/customers/<int:user_id>/toggle", methods=["POST"])
@admin_required
def toggle_customer(user_id):
    user = db.session.get(User, user_id)
    if not user:
        flash("That customer account could not be found.", "error")
        return redirect(url_for("admin.dashboard"))
    user.is_active = not user.is_active
    db.session.add(ActivityLog(
        actor=current_user.email,
        action="customer_activated" if user.is_active else "customer_deactivated",
        details=f"Customer account {user.email} was {'activated' if user.is_active else 'deactivated'}.",
    ))
    db.session.commit()
    flash(f"{user.email} is now {'active' if user.is_active else 'deactivated'}.", "success")
    return redirect(url_for("admin.dashboard"))
