"""
Backend tests. Run from the backend folder:   python test_app.py
Uses Flask's built-in test client - no server or internet needed.
"""
import unittest

from app import app
from predict import predict_flood_risk, list_subdivisions, model_report, explain_prediction
from chatbot import respond, detect_intents

FULL = dict(jun=650, jul=900, aug=850, sep=500)      # very wet Kerala season
CLASSES = {"Low", "Medium", "High"}


class PredictModuleTests(unittest.TestCase):
    def test_36_subdivisions(self):
        self.assertEqual(len(list_subdivisions()), 36)

    def test_full_season_is_observed_not_predicted(self):
        r = predict_flood_risk("KERALA", **FULL)
        self.assertEqual((r["risk"], r["basis"], r["season_complete"]), ("High", "observed", True))
        self.assertEqual(r["probabilities"]["High"], 1.0)
        self.assertGreater(r["z_score"], 1)

    def test_calm_kerala_full_season_is_low(self):
        self.assertEqual(predict_flood_risk("KERALA", 400, 550, 500, 300)["risk"], "Low")

    def test_same_rain_is_relative_to_region(self):
        # Rainfall that is normal-ish for Kerala is extreme for arid East Rajasthan
        self.assertEqual(predict_flood_risk("EAST RAJASTHAN", **FULL)["risk"], "High")

    def test_early_season_outlook_uses_model(self):
        for months in ({"jun": 650, "jul": 900}, {"jun": 650, "jul": 900, "aug": 850}):
            r = predict_flood_risk("KERALA", **months)
            self.assertEqual((r["basis"], r["season_complete"]), ("model_outlook", False))
            self.assertIn(r["risk"], CLASSES)
            self.assertAlmostEqual(sum(r["probabilities"].values()), 1.0, delta=0.01)
            self.assertEqual(len(r["months_used"]), len(months))

    def test_dry_early_season_is_not_forecast_wet(self):
        # A very dry Jun-Aug should not be forecast as a wet season
        self.assertEqual(predict_flood_risk("KERALA", 100, 100, 100)["risk"], "Low")

    def test_subdivision_is_case_and_space_insensitive(self):
        self.assertEqual(predict_flood_risk("  kerala ", **FULL)["risk"], "High")

    def test_every_region_works_at_every_stage(self):
        for sub in list_subdivisions():
            for kw in ({"jun": 200, "jul": 300}, {"jun": 200, "jul": 300, "aug": 300},
                       {"jun": 200, "jul": 300, "aug": 300, "sep": 200}):
                r = predict_flood_risk(sub, **kw)
                self.assertIn(r["risk"], CLASSES)
                self.assertEqual(set(r["probabilities"]), CLASSES)

    def test_bad_inputs_raise(self):
        bad = [
            ("ATLANTIS", dict(jun=1, jul=1)),                      # unknown region
            ("KERALA", dict(jun=-1, jul=1)),                       # negative
            ("KERALA", dict(jun=float("nan"), jul=1)),             # NaN
            ("KERALA", dict(jun=1)),                               # June only: no skill
            ("KERALA", dict(jun=1, jul=None, aug=5)),              # gap in months
            ("KERALA", dict(jun=1, jul=2, aug=None, sep=5)),       # gap in months
            ("KERALA", dict(jun="abc", jul=2)),                    # wrong type
        ]
        for region, kw in bad:
            with self.assertRaises(ValueError, msg=str(kw)):
                predict_flood_risk(region, **kw)

    def test_saved_evaluation_is_honest(self):
        rep = model_report()
        self.assertEqual(rep["test_years"], "2001-2015")
        self.assertEqual(set(rep["stages"]), {1, 2, 3})
        # the model must beat the naive anomaly rule at spotting High seasons
        for s in (2, 3):
            st = rep["stages"][s]
            self.assertGreater(st["model"]["high_recall"], st["average_anomaly_rule"]["high_recall"])


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.c = app.test_client()

    def test_health(self):
        r = self.c.get("/health")
        self.assertEqual((r.status_code, r.get_json()["status"]), (200, "ok"))

    def test_subdivisions(self):
        self.assertEqual(len(self.c.get("/subdivisions").get_json()["subdivisions"]), 36)

    def test_model_info(self):
        body = self.c.get("/model-info").get_json()
        self.assertIn("majority_baseline_accuracy", body)

    def test_frontend_served(self):
        for path in ("/", "/style.js", "/style.css", "/river.js", "/report.js", "/chat.js", "/chat.css"):
            with self.c.get(path) as r:
                self.assertEqual(r.status_code, 200, msg=path)
                if path == "/":
                    self.assertIn(b"AquaShield AI", r.data)
                    self.assertIn(b"AquaShield AI assistant", r.data)

    def test_predict_full_season_ok(self):
        r = self.c.post("/predict", json={"subdivision": "KERALA", **FULL})
        body = r.get_json()
        self.assertEqual(r.status_code, 200)
        self.assertEqual((body["risk"], body["basis"]), ("High", "observed"))
        self.assertEqual(set(body["probabilities"]), CLASSES)
        self.assertIn("normal_rainfall", body)

    def test_predict_outlook_ok(self):
        r = self.c.post("/predict", json={"subdivision": "KERALA", "jun": 650, "jul": 900})
        body = r.get_json()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(body["basis"], "model_outlook")

    def test_predict_errors_are_400(self):
        cases = [
            None,                                                        # no body
            {"subdivision": "KERALA"},                                   # missing jun
            {"subdivision": "KERALA", "jun": 500},                       # June only
            {"subdivision": "NOWHERE", **FULL},                          # unknown region
            {"subdivision": "KERALA", **{**FULL, "jun": "abc"}},         # non-numeric
            {"subdivision": "KERALA", **{**FULL, "jun": None}},          # null jun
            {"subdivision": "KERALA", **{**FULL, "jun": -5}},            # negative
            {"subdivision": "KERALA", "jun": 5, "aug": 9},               # gap
            {"subdivision": 7, **FULL},                                  # wrong type
        ]
        for body in cases:
            r = self.c.post("/predict", json=body) if body is not None else self.c.post("/predict")
            self.assertEqual(r.status_code, 400, msg=str(body))
            self.assertIn("error", r.get_json())

    def test_hourly_endpoint_removed(self):
        self.assertEqual(self.c.get("/live-rainfall?lat=17&lon=78").status_code, 404)


