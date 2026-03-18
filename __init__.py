import os

from flask import Flask, url_for
from dotenv import load_dotenv

from .db import init_db
from .routes import bp


def create_app() -> Flask:
    load_dotenv()

    app = Flask(__name__)
    app.secret_key = os.getenv("FLASK_SECRET_KEY", "dev-secret-key")

    init_db(os.getenv("DATABASE_URL"))

    # Global brand context: church name + logo URL
    @app.context_processor
    def inject_brand():
        return {
            "CHURCH_NAME": os.getenv("CHURCH_NAME", "KKKT CHANGANYIKENI"),
            "church_logo_url": url_for("static", filename="church-logo.png"),
        }

    app.register_blueprint(bp)
    return app

