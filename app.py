import os
from flask import Flask, render_template
from flask_login import LoginManager, current_user
from flask_wtf.csrf import CSRFProtect
from config import Config
from models import Escalation, User, db

login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message_category = "info"
csrf = CSRFProtect()


def create_app(config_object=Config):
    app = Flask(__name__)
    app.config.from_object(config_object)

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    from routes.auth import auth_bp
    from routes.resident import resident_bp
    app.register_blueprint(auth_bp)
    from routes.officer import officer_bp
    from routes.files import files_bp
    from routes.admin import admin_bp
    from services.workflow import is_overdue
    app.register_blueprint(resident_bp)
    app.register_blueprint(officer_bp)
    app.register_blueprint(files_bp)
    app.register_blueprint(admin_bp)
    app.jinja_env.globals["is_overdue"] = is_overdue

    @app.context_processor
    def inject_escalation_count():
        if current_user.is_authenticated and current_user.role == "admin":
            return {"open_escalation_count": Escalation.query.filter_by(status="Open").count()}
        return {"open_escalation_count": 0}

    @app.errorhandler(413)
    def file_too_large(_error):
        return "The uploaded file is too large (maximum 5 MB).", 413

    @app.route("/")
    def home():
        return render_template("home.html")

    with app.app_context():
        db.create_all()

    return app

app = create_app()

if __name__ == "__main__":
    from services.scheduler import is_reloader_parent, start_scheduler

    if not is_reloader_parent(debug=True):
        start_scheduler(app)
    app.run(debug=True)