def _forecast(mms, gusts=None):
    return [{"date": f"2026-12-{17 + i:02d}", "mm": m, "prob": 60, "gust": (gusts or {}).get(i, 20)}
            for i, m in enumerate(mms)]


KERALA_CTX = {
    "location": {"label": "Kochi", "subdivision": "KERALA"},
    "rainfall_used": {"JUN": 650, "JUL": 900, "AUG": 850, "SEP": 500},     # High (z = +2.27)
    "season": {"year": 2026, "partial": False},
    "forecast": _forecast([0.2, 12, 70, 130, 5, 0, 30], {3: 80}),
}
LOW_RAIN = {"JUN": 400, "JUL": 550, "AUG": 500, "SEP": 300}                # Low (z = -0.71)


class ExplainTests(unittest.TestCase):
    def test_observed_explanation_matches_the_prediction(self):
        for sub, rain in (("KERALA", FULL), ("KERALA", dict(jun=400, jul=550, aug=500, sep=300)),
                          ("EAST RAJASTHAN", FULL), ("BIHAR", dict(jun=150, jul=300, aug=250, sep=200))):
            e, p = explain_prediction(sub, **rain), predict_flood_risk(sub, **rain)
            self.assertEqual((e["risk"], e["basis"], e["z_score"]), (p["risk"], "observed", p["z_score"]))
            # the months' departures from normal add up to the season's departure
            self.assertAlmostEqual(sum(d["delta_mm"] for d in e["drivers"]), e["total_mm"] - e["normal_total_mm"], delta=3)

    def test_bands_and_flip_are_exact(self):
        for sub in list_subdivisions():
            for rain in ((200, 300, 300, 200), (50, 80, 80, 50), (900, 900, 900, 900)):
                e = explain_prediction(sub, *rain)
                f = e["flip"]
                step = 1.5 if f["delta_mm"] > 0 else -1.5        # cross the edge by a hair
                k = (f["total_mm"] + step) / e["total_mm"]
                self.assertEqual(predict_flood_risk(sub, *(v * k for v in rain))["risk"], f["to_risk"], msg=sub)

    def test_outlook_explanation_adds_up_exactly(self):
        for months in ({"jun": 650, "jul": 900}, {"jun": 650, "jul": 900, "aug": 850}, {"jun": 120, "jul": 200, "aug": 150}):
            e = explain_prediction("KERALA", **months)
            p = predict_flood_risk("KERALA", **months)
            self.assertEqual((e["risk"], e["basis"]), (p["risk"], "model_outlook"))
            total = e["baseline_margin"] + e["avg_push"] + sum(d["push"] for d in e["drivers"])
            self.assertAlmostEqual(total, e["margin"], delta=0.06)

    def test_bad_input_raises(self):
        for args in (("ATLANTIS", 1, 1), ("KERALA", 1), ("KERALA", 1, None, 5)):
            with self.assertRaises(ValueError):
                explain_prediction(*args)


