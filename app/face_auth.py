import hashlib
from datetime import datetime, timedelta, timezone

from flask import Blueprint, current_app, jsonify, request, session
from flask_login import current_user, login_required, login_user
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url, options_to_json
from webauthn.helpers.exceptions import InvalidAuthenticationResponse, InvalidRegistrationResponse
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from app import db
from app.models import ActivityLog, FaceCredential, LoginHistory, User


face_auth_bp = Blueprint("face_auth", __name__, url_prefix="/face-auth")


def _rp_id():
    return current_app.config["WEBAUTHN_RP_ID"]


def _origin():
    return current_app.config["WEBAUTHN_ORIGIN"]


def _identifier_hash(email):
    return hashlib.sha256(email.encode("utf-8")).hexdigest()


def _ip_hash():
    return hashlib.sha256((request.remote_addr or "unknown").encode("utf-8")).hexdigest()


def _recent_failures(email_hash):
    since = datetime.now(timezone.utc) - timedelta(minutes=15)
    return LoginHistory.query.filter_by(
        identifier_hash=email_hash,
        ip_hash=_ip_hash(),
        successful=False,
    ).filter(LoginHistory.created_at >= since).count()


@face_auth_bp.post("/registration/options")
@login_required
def registration_options():
    if current_user.get_id().startswith("admin:"):
        return jsonify({"error": "Administrator accounts cannot register customer credentials."}), 403
    payload = request.get_json(silent=True) or {}
    if payload.get("consent") is not True:
        return jsonify({"error": "Explicit consent is required before registering a device passkey."}), 400

    user = db.session.get(User, current_user.id)
    credentials = FaceCredential.query.filter_by(user_id=user.id).all()
    options = generate_registration_options(
        rp_id=_rp_id(),
        rp_name="STOCKER",
        user_id=str(user.id).encode("utf-8"),
        user_name=user.email,
        user_display_name=user.name,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.PREFERRED,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
        exclude_credentials=[
            PublicKeyCredentialDescriptor(id=base64url_to_bytes(item.credential_id))
            for item in credentials
        ],
    )
    session["webauthn_registration_challenge"] = bytes_to_base64url(options.challenge)
    return current_app.response_class(options_to_json(options), mimetype="application/json")


@face_auth_bp.post("/registration/verify")
@login_required
def registration_verify():
    if current_user.get_id().startswith("admin:"):
        return jsonify({"error": "Administrator accounts cannot register customer credentials."}), 403
    challenge = session.pop("webauthn_registration_challenge", None)
    credential = request.get_json(silent=True)
    if not challenge or not isinstance(credential, dict):
        return jsonify({"error": "Registration expired. Please try again."}), 400
    try:
        verified = verify_registration_response(
            credential=credential,
            expected_challenge=base64url_to_bytes(challenge),
            expected_rp_id=_rp_id(),
            expected_origin=_origin(),
            require_user_verification=True,
        )
    except (InvalidRegistrationResponse, ValueError):
        current_app.logger.info("A device credential registration could not be verified.")
        return jsonify({"error": "The device credential could not be verified."}), 400

    if FaceCredential.query.filter_by(credential_id=bytes_to_base64url(verified.credential_id)).first():
        return jsonify({"error": "This device credential is already registered."}), 409
    db.session.add(FaceCredential(
        user_id=current_user.id,
        credential_id=bytes_to_base64url(verified.credential_id),
        public_key=verified.credential_public_key,
        sign_count=verified.sign_count,
    ))
    db.session.add(ActivityLog(actor=current_user.email, action="device_passkey_added", details="Device passkey registered with explicit consent."))
    db.session.commit()
    return jsonify({"message": "Device passkey registered. Your device handles biometric verification; STOCKER stores no face image."})


@face_auth_bp.post("/registration/remove")
@login_required
def registration_remove():
    if current_user.get_id().startswith("admin:"):
        return jsonify({"error": "Not available for administrator accounts."}), 403
    FaceCredential.query.filter_by(user_id=current_user.id).delete()
    db.session.add(ActivityLog(actor=current_user.email, action="device_passkey_removed", details="Device passkey data removed."))
    db.session.commit()
    return jsonify({"message": "All registered device passkeys have been removed."})


@face_auth_bp.post("/login/options")
def login_options():
    payload = request.get_json(silent=True) or {}
    email = str(payload.get("email", "")).strip().lower()
    if not email or len(email) > 254:
        return jsonify({"error": "Enter your account email first."}), 400
    identifier_hash = _identifier_hash(email)
    if _recent_failures(identifier_hash) >= 5:
        return jsonify({"error": "Sign-in is temporarily unavailable. Please try again in 15 minutes."}), 429
    user = User.query.filter_by(email=email, is_active=True).first()
    credentials = FaceCredential.query.filter_by(user_id=user.id).all() if user else []
    if not credentials:
        return jsonify({"error": "No device passkey is registered for this account."}), 404

    options = generate_authentication_options(
        rp_id=_rp_id(),
        allow_credentials=[
            PublicKeyCredentialDescriptor(id=base64url_to_bytes(item.credential_id))
            for item in credentials
        ],
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    session["webauthn_login_challenge"] = bytes_to_base64url(options.challenge)
    session["webauthn_login_user_id"] = user.id
    session["webauthn_login_email_hash"] = identifier_hash
    return current_app.response_class(options_to_json(options), mimetype="application/json")


@face_auth_bp.post("/login/verify")
def login_verify():
    challenge = session.pop("webauthn_login_challenge", None)
    user_id = session.pop("webauthn_login_user_id", None)
    email_hash = session.pop("webauthn_login_email_hash", None)
    credential = request.get_json(silent=True)
    if not challenge or not user_id or not email_hash or not isinstance(credential, dict):
        return jsonify({"error": "Sign-in expired. Please try again."}), 400
    credential_id = credential.get("id")
    stored = FaceCredential.query.filter_by(credential_id=credential_id).first() if credential_id else None
    user = db.session.get(User, user_id)
    if not stored or not user or stored.user_id != user.id or not user.is_active:
        return jsonify({"error": "Device verification failed. Use your email and password instead."}), 401
    if _recent_failures(email_hash) >= 5:
        return jsonify({"error": "Sign-in is temporarily unavailable. Please try again in 15 minutes."}), 429
    try:
        verified = verify_authentication_response(
            credential=credential,
            expected_challenge=base64url_to_bytes(challenge),
            expected_rp_id=_rp_id(),
            expected_origin=_origin(),
            credential_public_key=stored.public_key,
            credential_current_sign_count=stored.sign_count,
            require_user_verification=True,
        )
    except (InvalidAuthenticationResponse, ValueError):
        db.session.add(LoginHistory(
            user_id=user.id,
            identifier_hash=email_hash,
            ip_hash=_ip_hash(),
            successful=False,
        ))
        db.session.commit()
        return jsonify({"error": "Device verification failed. Use your email and password instead."}), 401

    stored.sign_count = verified.new_sign_count
    db.session.add(LoginHistory(
        user_id=user.id,
        identifier_hash=email_hash,
        ip_hash=_ip_hash(),
        successful=True,
    ))
    db.session.add(ActivityLog(actor=user.email, action="device_passkey_login", details="Customer signed in with device verification."))
    db.session.commit()
    login_user(user, remember=True, fresh=True)
    return jsonify({"redirect": "/dashboard"})
