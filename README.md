# 🌧️ AquaShield AI – Monsoon Rainfall Risk Assessment System

AquaShield AI is a regional monsoon rainfall-risk assessment system covering **36 IMD subdivisions across India**. It combines historical rainfall analysis, Machine Learning, real-time weather forecasts, river-flow monitoring, and an AI-powered disaster assistant to provide insights into seasonal rainfall conditions and potential weather-related risks.

The system offers two types of assessment:

- **Observed Seasonal Risk:** Classifies completed June–September rainfall as Low, Medium, or High based on historical regional averages.
- **Early-Season Prediction:** Uses Logistic Regression to predict seasonal rainfall categories from June–July or June–August rainfall data.

> Note: Risk categories represent rainfall anomalies relative to historical averages, not confirmed flood events.

## ✨ Key Features

- **Regional Risk Assessment:** Analyses rainfall patterns across 36 IMD subdivisions using historical data (1901–2015).
- **ML-Based Prediction:** Uses Logistic Regression to generate early-season rainfall outlooks with class probabilities.
- **Weather Insights:** Integrates Open-Meteo for rainfall forecasts and travel advisories.
- **River Flow Outlook:** Uses the Open-Meteo Flood API (Copernicus GloFAS) to analyse river discharge trends.
- **AI Disaster Assistant:** Provides context-aware risk explanations, personalised precautions, travel guidance, and emergency information.
- **Interactive Maps:** Supports location search and IMD subdivision mapping using OpenStreetMap.
- **PDF Reports:** Generates downloadable reports containing rainfall assessments, weather advisories, and river-flow insights.

## 🛠️ Tech Stack

| Category | Technologies |
|---|---|
| Language | Python, JavaScript |
| Backend | Flask |
| Machine Learning | Scikit-learn, Logistic Regression |
| Data Processing | Pandas, NumPy |
| Frontend | HTML, CSS, JavaScript |
| Database | SQLite |
| APIs | Open-Meteo, OpenStreetMap |
| PDF Generation | jsPDF |

## 📊 ML Model Performance

The model was trained on historical rainfall data from 1901–2000 and evaluated on unseen data from 2001–2015.

| Months Used | Accuracy | Macro F1-Score |
|---|---:|---:|
| June | 52.7% | 0.43 |
| June–July | 67.0% | 0.59 |
| June–August | 79.2% | 0.72 |

June-only predictions are disabled due to insufficient predictive performance. Accuracy improves as more seasonal rainfall data becomes available.

For detailed methodology and evaluation, see [`ML_MODEL_TRAINING.md`](ML_MODEL_TRAINING.md).

## 📁 Project Structure

```text
AquaShield AI/
├── backend/
│   ├── app.py
│   ├── predict.py
│   ├── chatbot.py
│   ├── aquashield_flood_model.joblib
│   ├── evaluation.json
│   ├── subdivision_rainfall_avg.json
│   ├── test_app.py
│   └── requirements.txt
│
├── training/
│   └── train_model.py
│
├── frontend/
│   ├── index.html
│   ├── style.css
│   ├── chat.js
│   ├── chat.css
│   ├── style.js
│   ├── river.js
│   └── report.js
│
└── ML_MODEL_TRAINING.md
```

## 🚀 Installation & Setup

**1. Clone the repository**

```bash
git clone https://github.com/YOUR-USERNAME/AquaShield-AI.git
cd AquaShield-AI/backend
```

**2. Create and activate a virtual environment**

```bash
python -m venv venv
source venv/bin/activate
```

For Windows:

```bash
venv\Scripts\activate
```

**3. Install dependencies**

```bash
pip install -r requirements.txt
```

**4. Run the application**

```bash
python app.py
```

For macOS users if port 5000 is occupied:

```bash
PORT=5001 python app.py
```

Open `http://localhost:5000` in your browser (or port 5001 if applicable).

## 🔌 API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Server and model status |
| GET | `/subdivisions` | Supported IMD subdivisions |
| POST | `/predict` | Seasonal classification and ML prediction |
| POST | `/chat` | AI disaster assistant |
| GET | `/model-info` | Model evaluation metrics |

## 📚 Data Sources

- Historical rainfall: Kaggle – Rainfall in India (1901–2015), based on IMD data.
- Weather forecasts: [Open-Meteo](https://open-meteo.com/)
- River discharge: [Copernicus GloFAS](https://www.globalfloods.eu/)
- Location search: [OpenStreetMap](https://www.openstreetmap.org/)

## ⚠️ Limitations

- Risk categories represent rainfall anomalies, not verified flood events.
- Predictions are available at the IMD subdivision level, not street level.
- Live rainfall estimates may differ from historical IMD measurements.
- River-flow trends are not official flood-stage warnings.

## 🔮 Future Scope

- Validate predictions against historical flood-event records.
- Improve model performance through feature engineering and additional validation.
- Explore Deep Learning approaches.
- Incorporate more localised geographical and rainfall data.

## 👩‍💻 Author

* Kashish Arora *
B.Tech – Computer Science and Engineering
