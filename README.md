# 🌧️ AquaShield AI

AquaShield AI is a machine learning-based flood risk assessment system that analyzes monsoon rainfall patterns to predict regional flood risk across India.

## Features

- **Flood Risk Prediction:** Classifies risk into Low, Medium and High categories.
- **Rainfall Advisory:** Provides rainfall forecasts and weather-related alerts.
- **River Flow Outlook:** Displays river discharge trends and forecasts.
- **Interactive Map:** Search and explore locations.
- **PDF Reports:** Download flood risk assessment reports.

## Tech Stack

- **Backend:** Python, Flask
- **Machine Learning:** Scikit-learn, Logistic Regression
- **Data Processing:** Pandas, NumPy
- **Frontend:** HTML, CSS, JavaScript
- **APIs:** Open-Meteo, OpenStreetMap
- **Model Storage:** Joblib

## Dataset

The model uses historical Indian Meteorological Department (IMD) rainfall data from 1901–2015.

It analyzes June–September rainfall patterns to classify flood risk across 36 IMD subdivisions.

## Getting Started

```bash
git clone https://github.com/YOUR_USERNAME/AquaShield-AI.git
cd AquaShield-AI/backend

python -m venv venv
source venv/bin/activate

pip install -r requirements.txt
python app.py
```

Open `http://localhost:5000` in your browser.

## Note

AquaShield AI is an academic project. Its predictions are indicative assessments based on historical rainfall patterns and should not replace official weather forecasts or emergency alerts.

## Author

**Kashish Arora**

B.Tech, Computer Science and Engineering. 
