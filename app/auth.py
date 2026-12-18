import hashlib
from datetime import datetime, timedelta, timezone

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_user, logout_user
from flask_wtf import FlaskForm
from wtforms import EmailField, PasswordField, StringField, SubmitField
from wtforms.validators import DataRequired, Email, EqualTo, Length
import boto3

from app import db
from app.models import ActivityLog, LoginHistory, User


auth_bp = Blueprint("auth", __name__)


class LoginForm(FlaskForm):
    email = EmailField("Email", validators=[DataRequired(), Email()])
    password = PasswordField("Password", validators=[DataRequired()])
    submit = SubmitField("Sign in")


class RegisterForm(FlaskForm):
    name = StringField("Full name", validators=[DataRequired(), Length(min=2, max=100)])
    email = EmailField("Email", validators=[DataRequired(), Email(), Length(max=254)])
    password = PasswordField("Password", validators=[DataRequired(), Length(min=8, message="Use at least 8 characters.")])
    confirm_password = PasswordField("Confirm password", validators=[DataRequired(), EqualTo("password", message="Passwords must match.")])
    submit = SubmitField("Create account")


class ForgotForm(FlaskForm):
    email = EmailField("Email", validators=[DataRequired(), Email()])
    submit = SubmitField("Send reset link")


class ResetForm(FlaskForm):
    password = PasswordField("New password", validators=[DataRequired(), Length(min=8)])
    confirm_password = PasswordField("Confirm password", validators=[DataRequired(), EqualTo("password")])
    submit = SubmitField("Update password")


def _serializer():
    return URLSafeTimedSerializer(current_app.config["RESET_TOKEN_SECRET"], salt="stocker-password-reset")


def _login_hash(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    form = RegisterForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        if User.query.filter_by(email=email).first():
            form.email.errors.append("An account with this email already exists.")
        else:
            user = User(name=form.name.data.strip(), email=email)
            user.set_password(form.password.data)
            db.session.add(user)
            db.session.commit()
            login_user(user, remember=True)
            flash("Your account is ready. Welcome to STOCKER.", "success")
            return redirect(url_for("main.dashboard"))
    return render_template("auth/register.html", form=form)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data.strip().lower()).first()
        identifier_hash = _login_hash(form.email.data.strip().lower())
        ip_hash = _login_hash(request.remote_addr or "unknown")
        window_start = datetime.now(timezone.utc) - timedelta(minutes=15)
        recent_failures = LoginHistory.query.filter_by(
            identifier_hash=identifier_hash,
            ip_hash=ip_hash,
            successful=False,
        ).filter(LoginHistory.created_at >= window_start).count()
        if recent_failures >= 5:
            flash("Sign-in is temporarily unavailable. Please try again in 15 minutes.", "error")
        elif user and user.is_active and user.check_password(form.password.data):
            LoginHistory.query.filter_by(identifier_hash=identifier_hash, ip_hash=ip_hash, successful=False).delete()
            db.session.add(LoginHistory(
                user_id=user.id,
                identifier_hash=identifier_hash,
                ip_hash=ip_hash,
                successful=True,
            ))
            db.session.add(ActivityLog(actor=user.email, action="customer_login", details="Customer signed in."))
            db.session.commit()
            login_user(user, remember=True)
            next_page = request.args.get("next", "")
            if not next_page.startswith("/") or next_page.startswith("//"):
                next_page = url_for("main.dashboard")
            return redirect(next_page)
        else:
            db.session.add(LoginHistory(
                identifier_hash=identifier_hash,
                ip_hash=ip_hash,
                successful=False,
            ))
            db.session.commit()
            flash("Email or password is incorrect.", "error")
    return render_template("auth/login.html", form=form)


@auth_bp.route("/logout", methods=["POST"])
def logout():
    if current_user.is_authenticated:
        db.session.add(ActivityLog(actor=current_user.email, action="customer_logout", details="Customer signed out."))
        db.session.commit()
    logout_user()
    flash("You have been signed out.", "info")
    return redirect(url_for("main.home"))


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    form = ForgotForm()
    reset_url = None
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data.strip().lower()).first()
        if user:
            token = _serializer().dumps(user.email)
            reset_url = url_for("auth.reset_password", token=token, _external=True)
            current_app.logger.info("Password reset requested for an account.")
            sender = current_app.config.get("PASSWORD_RESET_SENDER")
            if sender:
                try:
                    boto3.client("ses", region_name=current_app.config["AWS_REGION"]).send_email(
                        Source=sender,
                        Destination={"ToAddresses": [user.email]},
                        Message={
                            "Subject": {"Data": "Reset your STOCKER password"},
                            "Body": {"Text": {"Data": f"Use this link within one hour to reset your password: {reset_url}"}},
                        },
                    )
                except Exception:
                    current_app.logger.exception("Password reset email could not be sent.")
        flash("If an account exists for that email, password reset instructions are ready.", "info")
    return render_template("auth/forgot_password.html", form=form, reset_url=reset_url if current_app.debug else None)


@auth_bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    try:
        email = _serializer().loads(token, max_age=3600)
    except (BadSignature, SignatureExpired):
        flash("That reset link is invalid or has expired.", "error")
        return redirect(url_for("auth.forgot_password"))

    user = User.query.filter_by(email=email).first()
    if not user:
        flash("That reset link is invalid or has expired.", "error")
        return redirect(url_for("auth.forgot_password"))
    form = ResetForm()
    if form.validate_on_submit():
        user.set_password(form.password.data)
        db.session.commit()
        flash("Your password has been updated. Sign in to continue.", "success")
        return redirect(url_for("auth.login"))
    return render_template("auth/reset_password.html", form=form)
