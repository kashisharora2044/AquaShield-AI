"""
AquaShield AI - Backend API
Serves monsoon (June-September) rainfall-risk results and early-season
outlooks (see predict.py), and also serves the frontend, so the whole app
runs from one server.

Run locally with:  python app.py
Then open:         http://localhost:5000
(Set PORT=5001 first if port 5000 is taken - e.g. AirPlay Receiver on macOS.)
"""
import os
from pathlib import Path

from flask import Flask, request, jsonify, send_from_directory

from predict import predict_flood_risk, list_subdivisions, get_normal_rainfall, model_report
from chatbot import respond as chat_respond

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

# Frontend is served from this same app, so requests are same-origin and no CORS is needed.
app = Flask(__name__, static_folder=str(FRONTEND_DIR), static_url_path="")


@app.route("/")
def index():
    """Serve the frontend's index.html so the whole app runs from one server."""
    return send_from_directory(app.static_folder, "index.html")


@app.route("/health", methods=["GET"])
def health():
    """Quick check that the server + model are up."""
    return jsonify({"status": "ok", "model_loaded": True})


@app.route("/subdivisions", methods=["GET"])
def subdivisions():
    """List of region names the model recognizes."""
    return jsonify({"subdivisions": list_subdivisions()})


@app.route("/predict", methods=["POST"])
def predict():
    """
    Expects JSON body (jun required; jul, aug, sep optional but must be in order):
    {"subdivision": "KERALA", "jun": 650, "jul": 900, "aug": 850, "sep": 500}

    All four months  -> season complete: class is OBSERVED   (basis "observed")
    Jun+Jul or +Aug  -> early-season ML OUTLOOK               (basis "model_outlook")
    Jun only         -> 400 (model has no skill from June alone)

    Returns e.g.:
    {
        "risk": "High", "probabilities": {...}, "basis": "observed",
        "months_used": ["JUN","JUL","AUG","SEP"], "season_complete": true,
        "z_score": 2.2, "normal_rainfall": {"JUN": 654.3, ...}
    }
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data:
        return jsonify({"error": "Missing or invalid JSON body"}), 400

    missing = [k for k in ("subdivision", "jun") if k not in data]
    if missing:
        return jsonify({"error": f"Missing fields: {missing}"}), 400

    try:
        months = {}
        for k in ("jun", "jul", "aug", "sep"):
            months[k] = float(data[k]) if data.get(k) is not None else None
        if data.get("jun") is None:
            raise ValueError("'jun' must be a non-negative number of millimetres")
        result = predict_flood_risk(subdivision=data["subdivision"], **months)
        result["normal_rainfall"] = get_normal_rainfall(data["subdivision"])
        return jsonify(result)
    except (ValueError, TypeError) as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        return jsonify({"error": "Prediction failed", "detail": str(e)}), 500


@app.route("/model-info", methods=["GET"])
def model_info():
    """Held-out (2001-2015) evaluation numbers, so the claims are checkable."""
    return jsonify(model_report())


@app.route("/chat", methods=["POST"])
def chat():
    """
    AquaShield AI assistant.
    Body: {
        "message": "Why is it High risk?",
        "context": {            # everything the page currently knows (all optional)
            "location": {"label": "Kochi", "subdivision": "KERALA"},
            "rainfall_used": {"JUN": 650, "JUL": 900, "AUG": 850, "SEP": 500},
            "season": {"year": 2026, "partial": false},
            "forecast": [{"date": "2026-12-17", "mm": 4.2, "prob": 60, "gust": 31}, ...],
            "river": {...}
        },
        "last_intent": "travel"  # optional, helps with follow-ups
    }
    Returns {"reply", "intents", "suggestions", "actions", "severity"}.
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Missing or invalid JSON body"}), 400
    message = data.get("message")
    if not isinstance(message, str) or not message.strip():
        return jsonify({"error": "'message' must be a non-empty string"}), 400
    if len(message) > 1000:
        return jsonify({"error": "'message' is too long (max 1000 characters)"}), 400
    last = data.get("last_intent")
    try:
        return jsonify(chat_respond(message.strip(), data.get("context"), last if isinstance(last, str) else None))
    except Exception as e:  # never leak a stack trace to the chat window
        return jsonify({"error": "Assistant failed", "detail": str(e)}), 500


if __name__ == "__main__":
    app.run(debug=True, port=int(os.environ.get("PORT", 5000)))
