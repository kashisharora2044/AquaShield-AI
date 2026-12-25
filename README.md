# 🌧️ AquaShield AI – Monsoon Rainfall Risk Assessment System

AquaShield AI is a regional monsoon rainfall-risk assessment system covering **36 IMD subdivisions across India**. It combines historical rainfall analysis, Machine Learning, weather forecasts, river-flow monitoring, and an AI-powered disaster assistant to provide insights into seasonal rainfall conditions and potential weather-related risks.

The system provides two types of assessment:

- **Observed Seasonal Risk:** Classifies completed June–September rainfall into Low, Medium, or High categories based on historical regional rainfall averages.
- **Early-Season Prediction:** Uses Logistic Regression to predict seasonal rainfall categories from June–July or June–August rainfall data.

> **Note:** Risk categories represent rainfall anomalies relative to historical regional averages. They do not indicate confirmed flood events.

## ✨ Key Features

- **Regional Rainfall Risk Assessment:** Analyses historical rainfall patterns across 36 IMD subdivisions using data from 1901–2015.
- **ML-Based Seasonal Prediction:** Uses Logistic Regression to generate early-season rainfall outlooks with class probabilities.
- **Weather Insights:** Integrates the Open-Meteo API to provide rainfall forecasts and weather-based travel advisories.
- **River Flow Outlook:** Uses the Open-Meteo Flood API, powered by Copernicus GloFAS data, to analyse river discharge trends.
- **AI Disaster Assistant:** Provides context-aware risk explanations, precautionary recommendations, travel guidance, and emergency information.
- **Interactive Maps:** Supports location search and IMD subdivision mapping using OpenStreetMap.
- **PDF Reports:** Generates downloadable reports containing rainfall assessments, weather advisories, and river-flow insights.

## 🛠️ Tech Stack

| Category | Technologies |
|---|---|
| Programming Languages | Python, JavaScript |
| Backend | Flask |
| Machine Learning | Scikit-learn, Logistic Regression |
| Data Processing | Pandas, NumPy |
| Frontend | HTML, CSS, JavaScript |
| External APIs | Open-Meteo, OpenStreetMap |
| PDF Generation | jsPDF |

## 📊 ML Model Performance

The Logistic Regression model was trained using historical rainfall data from **1901–2000** and evaluated on unseen data from **2001–2015**, following a chronological train-test split.

Model performance was evaluated using Accuracy and Macro F1-Score.

| Months Used for Prediction | Accuracy | Macro F1-Score |
|---|---:|---:|
| June | 52.7% | 0.43 |
| June–July | 67.0% | 0.59 |
| June–August | 79.2% | 0.72 |

**Key Observations:**
- June-only predictions are disabled due to insufficient predictive performance.
- Prediction accuracy improves as more monsoon rainfall data becomes available.
- June–August provides the strongest performance among the evaluated prediction windows.

For detailed methodology, training procedures, and evaluation results, refer to [`ML_MODEL_TRAINING.md`](ML_MODEL_TRAINING.md).

## 📁 Project Structure

```text
AquaShield AI/
│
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
│   ├── style.js
│   ├── chat.js
│   ├── chat.css
│   ├── river.js
│   ├── report.js
│   └── storm.js
│
├── ML_MODEL_TRAINING.md
└── README.md
```

## 🚀 Installation & Setup

### 1. Clone the Repository

```bash
git clone https://github.com/kashisharora2044/AquaShield-AI.git
cd AquaShield-AI/backend
```

### 2. Create and Activate a Virtual Environment

```bash
python -m venv venv
```

**macOS / Linux:**
```bash
source venv/bin/activate
```

**Windows:**
```bash
venv\Scripts\activate
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Run the Application

```bash
python app.py
```

If port 5000 is already occupied on macOS/Linux, run:

```bash
PORT=5001 python app.py
```

Open the application in your browser:

- Default: `http://localhost:5000`
- Alternative: `http://localhost:5001`

## 🔌 API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Checks server and model status |
| GET | `/subdivisions` | Retrieves supported IMD subdivisions |
| POST | `/predict` | Provides seasonal classification and ML prediction |
| POST | `/chat` | Interacts with the AI disaster assistant |
| GET | `/model-info` | Retrieves model evaluation metrics |

## 📚 Data Sources

- **Historical Rainfall Data:** [Kaggle – Rainfall in India (1901–2015)](https://www.kaggle.com/datasets/rajanand/rainfall-in-india), based on IMD data.
- **Weather Forecasts:** [Open-Meteo](https://open-meteo.com/)
- **River Discharge Data:** [Copernicus Global Flood Awareness System (GloFAS)](https://www.globalfloods.eu/)
- **Location Search and Mapping:** [OpenStreetMap](https://www.openstreetmap.org/)

## ⚠️ Limitations

- Risk categories represent rainfall anomalies relative to historical averages, not verified flood events.
- Predictions are available at the IMD subdivision level rather than street or neighbourhood level.
- Live rainfall estimates and forecasts may differ from historical IMD measurements.
- River-flow trends are indicative insights and should not be treated as official flood-stage warnings.
- Model predictions are dependent on the availability and quality of rainfall data.

## 🔮 Future Scope

- Validate predictions against historical flood-event records.
- Improve predictive performance through feature engineering and additional validation.
- Explore Deep Learning approaches for rainfall pattern analysis.
- Incorporate more localised geographical and rainfall data.
- Extend risk assessment using additional hydrological and environmental indicators.

## 👩‍💻 Author

**Kashish Arora**  
B.Tech – Computer Science and Engineering
