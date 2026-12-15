"""
AquaShield AI - Backend API
Serves monsoon (June-September) flood-risk predictions from the trained
Logistic Regression model, and also serves the frontend, so the whole app
runs from one server.

Run locally with:  python app.py
Then open:         http://localhost:5000
(Set PORT=5001 first if port 5000 is taken - e.g. AirPlay Receiver on macOS.)
"""
import os
from pathlib import Path

from flask import Flask, request, jsonify, send_from_directory

from predict import predict_flood_risk, list_subdivisions, get_normal_rainfall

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
    Expects JSON body:
    {
        "subdivision": "KERALA",
        "jun": 650, "jul": 900, "aug": 850, "sep": 500
    }
    Returns:
    {
        "risk": "High",
        "probabilities": {"High": 0.932, "Low": 0.0, "Medium": 0.068},
        "normal_rainfall": {"JUN": 654.3, "JUL": 701.0, "AUG": 422.0, "SEP": 245.6}
    }
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data:
        return jsonify({"error": "Missing or invalid JSON body"}), 400

    required = ["subdivision", "jun", "jul", "aug", "sep"]
    missing = [k for k in required if k not in data]
    if missing:
        return jsonify({"error": f"Missing fields: {missing}"}), 400

    try:
        result = predict_flood_risk(
            subdivision=data["subdivision"],
            jun=float(data["jun"]),
            jul=float(data["jul"]),
            aug=float(data["aug"]),
            sep=float(data["sep"]),
        )
        result["normal_rainfall"] = get_normal_rainfall(data["subdivision"])
        return jsonify(result)
    except (ValueError, TypeError) as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        return jsonify({"error": "Prediction failed", "detail": str(e)}), 500


if __name__ == "__main__":
    app.run(debug=True, port=int(os.environ.get("PORT", 5000)))