class ChatbotTests(unittest.TestCase):
    def test_context_aware_risk_and_explanation(self):
        r = respond("Why is it High risk?", KERALA_CTX)
        self.assertEqual(r["intents"], ["explain"])
        for needle in ("Kochi", "High", "2,900 mm", "standard deviations above normal", "What would change it", "Medium"):
            self.assertIn(needle, r["reply"])
        self.assertNotIn("model confidence", r["reply"].lower())      # observed, not predicted

    def test_explains_low_and_medium_too(self):
        low = respond("explain the prediction", dict(KERALA_CTX, rainfall_used=LOW_RAIN))["reply"]
        self.assertIn("rated Low risk", low)
        self.assertIn("below normal", low)
        medium = dict(KERALA_CTX, rainfall_used={"JUN": 600, "JUL": 700, "AUG": 500, "SEP": 400})
        self.assertEqual(predict_flood_risk("KERALA", 600, 700, 500, 400)["risk"], "Medium")
        self.assertIn("rated Medium risk", respond("why", medium)["reply"])

    def test_early_season_outlook_is_labelled_as_a_forecast(self):
        ctx = dict(KERALA_CTX, rainfall_used={"JUN": 650, "JUL": 900})
        r = respond("why is it this risk", ctx)["reply"]
        self.assertIn("early-season outlook", r)
        self.assertIn("Confidence", r)
        self.assertIn("early-season outlook", respond("what's the risk", ctx)["reply"])
        june_only = respond("why", dict(KERALA_CTX, rainfall_used={"JUN": 650}))
        self.assertEqual(june_only["actions"][0]["id"], "run_check")   # nothing it can explain yet

    def test_partial_month_is_flagged(self):
        ctx = dict(KERALA_CTX, season={"year": 2026, "partial": True})
        self.assertIn("projected", respond("why", ctx)["reply"])

    def test_risk_comes_from_backend_not_client(self):
        ctx = dict(KERALA_CTX, risk="Low")             # a lying client field is ignored
        self.assertIn("High flood risk", respond("what's the risk", ctx)["reply"])

    def test_precautions_follow_risk_level(self):
        high = respond("What precautions should I take?", KERALA_CTX)["reply"]
        low = respond("What precautions should I take?", dict(KERALA_CTX, rainfall_used=LOW_RAIN))["reply"]
        self.assertIn("Act now", high)
        self.assertIn("Heavy rain is forecast", high)       # forecast tightens the advice
        self.assertIn("Stay aware", low)
        self.assertNotIn("Act now", low)

    def test_precautions_personalised(self):
        r = respond("precautions for my elderly parents and our dog", KERALA_CTX)["reply"]
        self.assertIn("elderly", r.lower())
        self.assertIn("pets and livestock", r.lower())

    def test_travel_uses_forecast(self):
        tomorrow = respond("Can I travel tomorrow?", KERALA_CTX)["reply"]
        self.assertIn("Fri 18 Dec", tomorrow)
        self.assertIn("OK, carry rain gear", tomorrow)
        bad = respond("is it safe to drive on sat?", KERALA_CTX)["reply"]
        self.assertIn("Sat 19 Dec", bad)
        self.assertIn("Travel with caution", bad)
        self.assertIn("Avoid non-essential travel", respond("trip on sunday", KERALA_CTX)["reply"])
        self.assertIn("Best day to travel", respond("what's the rain forecast this week", KERALA_CTX)["reply"])

    def test_travel_beyond_forecast_and_missing_data(self):
        ctx = dict(KERALA_CTX, forecast=_forecast([0, 0]))
        self.assertIn("only covers", respond("travel next saturday", ctx)["reply"])
        self.assertIn("couldn't load", respond("can I travel tomorrow", {"location": KERALA_CTX["location"]})["reply"])
        self.assertIn("Pick a place", respond("can I travel tomorrow", {})["reply"])

    def test_river_alert_reaches_travel_and_precautions(self):
        ctx = dict(KERALA_CTX, river={"available": True, "level": {"key": "red", "label": "Sharp rise"}, "peakLabel": "Sat"})
        self.assertIn("River alert", respond("travel this weekend", ctx)["reply"])
        self.assertIn("River flow is forecast to rise", respond("what precautions", ctx)["reply"])

    def test_emergency_is_urgent_and_specific(self):
        r = respond("my house is flooding help!", KERALA_CTX)
        self.assertEqual((r["intents"], r["severity"]), (["emergency"], "urgent"))
        self.assertIn("{tel:112}", r["reply"])
        car = respond("what should I do during a flood if I am in my car", {})
        self.assertEqual(car["severity"], "info")
        self.assertIn("leave the vehicle", car["reply"])
        self.assertEqual(respond("help", {})["severity"], "urgent")

    def test_emergency_phrasings_are_never_missed(self):
        for q in ("I am stuck in my car in rising water", "water is rising fast", "the river is overflowing near my house",
                  "we are trapped on the roof", "water up to my waist", "my mother is injured and water is coming",
                  "can't get out of the house", "car is sinking in flood", "there is water in my home",
                  "what to do if water enters my house", "the dam burst", "help", "I'm in danger"):
            self.assertEqual(detect_intents(q)[0], ["emergency"], msg=q)

    def test_calm_questions_are_not_emergencies(self):
        for q in ("why is it high risk?", "is the river dangerous", "what precautions should I take", "can I travel tomorrow",
                  "what's the risk", "how accurate is this"):
            self.assertNotEqual(detect_intents(q)[0], ["emergency"], msg=q)

    def test_emergency_works_without_any_context(self):
        self.assertIn("higher ground", respond("what to do during a flood", None)["reply"])

    def test_no_location_and_unchecked_location(self):
        self.assertIn("Search a place", respond("why is it high", {})["reply"])
        for q in ("why is it high", "hi"):
            r = respond(q, {"location": {"label": "Kochi", "subdivision": "KERALA"}})
            self.assertEqual(r["actions"][0]["id"], "run_check", msg=q)

    def test_intent_routing(self):
        cases = {"why is it high risk?": ["explain"], "is it safe on friday": ["travel"],
                 "how accurate is this": ["about"], "is the river dangerous": ["river"],
                 "thanks": ["thanks"], "asdf qwer": []}
        for q, want in cases.items():
            self.assertEqual(detect_intents(q)[0], want, msg=q)

    def test_garbage_context_does_not_crash(self):
        for ctx in (None, "x", [], {"forecast": "nope", "location": 3, "rainfall_used": {"JUN": "a"}},
                    {"forecast": [{"date": "bad", "mm": 1}, {"date": "2026-12-17", "mm": "x"}, 5]},
                    {"location": {"label": "X", "subdivision": "ATLANTIS"}, "rainfall_used": {m: 1 for m in ("JUN", "JUL", "AUG", "SEP")}}):
            self.assertTrue(respond("can I travel tomorrow", ctx)["reply"])
            self.assertTrue(respond("why is it high", ctx)["reply"])


