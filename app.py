from dotenv import load_dotenv

load_dotenv()

from flask import Flask, jsonify, render_template, session, redirect, url_for

from authentication.csrf import get_csrf_token
from config import Config
from database.connection import DatabaseConnection


_DASHBOARD_PAGES = {
    "daily-checkin": ("Daily Check-in", "dashboard_page.html"),
    "ai-prediction": ("AI Prediction", "dashboard_page.html"),
    "analytics": ("Analytics", "dashboard_page.html"),
    "reports": ("Reports", "dashboard_page.html"),
    "settings": ("Settings", "dashboard_page.html"),
}


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    app.secret_key = app.config["SECRET_KEY"]

    app.config.setdefault("SESSION_COOKIE_HTTPONLY", True)
    app.config.setdefault("SESSION_COOKIE_SAMESITE", "Lax")
    app.config.setdefault("SESSION_COOKIE_SECURE", app.config.get("ENV") == "production")
    app.config.setdefault("PERMANENT_SESSION_LIFETIME", 3600)
    app.extensions["database"] = DatabaseConnection(app.config)
    app.extensions["rate_limits"] = {}

    from authentication.routes import auth_bp
    from machine_learning.routes import machine_learning_bp
    from wellness.routes import wellness_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(wellness_bp)
    app.register_blueprint(machine_learning_bp)

    @app.get("/")
    def index():
        return render_template("landing.html")

    @app.get("/dashboard")
    def dashboard():
        if not session.get("user_id"):
            return redirect(url_for("auth.login_page"))
        return render_template(
            "dashboard.html",
            page_title="Overview",
            **dashboard_context("overview"),
        )

    @app.get("/dashboard/<page>")
    def dashboard_page(page):
        if not session.get("user_id"):
            return redirect(url_for("auth.login_page"))
        page_info = _DASHBOARD_PAGES.get(page)
        if page_info is None:
            return not_found(None)
        page_title, template = page_info
        return render_template(
            template,
            page=page,
            page_title=page_title,
            **dashboard_context(page),
        )

    def dashboard_context(current_page):
        pages = [
            ("overview", "Overview", "◈", url_for("dashboard")),
            ("daily-checkin", "Daily Check-in", "＋", url_for("dashboard_page", page="daily-checkin")),
            ("ai-prediction", "AI Prediction", "✧", url_for("dashboard_page", page="ai-prediction")),
            ("analytics", "Analytics", "⌁", url_for("dashboard_page", page="analytics")),
            ("reports", "Reports", "▤", url_for("dashboard_page", page="reports")),
            ("settings", "Settings", "⚙", url_for("dashboard_page", page="settings")),
        ]
        return {
            "current_page": current_page,
            "csrf_token": get_csrf_token(),
            "nav_items": [
                {"id": page_id, "label": label, "icon": icon, "href": href}
                for page_id, label, icon, href in pages
            ],
        }

    @app.get("/reset-password/<token>")
    def reset_password_page(token):
        return render_template("reset_password.html", token=token, csrf_token=get_csrf_token())

    @app.get("/health")
    def health():
        database_connected = app.extensions["database"].health_check()
        return jsonify({
            "status": "ok" if database_connected else "degraded",
            "service": "MindCare AI",
            "database": "connected" if database_connected else "unavailable",
        }), 200 if database_connected else 503

    @app.get("/api/health")
    def api_health():
        database_connected = app.extensions["database"].health_check()
        return jsonify({
            "success": database_connected,
            "status": "ok" if database_connected else "degraded",
            "data": {
                "service": "MindCare AI",
                "database": "connected" if database_connected else "unavailable",
            },
        }), 200 if database_connected else 503

    @app.errorhandler(404)
    def not_found(_error):
        return jsonify({
            "success": False,
            "error": {"code": "NOT_FOUND", "message": "Resource not found."},
        }), 404

    @app.errorhandler(500)
    def internal_error(_error):
        return jsonify({
            "success": False,
            "error": {"code": "INTERNAL_ERROR", "message": "An unexpected error occurred."},
        }), 500

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    return app


app = create_app()


if __name__ == "__main__":
    app.run(
        host=app.config["HOST"],
        port=app.config["PORT"],
        debug=app.config["DEBUG"],
    )