class AssistantUpgradeTests(unittest.TestCase):
    """Natural questions that used to fall through or be misrouted."""

    def test_flood_outlook_questions(self):
        for q in ("is it going to flood", "will there be a flood this week", "is my area safe",
                  "should I be worried", "how likely is a flood"):
            r = respond(q, KERALA_CTX)
            self.assertEqual(r["intents"], ["outlook"], msg=q)
            self.assertIn("Flood outlook for Kochi", r["reply"])
            self.assertIn("can't predict a specific flood", r["reply"])      # never a flood probability

    def test_outlook_level_follows_the_forecast(self):
        dry = dict(KERALA_CTX, forecast=_forecast([0, 0, 1, 0, 0, 0, 0]), rainfall_used=LOW_RAIN)
        self.assertIn("Nothing in the forecast", respond("will it flood", dry)["reply"])
        self.assertIn("real possibility", respond("will it flood", KERALA_CTX)["reply"])   # 130 mm day + High season
        red = dict(dry, river={"available": True, "level": {"key": "red", "label": "Sharp rise"}})
        self.assertIn("real possibility", respond("will it flood", red)["reply"])

    def test_calm_river_question_is_not_an_emergency(self):
        for q in ("will the river overflow", "is the dam going to burst"):
            r = respond(q, KERALA_CTX)
            self.assertEqual((r["intents"], r["severity"]), (["river"], "info"), msg=q)

    def test_personal_or_happening_now_stays_an_emergency(self):
        for q in ("the river is overflowing near my house", "water is at my door", "water reached the first floor",
                  "will I be okay? water is at my door", "water has reached our ground floor",
                  "the water is up to the second step", "will water reach the second floor of my building"):
            self.assertEqual(detect_intents(q)[0], ["emergency"], msg=q)
        self.assertTrue(detect_intents("water reached the first floor")[1])          # flagged urgent

    def test_rainfall_so_far(self):
        for q in ("how much rain did we get", "is this normal", "is it wetter than usual", "which month had the most rain"):
            r = respond(q, KERALA_CTX)
            self.assertEqual(r["intents"], ["rainfall"], msg=q)
            self.assertIn("2,900 mm", r["reply"])
            self.assertIn("August", r["reply"])
        self.assertIn("can't compare with a specific earlier year", respond("compare with last year", KERALA_CTX)["reply"])
        self.assertEqual(respond("how much rain did we get", {"location": KERALA_CTX["location"]})["actions"][0]["id"], "run_check")

    def test_amounts_daily_and_season(self):
        day = respond("what if it rains 200mm tomorrow", KERALA_CTX)["reply"]
        self.assertIn("very heavy rain", day)
        season = respond("is 2900 mm a lot", KERALA_CTX)["reply"]
        self.assertIn("+43%", season)
        self.assertIn("**High**", season)
        self.assertIn("not a flood threshold", season)
        self.assertIn("depends on the region", respond("is 2900 mm a lot", {})["reply"])

    def test_glossary(self):
        self.assertIn("standard deviations", respond("what is z score", {})["reply"])
        levels = respond("what does high risk mean", KERALA_CTX)["reply"]
        self.assertIn("2,409 mm", levels)                          # Kerala's own High band
        self.assertIn("not recorded flood events", levels)
        self.assertIn("1078", respond("what is NDRF", {})["reply"])

    def test_other_place_is_not_answered_with_this_place(self):
        for q in ("what's the risk in Delhi", "what about hyderabad", "switch to mumbai"):
            r = respond(q, KERALA_CTX)
            self.assertEqual(r["intents"], ["otherplace"], msg=q)
            self.assertIn("Kochi", r["reply"])
            self.assertNotIn("High flood risk", r["reply"])
        for q in ("what's the risk in kerala", "risk in august", "what about saturday", "what about the river",
                  "weather in the evening"):
            self.assertNotEqual(respond(q, KERALA_CTX)["intents"], ["otherplace"], msg=q)

    def test_honest_about_what_it_is_and_cannot_do(self):
        self.assertIn("rule-based", respond("are you using chatgpt", {})["reply"])
        self.assertIn("can't forecast a future monsoon", respond("can you predict next year", {})["reply"])
        self.assertIn("can't advise on a specific policy", respond("how to claim insurance", {})["reply"])
        self.assertIn("not recorded flood events", respond("what's the risk", KERALA_CTX)["reply"])

    def test_non_english(self):
        for q in ("बचाओ", "madad karo paani bhar gaya", "సహాయం"):
            r = respond(q, KERALA_CTX)
            self.assertEqual((r["intents"], r["severity"]), (["emergency"], "urgent"), msg=q)
            self.assertIn("112", r["reply"])
        for q in ("बाढ़ का खतरा क्या है", "kya baarish hogi kal"):
            r = respond(q, KERALA_CTX)
            self.assertEqual((r["intents"], r["severity"]), (["nonenglish"], "info"), msg=q)
            self.assertIn("{tel:112}", r["reply"])

    def test_scared_gets_support_and_the_outlook(self):
        r = respond("i am scared", KERALA_CTX)["reply"]
        self.assertIn("understandable", r)
        self.assertIn("Flood outlook", r)
        self.assertIn("{tel:112}", respond("i am scared", {})["reply"])

    def test_practical_questions(self):
        self.assertEqual(respond("what to pack", KERALA_CTX)["intents"], ["precautions"])
        self.assertEqual(respond("where is the nearest relief camp", KERALA_CTX)["intents"], ["emergency"])
        self.assertEqual(respond("what would make it low risk", KERALA_CTX)["intents"], ["explain"])

    def test_season_band_helper(self):
        from predict import season_band
        b = season_band("KERALA", 2900)
        self.assertEqual((b["risk"], b["pct_vs_normal"]), ("High", 43))
        self.assertIsNone(season_band("ATLANTIS", 100))
        self.assertIsNone(season_band("KERALA", float("nan")))


class ChatApiTests(unittest.TestCase):
    def setUp(self):
        self.c = app.test_client()

    def test_chat_ok(self):
        r = self.c.post("/chat", json={"message": "Why is it High risk?", "context": KERALA_CTX})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(set(r.get_json()), {"reply", "intents", "suggestions", "actions", "severity"})

    def test_chat_errors_are_400(self):
        for body in (None, {}, {"message": ""}, {"message": 5}, {"message": "x" * 1001}):
            r = self.c.post("/chat", json=body) if body is not None else self.c.post("/chat")
            self.assertEqual(r.status_code, 400, msg=str(body)[:30])


if __name__ == "__main__":
    unittest.main(verbosity=2)
