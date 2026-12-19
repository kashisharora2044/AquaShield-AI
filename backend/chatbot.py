"""
AquaShield AI assistant - the brain behind the chat window.

This is NOT a generic Q&A bot. Every answer is built from what the app already
knows about the place the person is looking at:

  1. Context-aware      - uses the selected locality, its IMD region, this
                          season's rainfall and the model's Low/Medium/High call.
  2. Explanations       - breaks the model's decision into exact, per-month parts
                          (see predict.explain_prediction) and says what would change it.
  3. Precautions        - picks actions for the current risk level, tightened by
                          the rain forecast and river outlook when those are bad.
  4. Travel guidance    - reads the 7-day rainfall forecast (IMD intensity bands)
                          and gives a go / caution / avoid call per day.
  5. Emergency guidance - practical, scenario-specific steps for during / after a flood.

It is deterministic and runs offline: no external LLM or API key is needed, and
every number it quotes comes from the model or the live forecast it was handed.
(The same respond() contract could be backed by an LLM later without touching the UI.)

respond(message, context, last_intent) -> {
    "reply": str,              light markdown: **bold**, "- " bullets, "1. " lists, {tel:112}
    "intents": [str],          what the message was understood as
    "suggestions": [str],      quick-reply chips
    "actions": [{id,label}],   buttons the UI can act on (e.g. run the flood check)
    "severity": "info"|"urgent",
}
"""
import math
import re
from datetime import date

from predict import explain_prediction

# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

MONTH_NAME = {"JUN": "June", "JUL": "July", "AUG": "August", "SEP": "September"}
RISKS = ("Low", "Medium", "High")


def _num(v):
    """float(v) if it is a finite number, else None (context comes from the browser)."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _title(s):
    return re.sub(r"(^|[\s&-])([a-z])", lambda m: m.group(1) + m.group(2).upper(), str(s).lower())


def _fmt_mm(v):
    v = float(v)
    return f"{v:,.0f}" if v >= 100 else f"{v:.1f}".rstrip("0").rstrip(".")


def _fmt_day(iso):
    d = date.fromisoformat(iso)
    return f"{d:%a} {d.day} {d:%b}"


def _signed_pct(p):
    return f"{p:+d}%"


def _join(items):
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


# IMD rainfall intensity bands for 24 h totals (mm).
def rain_band(mm):
    if mm < 0.1:
        return "dry"
    if mm < 2.5:
        return "very light rain"
    if mm < 15.6:
        return "light rain"
    if mm < 64.5:
        return "moderate rain"
    if mm < 115.6:
        return "heavy rain"
    if mm < 204.5:
        return "very heavy rain"
    return "extremely heavy rain"


# Travel verdicts, mildest to worst. Thresholds follow the IMD alert tiers the app already uses.
VERDICTS = [
    {"key": "go", "mark": "✓", "label": "Good to go"},
    {"key": "ok", "mark": "✓", "label": "OK, carry rain gear"},
    {"key": "caution", "mark": "⚠", "label": "Travel with caution"},
    {"key": "avoid", "mark": "✕", "label": "Avoid non-essential travel"},
]


def travel_level(mm, gust=None):
    lvl = 0 if mm < 2.5 else 1 if mm < 64.5 else 2 if mm < 115.6 else 3
    if gust is not None and gust >= 70:      # damaging gusts make any rainy day worse
        lvl = max(lvl, 2)
    return lvl


# ---------------------------------------------------------------------------
# Context
# ---------------------------------------------------------------------------

def clean_context(raw):
    """Validate / normalise the context the browser sends. Never trusts shapes or types."""
    raw = raw if isinstance(raw, dict) else {}
    ctx = {"location": None, "rain": None, "season": None, "forecast": None,
           "river": None, "explain": None}

    loc = raw.get("location")
    if isinstance(loc, dict) and isinstance(loc.get("label"), str) and loc["label"].strip():
        sub = loc.get("subdivision")
        ctx["location"] = {
            "label": loc["label"].strip()[:80],
            "subdivision": sub.strip().upper() if isinstance(sub, str) and sub.strip() else None,
        }

    rain = raw.get("rainfall_used")
    if isinstance(rain, dict):
        vals = {m: _num(rain.get(m)) for m in MONTH_NAME}
        lead = []                       # leading months with valid data (no gaps)
        for m in ("JUN", "JUL", "AUG", "SEP"):
            if vals[m] is None or vals[m] < 0:
                break
            lead.append(m)
        if len(lead) >= 2:              # June alone can't be explained or forecast
            ctx["rain"] = {m: vals[m] for m in lead}
    season = raw.get("season")
    if isinstance(season, dict):
        yr = _num(season.get("year"))
        ctx["season"] = {"year": int(yr) if yr else None, "partial": bool(season.get("partial"))}

    fc = raw.get("forecast")
    if isinstance(fc, list):
        days = []
        for d in fc[:16]:
            if not isinstance(d, dict) or not isinstance(d.get("date"), str):
                continue
            try:
                date.fromisoformat(d["date"])
            except ValueError:
                continue
            mm = _num(d.get("mm"))
            if mm is None or mm < 0:
                continue
            prob = _num(d.get("prob"))
            gust = _num(d.get("gust"))
            days.append({"date": d["date"], "mm": mm,
                         "prob": None if prob is None else max(0, min(100, round(prob))),
                         "gust": gust})
        if days:
            days.sort(key=lambda x: x["date"])
            ctx["forecast"] = days

    river = raw.get("river")
    if isinstance(river, dict) and river.get("available"):
        lvl = river.get("level") if isinstance(river.get("level"), dict) else {}
        key = lvl.get("key") if lvl.get("key") in ("green", "yellow", "orange", "red") else None
        if key:
            ctx["river"] = {
                "key": key,
                "label": str(lvl.get("label") or "")[:80],
                "trend": river.get("trend") if river.get("trend") in ("rising", "falling", "steady") else None,
                "peak": _num(river.get("peak")),
                "baseline": _num(river.get("baseline")),
                "ratio": _num(river.get("ratio")),
                "peak_label": str(river.get("peakLabel") or "")[:30],
            }

    # The model's verdict is recomputed here from the rainfall rather than taken on trust.
    if ctx["location"] and ctx["location"]["subdivision"] and ctx["rain"]:
        try:
            ctx["explain"] = explain_prediction(ctx["location"]["subdivision"], *(ctx["rain"].get(m) for m in MONSOON))
        except ValueError:
            ctx["explain"] = None
    return ctx


MONSOON = ("JUN", "JUL", "AUG", "SEP")


def _place(ctx):
    return ctx["location"]["label"] if ctx["location"] else "your area"


def _region(ctx):
    loc = ctx["location"]
    return _title(loc["subdivision"]) if loc and loc["subdivision"] else "this region"


def _season_name(ctx):
    s = ctx["season"]
    return f"{s['year']} monsoon" if s and s["year"] else "monsoon"


def _near_term(ctx, days=3):
    """Forecast days used for 'right now' decisions (today + next 2)."""
    return (ctx["forecast"] or [])[:days]


def _worst_day(days):
    return max(days, key=lambda d: d["mm"]) if days else None


# ---------------------------------------------------------------------------
# Intent detection
# ---------------------------------------------------------------------------

_DAY_WORDS = r"(mon(day)?|tue(s(day)?)?|wed(nesday)?|thu(r(s(day)?)?)?|fri(day)?|sat(urday)?|sun(day)?)"

PATTERNS = {
    "emergency": [
        (r"\b(emergency|sos|rescue|trapped|stranded|drown\w*|swept|evacuat\w*|survive|survival)\b", 3),
        (r"\b(during|while|amid|in the middle of)\b.{0,25}\b(flood\w*|flash ?flood)\b", 3),
        (r"\b(if|when)\b.{0,20}\b(flood\w*|flash ?flood)\b.{0,15}\b(start|begin|come|hit|happen|occur|strike)", 3),
        (r"\b(stuck|trapped|caught|stranded|marooned|cut off|surrounded)\b", 3),
        (r"\b(can'?t|cannot|unable to|not able to) (get out|leave|escape|move|swim|reach|exit)\b", 3),
        (r"\b(rising|rises|rise|raising|increasing|going up|surging|gushing)\b.{0,20}\b(water|flood\w*|river|level)\b", 3),
        (r"\b(water|flood\w*|river|level)\b.{0,25}\b(rising|risen|increasing|going up|surging|gushing|overflow\w*|breach\w*|burst)\b", 3),
        (r"\b(knee|waist|chest|neck|ankle)[- ]?(deep|high|level)\b|\bup to (my|the) (knee|waist|chest|neck|ankle|door|window|roof)", 3),
        (r"\b(injur\w+|hurt|bleeding|unconscious|dying|in danger|danger)\b", 3),
        (r"\b(sinking|submerging)\b", 3),
        (r"\bwater\b.{0,15}\b(enter\w*|come|comes|came|coming|gets?|got|flows?|flowing|seep\w*|leak\w*)\b", 3),
        (r"\bwater\b.{0,12}\b(in|inside|into)\b.{0,10}\b(my|our|the)\b.{0,12}\b(home|house|room|shop|flat|apartment|car|building|village|colony)\b", 3),
        (r"\b(dam|bund|embankment|levee|canal)\b.{0,15}\b(burst|broke|broken|breach\w*|collapsed|failed)\b", 3),
        (r"\b(swept|washed|carried) (away|off)\b|\bstrong (current|flow)\b", 3),
        (r"\bwater\b.{0,30}\b(entering|rising|inside|coming in|came in|knee|waist|chest|neck)\b", 3),
        (r"\b(my|our)\b.{0,25}\b(flooded|submerged|under water)\b", 3),
        (r"\b(is|are|am|got|getting) (flooded|flooding|submerged)\b", 3),
        (r"^\W*(please )?(help( me)?|i need help|need help|sos)\W*$", 4),
        (r"\bwhat (to|do i|should i|can i) do\b.{0,30}\bflood\w*\b", 2),
        (r"\bflood (safety|survival|emergency|steps|guidance)\b", 3),
        (r"\b(after|post)\b.{0,20}\bflood\w*", 3),
        (r"\b(safe to drink|drinking water|contaminat\w*|flood ?water)\b", 3),
        (r"\b(nearest|where('?s| is| are)?|find) (the |a |my )?(relief (camp|centre|center)|shelter|evacuation (centre|center|point))\b", 3),
        (r"\bwater\b.{0,25}\b(at|on|reach\w*|near|outside|against|up to|above|over) (my|our|the|a)\b.{0,12}\b(door|doorstep|gate|house|home|window|roof|bed|floor|step|steps|stairs|knee|ankle|thigh|waist|car|shop)\b", 3),
        (r"\bwater\b.{0,25}\b(reached|has reached|risen|rose|climbed|crossed)\b", 3),
        (r"\b(first|second|ground|upper|top) floor\b.{0,20}\b(water|flood\w*)\b|\bwater\b.{0,25}\b(first|second|ground|upper|top) floor\b", 3),
    ],
    "explain": [
        (r"\bwhy\b", 3),
        (r"\bexplain\w*", 3),
        (r"\bhow (did|does|do|is|are)\b.{0,30}\b(model|ai|classif\w*|predict\w*|calculat\w*|decid\w*|determin\w*|work|rated|rating|arrive)", 3),
        (r"\b(reason|basis|rationale|driver|drivers|factors?)\b", 2),
        (r"\bwhat (made|makes|caused|causes|is behind)\b", 2),
        (r"\b(classif\w+|prediction|predicted|logistic|confidence|probabilit\w+)\b", 2),
        (r"\bhow confident\b", 3),
        (r"\b(more detail|in detail|technical|break ?down|elaborate|tell me more)\b", 2),
        (r"\bwhat would change\b|\bwhat if (the )?rain", 3),
        (r"\bwhat (would|will|could) (make|change|bring|turn|push)\b", 4),
    ],
    "risk": [
        (r"\b(flood )?risk\b", 2),
        (r"\b(risky|dangerous|how (bad|safe|serious))\b", 2),
        (r"\b(low|moderate|medium|high)\b.{0,12}\brisk\b", 1),
        (r"\bis (it|this|[a-z ]{1,25}) (at risk|safe)\b", 1),
        (r"\b(summary|overview|status|situation|update)\b", 2),
    ],
    "precautions": [
        (r"\bprecaution\w*", 3),
        (r"\bprepar\w+", 3),
        (r"\b(protect|safeguard|get ready|be ready|stay safe|keep safe)\b", 3),
        (r"\bwhat (should|can|do) (i|we)( do| take)?\b", 2),
        (r"\b(safety (tips|measures|steps|advice)|tips|checklist|kit|go-?bag|measures|advice|recommend\w*|actions?)\b", 2),
        (r"\bbefore (the )?(flood|rain|monsoon|storm)\b", 3),
        (r"\b(pack|packing|go-?bag|emergency kit|essentials)\b|\bwhat (should|can|to) (i |we )?(take|carry|keep)\b", 3),
    ],
    "travel": [
        (r"\b(travel\w*|trip|journey|commut\w*|road trip|outing|visit\w*|tour(ing|ism)?)\b", 3),
        (r"\b(driv\w+|ride|riding|bike|biking|bus|train|flight|go(ing)? (out|outside|to (the |a )?(work|school|office|market|airport|station|beach|hospital|temple|college|town|city|village))|leave|leaving|head(ing)? (out|to))\b", 2),
        (r"\b(forecast|weather|rain(fall|ing)?|rainy|umbrella|showers?|downpour|storm)\b", 2),
        (r"\b(tomorrow|today|tonight|weekend|this week|next week|next \d+ days|day after)\b", 2),
        (r"\b" + _DAY_WORDS + r"\b", 2),
        (r"\b(is it|will it|should i|can i|safe to)\b.{0,25}\b(go|travel|drive|rain|leave|go out|step out|commute)\b", 2),
        (r"\b(postpone|cancel|reschedule)\b", 2),
    ],
    "river": [
        (r"\b(river|rivers|dam|dams|embankment|discharge|riverbank|overflow\w*|water ?level)\b", 3),
    ],
    "climate": [
        (r"\b(best|worst|safest|ideal) (time|month|season)\b", 3),
        (r"\b(which|what) month\b", 3),
        (r"\b(wettest|driest|monsoon (months|season)|average rain\w*|normal rain\w*|usual rain\w*|how much (does it|rain))\b", 3),
        (r"\b(jun(e)?|jul(y)?|aug(ust)?|sep(t|tember)?)\b", 1),
    ],
    "about": [
        (r"\b(how accurate|accuracy|reliable|trust|limitation\w*|data (source|come|from)|where .{0,20}data|which data|dataset)\b", 3),
        (r"\b(what|which) model\b|\bhow does (this|the|aquashield).{0,15}(app|work|tool|model)\b", 3),
        (r"\b(who|what) (are|r) you\b|\bwho (made|built|created)\b", 3),
        (r"\b(are|r) (you|u)\b.{0,12}\b(an? )?(ai|bot|robot|human|real|chat ?gpt|gpt|llm|claude|gemini|person)\b", 3),
        (r"\bwhat data\b|\bwhich (data|sources?)\b|\bdata (do|does) (you|this|the|it)\b|\bhow (do|does) (you|it) know\b", 3),
    ],
    "worried": [
        (r"\b(i'?m|i am|we are|we're|feeling|feel) (so |very |really |quite )?(scared|afraid|worried|anxious|nervous|terrified|panick\w*)\b", 10),
    ],
    "outlook": [
        (r"\b(will|would|could|might|going to|gonna|likely|chances?|probab\w+|possib\w+|expect\w*|anticipat\w*)\b.{0,25}\b(flood\w*|flash ?flood\w*|waterlog\w*|inundat\w*)\b", 10),
        (r"\b(flood\w*|waterlog\w*)\b.{0,12}\b(likely|possible|expected|coming|imminent)\b", 10),
        (r"\bhow likely\b.{0,15}\b(flood\w*|rain)\b|\bchances? of (a )?(flood\w*|heavy rain)\b", 10),
        (r"\b(flood|flash flood) (warning|alert|watch)s?\b|\bis there (a |any )?(flood )?(warning|alert)\b", 10),
        (r"\bis (my|our|the|this) (area|place|city|town|village|locality|colony|neighbou?rhood|home|house)\b.{0,12}\b(safe|at risk|in danger|affected|okay|ok)\b", 10),
        (r"\b(should|do) (i|we) (be )?(worr\w*|concerned|scared|panic\w*)\b|\b(any|is there a?) (need|reason) (to )?(worry|panic|be worried)\b", 10),
        (r"\bis there (any |a )?(risk|danger|chance)\b", 10),
    ],
    "rainfall": [
        (r"\bhow much (rain|rainfall|precipitation)\b.{0,30}\b(did|has|have|was|fell|so far|this (year|season|monsoon)|we get|got|received|recorded)\b", 10),
        (r"\b(rain|rainfall)\b.{0,15}\b(so far|this (year|season|monsoon)|recorded|received|totals?)\b", 10),
        (r"\b(is|was|has been) (this|it|the (season|monsoon|rainfall))\b.{0,15}\b(normal|usual|average|typical|unusual|abnormal|wetter|drier|heavy|dry|wet|above|below|more|less|higher|lower)\b", 10),
        (r"\b(wetter|drier|rainier) than\b|\bmore rain than\b|\bhow much more rain\b", 10),
        (r"\bcompar\w+\b.{0,25}\b(normal|average|usual|last year|previous|past)\b", 10),
        (r"\b(which|what) month\b.{0,20}\b(had|got|received|was)\b.{0,15}\b(most|least|more|less|highest|lowest|rain)\b", 10),
        (r"\bhow many mm\b|\brainfall (data|numbers|figures|breakdown)\b|\bmonthly (rain|rainfall)\b", 10),
        (r"\bwhat happened in (june|july|august|september|jun|jul|aug|sep)\b", 10),
    ],
    "amount": [
        (r"\b\d[\d,]*(\.\d+)?\s*(mm|millimet\w+)\b", 10),
    ],
    "glossary": [
        (r"\bwhat('?s| is| are| does| do)\b.{0,6}\b(a |an |the )?(z[- ]?scores?|standard deviations?|std dev\w*|sigma|imd|ndrf|sdrf|glofas|flash ?floods?|cloud ?bursts?|logistic regression|anomal(y|ies))\b", 10),
        (r"\bwhat (does|do|is|are)\b.{0,10}\b(low|medium|high)\b.{0,12}\b(mean|stand for|risk|level)\b", 10),
        (r"\b(meaning of|define|definition of|explain the term)\b|\bwhat do (the )?(bands|levels|categories|colou?rs|numbers) mean\b", 10),
    ],
    "future": [
        (r"\b(predict|forecast|tell|know|say)\w*\b.{0,25}\b(next (year|season|monsoon)|future|2027|2028|coming (year|season|monsoon)|long[- ]term)\b", 10),
        (r"\bnext (year|monsoon|season)\b.{0,20}\b(flood|rain|risk|wet|dry)", 10),
    ],
    "claims": [
        (r"\b(insurance|insurer|claim\w*|compensation|ex[- ]?gratia|relief (fund|money|amount)|reimburs\w*)\b", 10),
    ],
    "help": [
        (r"\bwhat can you (do|help)\b|\bhow (can|do) you help\b|\bwhat do you do\b|\bcapabilit\w+|\bfeatures?\b|\bmenu\b|\bwhat (should|can) i ask\b", 4),
    ],
    "greeting": [
        (r"^\W*(hi+|hello+|hey+|namaste|namaskar|hola|good (morning|afternoon|evening)|yo|sup)\b", 4),
    ],
    "thanks": [
        (r"\b(thanks|thank you|thx|ty|cheers|appreciate)\b", 4),
        (r"^\W*(ok(ay)?|cool|great|got it|alright|fine|nice)\W*$", 3),
    ],
    "bye": [
        (r"^\W*(bye|goodbye|see you|cya|good night)\b", 4),
    ],
}

# Personal-urgency markers. Together with an emergency match they mean "this is happening to me now".
_URGENT_NOW = re.compile(
    r"\b(my|our|i am|i'm|im|we are|we're|right now|currently|now|help)\b|\b(trapped|stranded|rescue|drown\w*|swept|sos|stuck|sinking|injured|hurt|bleeding)\b"
    r"|\b(is|are) (rising|entering|coming|overflowing)\b|\bwater\b.{0,25}\b(reached|risen|rose|climbed|crossed)\b|\bwater\b.{0,12}\bup to\b|\b(can'?t|cannot) (get out|leave|escape|move|swim)\b")
_HYPOTHETICAL = re.compile(r"\b(what (to|should|do|can)|how (to|do|can)|if|when|tips|steps|guidance|during|in case)\b")


_HELP_MULTI = re.compile(
    r"\b(bachao|bachaao|bachaiye|madad|madat|sahayata)\b|\b(paani|pani) (bhar|ghus|aa)\w*"
    r"|बचाओ|बचाइए|मदद|पानी (भर|घुस)|కాపాడండి|సహాయం", re.I)
_HINGLISH = re.compile(r"\b(kya|hai|hoga|hogi|kal|baarish|barish|mausam|kaise|kyun|nahi|mera|meri|mujhe|ghar)\b")
_FUTURE_Q = re.compile(r"\b(will|would|could|might|going to|gonna|likely|chances?|probab\w+|possible|possibility|forecast|"
                       r"predict\w*|expected|anticipat\w*|any (risk|danger|chance)|is there (any |a )?(risk|danger|chance))\b")


def detect_intents(message, last_intent=None):
    """Return (intents, urgent). Emergency is exclusive; otherwise up to two intents, best first."""
    t = re.sub(r"\s+", " ", message.lower()).strip()

    # Help calls in Hindi / Telugu / romanised Hindi are caught before anything else.
    if _HELP_MULTI.search(message):
        return ["emergency"], True
    letters = [c for c in message if c.isalpha()]
    if letters and sum(1 for c in letters if ord(c) > 0x24F) / len(letters) > 0.4:
        return ["nonenglish"], False
    if len(set(_HINGLISH.findall(t))) >= 2:
        return ["nonenglish"], False
    scores = {}
    for intent, pats in PATTERNS.items():
        s = sum(w for pat, w in pats if re.search(pat, t))
        if s:
            scores[intent] = s

    if scores.get("emergency", 0) >= 3:
        bare_help = bool(re.match(r"^\W*(please )?(help( me)?|i need help|need help|sos)\W*$", t))
        urgent = bare_help or (bool(_URGENT_NOW.search(t)) and not _HYPOTHETICAL.search(t)) \
            or bool(re.search(r"\b(trapped|stranded|rescue|drown\w*|swept|sos)\b", t))
        # A calm "will the river overflow?" is a forecast question, not a rescue call. Anything that
        # sounds personal or happening-now (my, i am, now, help, trapped...) stays an emergency.
        calm_forecast = bool(_FUTURE_Q.search(t)) and not _URGENT_NOW.search(t) and not bare_help
        if not calm_forecast:
            return ["emergency"], urgent
        scores.pop("emergency")

    # Small-talk intents only count when nothing substantive was asked.
    social = {k: scores.pop(k) for k in ("greeting", "thanks", "bye", "help") if k in scores}
    substantive = {k: v for k, v in scores.items() if v >= 2}

    # "rain" alone should not beat a risk/explain question
    if "risk" in substantive and "explain" in substantive:
        substantive.pop("risk")
    # Time words with no travel noun are still travel questions when the last topic was travel.
    if not substantive and last_intent == "travel" and scores.get("travel"):
        substantive = {"travel": scores["travel"]}
    # Plain "explain more" follow-ups stay on the previous topic
    if not substantive and last_intent in ("explain", "risk") and re.search(r"\b(more|detail|why|how)\b", t):
        substantive = {"explain": 3}

    if substantive:
        order = ["worried", "amount", "glossary", "future", "claims", "outlook", "rainfall", "precautions", "explain",
                 "travel", "river", "risk", "climate", "about"]
        ranked = sorted(substantive, key=lambda k: (-substantive[k], order.index(k) if k in order else 99))
        # keep a second intent only if it is clearly asked for
        top = ranked[0]
        picked = [top] + [k for k in ranked[1:] if substantive[k] >= 2 and substantive[k] >= substantive[top] - 1][:1]
        # risk + explain overlap: explain already covers the verdict
        if "risk" in picked and ("explain" in picked or "river" in picked):
            picked.remove("risk")
        return picked, False
    if social:
        return [max(social, key=social.get)], False
    return [], False


# ---------------------------------------------------------------------------
# Answer builders
# ---------------------------------------------------------------------------

def _note_unplaced(ctx):
    """One-line nudge when there is no usable location."""
    loc = ctx["location"]
    if not loc:
        return ("I don't have a location yet. Search a place above (a city, district or state) and I'll tailor this "
                "to its flood-risk level and rain forecast.")
    if not loc["subdivision"]:
        return (f"I couldn't match **{loc['label']}** to one of the 36 IMD regions the model knows, so I can't give a "
                f"model-based risk level for it. Try a nearby major city or the state name.")
    return None


def _need_check(ctx):
    """When a place is selected but the flood-risk check hasn't been run yet."""
    return (f"I haven't seen a flood-risk result for **{_place(ctx)}** yet. Run the check and I can explain it, "
            f"tailor precautions to it and factor in the forecast."), [
        {"id": "run_check", "label": f"Run flood-risk check for {_place(ctx)}"}]


def _risk_phrase(ex):
    """(confidence word, percent) - only meaningful for an early-season outlook."""
    p = ex["probabilities"].get(ex["risk"], 0)
    conf = "clear-cut" if p >= 0.85 else "fairly confident" if p >= 0.6 else "borderline"
    return conf, round(p * 100)


def _months_span(ex):
    ms = [MONTH_NAME[m] for m in ex["months_used"]]
    return ms[0] if len(ms) == 1 else f"{ms[0]}–{ms[-1]}"


# ---- 1/2. risk summary + explanation -------------------------------------

def answer_risk(ctx):
    ex = ctx["explain"]
    if not ex:
        return None
    if ex["basis"] == "observed":
        basis = f"calculated from the {_season_name(ctx)}'s total rainfall, z = {ex['z_score']:+.2f}"
    else:
        conf, pct = _risk_phrase(ex)
        basis = f"early-season outlook from {_months_span(ex)} rainfall, {conf}, {pct}% model confidence"
    lines = [f"**{_place(ctx)} — {ex['risk']} flood risk** ({basis})."]
    if ex["pct_vs_normal"] is not None:
        lines.append(f"Rainfall was **{ex['total_mm']:,} mm**, "
                     f"{_signed_pct(ex['pct_vs_normal'])} vs the {ex['normal_total_mm']:,} mm normal for {_region(ctx)}"
                     + ("." if ex["season_complete"] else f" over {_months_span(ex)}."))
    fc = _near_term(ctx, 7)
    if fc:
        w = _worst_day(fc)
        if w["mm"] < 2.5:
            lines.append("**Next 7 days:** essentially dry in the forecast.")
        else:
            lines.append(f"**Next 7 days:** heaviest rain forecast {_fmt_day(w['date'])} — "
                         f"about {_fmt_mm(w['mm'])} mm ({rain_band(w['mm'])}).")
    r = ctx["river"]
    if r:
        lines.append(f"**Nearest river:** {r['label'].lower()}.")
    lines.append("_Low / Medium / High compare rainfall with this region's normal; they are not recorded flood events._")
    lines.append("Ask **why** for the reasoning, or **what should I do** for precautions.")
    return "\n\n".join(lines)


def _month_desc(d):
    v = f"{d['delta_mm']:+,.0f} mm" + (f", {_signed_pct(d['pct_vs_normal'])}" if d["pct_vs_normal"] is not None else "")
    return f"{MONTH_NAME[d['month']]} ({v})"


def _explain_observed(ctx, ex, place, detail):
    risk, z = ex["risk"], ex["z_score"]
    sd, bands = ex["std_total_mm"], ex["bands"]
    out = [f"**Why {place} is rated {risk} risk**"]
    out.append(f"This is a direct calculation, not a guess: AquaShield compares the season's total rainfall with "
               f"{_region(ctx)}'s own 1901–2015 history. A typical year-to-year swing there is about {sd:,} mm "
               f"(one standard deviation).")

    bullets = [f"**Season total:** {ex['total_mm']:,} mm vs {ex['normal_total_mm']:,} mm normal "
               f"({_signed_pct(ex['pct_vs_normal'])}), which is **{abs(z):.1f} standard deviations "
               f"{'above' if z >= 0 else 'below'} normal** (z = {z:+.2f})."]

    total_delta = ex["total_mm"] - ex["normal_total_mm"]
    same_way = [d for d in ex["drivers"] if d["delta_mm"] * total_delta > 0 and abs(d["delta_mm"]) >= 0.05 * max(d["normal_mm"], 1)]
    same_way.sort(key=lambda d: -abs(d["delta_mm"]))
    if same_way:
        word = "extra rain" if total_delta > 0 else "shortfall"
        bullets.append(f"**Where the {word} came from:** {_join(_month_desc(d) for d in same_way[:3])}."
                       + (" The other months were close to normal." if len(same_way) < len(ex["drivers"]) else ""))
    else:
        bullets.append("**Month by month:** every month was close to its normal.")
    bullets.append(f"**The bands for {_region(ctx)}:** Low below {bands['medium_from_mm']:,} mm · "
                   f"Medium {bands['medium_from_mm']:,}–{bands['high_from_mm']:,} mm · "
                   f"High {bands['high_from_mm']:,} mm or more.")
    out.append("\n".join("- " + b for b in bullets))

    f = ex["flip"]
    if f:
        gap = abs(f["delta_mm"])
        way = "more" if f["delta_mm"] > 0 else "less"
        edge = "reaching" if f["delta_mm"] > 0 else "falling below"
        line = (f"**What would change it:** about {gap:,} mm {way} rain over the season ({edge} ≈{f['total_mm']:,} mm) "
                f"would make this **{f['to_risk']}**.")
        if gap <= 0.15 * sd:
            line += " That is a small margin, so this result sits close to the edge of its band."
        out.append(line)

    if detail:
        out.append(f"**The sum:** z = (season total − normal) ÷ standard deviation = "
                   f"({ex['total_mm']:,} − {ex['normal_total_mm']:,}) ÷ {sd:,} = {z:+.2f}. "
                   "Below 0 is Low, 0 up to 1 is Medium, 1 or more is High.")
    s = ctx["season"]
    if s and s["partial"]:
        out.append("_The latest month is still in progress and is projected from the days so far, so the class could "
                   "shift as the real figures arrive._")
    out.append("_Low / Medium / High describe how wet the season is versus normal — they are not recorded flood events. "
               "Terrain, drainage, dams and short cloudbursts matter too, so a Low season does not rule out local flash flooding._")
    return "\n\n".join(out), []


def _explain_outlook(ctx, ex, place, detail):
    risk = ex["risk"]
    conf, pct = _risk_phrase(ex)
    span = _months_span(ex)
    out = [f"**Why {place} is rated {risk} risk (early-season outlook)**"]
    out.append(f"Only {span} rainfall is in, so this is a forecast of how the season will end, from a logistic-regression "
               f"model trained on IMD data — not an observed result. It looks at how far each month is from {_region(ctx)}'s normal.")
    bullets = [f"**So far:** {ex['total_mm']:,} mm vs {ex['normal_total_mm']:,} mm normal ({_signed_pct(ex['pct_vs_normal'])})."]
    ds = sorted(ex["drivers"], key=lambda d: -abs(d["push"]))
    sup = [d for d in ds if d["push"] >= 0.3]
    aga = [d for d in ds if d["push"] <= -0.3]
    if sup:
        bullets.append(f"**Pushing toward {risk}:** {_join(_month_desc(d) for d in sup[:3])}.")
    if aga:
        bullets.append(f"**Pulling toward {ex['runner_up']}:** {_join(_month_desc(d) for d in aga[:2])}.")
    if not sup and not aga:
        bullets.append("**Month by month:** no single month stands out.")
    bullets.append("**Confidence:** " + " · ".join(f"{k} {round(ex['probabilities'].get(k, 0) * 100)}%"
                                                    for k in ("High", "Medium", "Low")) +
                   f" — {conf}" + (f"; the nearest alternative is {ex['runner_up']}." if conf == "borderline" else "."))
    out.append("\n".join("- " + b for b in bullets))
    if detail:
        out.append(f"**Under the hood:** {risk} beat {ex['runner_up']} by {ex['margin']:+.2f} score points: "
                   f"{ex['baseline_margin']:+.2f} baseline, "
                   + ", ".join(f"{MONTH_NAME[d['month']]} {d['push']:+.2f}" for d in ex["drivers"])
                   + f", overall average {ex['avg_push']:+.2f}.")
    out.append("_An early outlook is less reliable than a finished season: it can over- or under-call when the remaining months "
               "behave differently. The final class is calculated once June–September are complete._")
    return "\n\n".join(out), []


def answer_explain(ctx, detail=False):
    ex = ctx["explain"]
    place = _place(ctx)
    if not ex:
        note = _note_unplaced(ctx)
        if note:
            return note + "\n\n" + _how_it_works(), []
        msg, actions = _need_check(ctx)
        return msg + "\n\n" + _how_it_works(short=True), actions
    return (_explain_observed if ex["basis"] == "observed" else _explain_outlook)(ctx, ex, place, detail)


def _how_it_works(short=False):
    base = ("**How the risk level is decided:** AquaShield compares a region's June–September rainfall with that region's own "
            "1901–2015 history. Low = at or below its average, Medium = up to one standard deviation above, High = one "
            "standard deviation or more above. Once a season is complete this is a direct calculation; while it is still "
            "under way, a logistic-regression model trained on IMD data gives an early outlook from the months so far.")
    return base if short else base + " Once you've checked a place I can show exactly how its rainfall landed in a band."


# ---- 3. precautions -------------------------------------------------------

_PREP = {
    "Low": ("Stay aware", [
        "Save the numbers for your district control room and {tel:112}.",
        "Keep important papers in a waterproof pouch or folder.",
        "Know which of your roads and underpasses waterlog, and keep drains and gutters near home clear.",
        "Follow IMD and your state disaster-management authority for alerts when heavy rain is forecast.",
    ]),
    "Medium": ("Get ready", [
        "Keep a go-bag: ID and property papers in a waterproof pouch, medicines, torch, power bank, dry food and drinking water.",
        "Store valuables, electronics and documents on upper shelves or an upper floor.",
        "Clear drains and gutters near your home; keep phones and power banks charged.",
        "Know your route to higher ground and where the nearest relief centre is.",
        "Avoid parking in low-lying spots or underpasses when heavy rain is forecast.",
        "Follow IMD and state disaster-management alerts every day during rainy spells.",
    ]),
    "High": ("Act now", [
        "Pack a go-bag: ID and property papers in a waterproof pouch, medicines, torch, power bank, dry food, a whistle, some cash.",
        "Store about 3–4 litres of drinking water per person per day for at least 3 days.",
        "Move valuables, electronics, documents and medicines above likely water level (upper floor or high shelves).",
        "Agree a family meeting point; write down emergency contacts; learn your evacuation route and nearest relief centre.",
        "Park vehicles on high ground and keep the fuel tank at least half full.",
        "Clear drains near your home; keep phones and power banks charged and a battery radio if you have one.",
        "Stay off low-lying roads, causeways, underpasses and river banks; postpone non-essential travel during heavy-rain alerts.",
        "Follow IMD, state and district alerts closely, and leave early if authorities tell you to evacuate.",
    ]),
}

_PERSONA = [
    (r"\b(elder\w*|old (age|people|parents?)|senior|disab\w*|wheelchair|mobility|bedridden)\b",
     "For elderly or less mobile family members",
     ["Move them to an upper floor early; don't wait for water to rise.",
      "Keep a week of their medicines, spare glasses and mobility aids in the go-bag.",
      "Tell neighbours or local volunteers who needs help to evacuate."]),
    (r"\b(child|children|kid|kids|baby|babies|infant|toddler|pregnan\w*)\b",
     "With children, babies or pregnancy",
     ["Pack formula, nappies, ORS and any prescriptions; keep a recent photo of each child.",
      "Keep children away from drains, streams and floodwater — it can hide open manholes and carry sewage.",
      "If someone is pregnant or near term, note the nearest hospital and plan to leave early."]),
    (r"\b(pet|pets|dog|dogs|cat|cats|cattle|cow|cows|livestock|buffalo|goat\w*|animals?)\b",
     "For pets and livestock",
     ["Take pets with you and carry food, water and a leash or carrier.",
      "Move livestock to high ground early and untie them — they can swim if released.",
      "Keep animal feed and fodder raised off the ground."]),
    (r"\b(farm\w*|crop\w*|field\w*|agricultur\w*|harvest\w*|paddy|irrigation)\b",
     "For farmers",
     ["Harvest what is ready if rain is imminent and move produce and seed to dry, raised storage.",
      "Clear field drains and bunds; move pumps, tools and fertiliser above flood level.",
      "Keep photos of crops and records — they support relief and crop-insurance claims."]),
    (r"\b(car|vehicle|driv\w+|bike|scooter|motorcycle|two-?wheeler)\b",
     "For vehicles",
     ["Park on high ground before the rain, away from trees and drains; keep fuel at least half full.",
      "Never drive into water of unknown depth — about 30 cm (1 ft) can float a car.",
      "Keep a torch, a phone charger and a rope or tow strap in the vehicle."]),
    (r"\b(ground floor|basement|low[- ]lying|slum|hut|kutcha|river ?bank|near (a |the )?river|apartment|flat)\b",
     "For ground-floor, basement or low-lying homes",
     ["Move electronics and documents up now and raise appliances on bricks or blocks.",
      "Know how to switch off the mains and gas — but only from dry ground.",
      "Plan to leave early; basements and ground floors can fill within minutes in a flash flood."]),
    (r"\b(shop|store|business|office|factory|warehouse|stock|inventory)\b",
     "For shops and businesses",
     ["Move stock and records off the floor; take backups of accounts off-site.",
      "Photograph stock and premises now for insurance.",
      "Know how to isolate power and gas, and keep staff contact numbers handy."]),
]


def answer_precautions(ctx, message=""):
    ex = ctx["explain"]
    note = _note_unplaced(ctx)
    t = message.lower()

    if ex:
        risk = ex["risk"]
    else:
        risk = None

    if note and not ctx["location"]:
        # Still useful: give the generic (medium) checklist, but say why it's generic.
        risk_for_list, head = "Medium", "General flood precautions"
        lead = note
    elif note:
        risk_for_list, head, lead = "Medium", "General flood precautions", note
    elif not risk:
        risk_for_list, head = "Medium", f"Flood precautions for {_place(ctx)}"
        lead = ("I haven't seen a flood-risk result for this place yet, so this is the standard checklist. "
                "Run the check and I'll tailor it to the risk level.")
    else:
        risk_for_list = risk
        head = f"Precautions for {_place(ctx)} — {risk} flood risk"
        lead = None

    title, items = _PREP[risk_for_list]
    out = [f"**{head}**"]
    if lead:
        out.append(lead)

    urgent = []
    near = _near_term(ctx, 3)
    w = _worst_day(near)
    if w and w["mm"] >= 64.5:
        when = "today" if w["date"] == near[0]["date"] else _fmt_day(w["date"])
        urgent.append(f"**Heavy rain is forecast {when}** (about {_fmt_mm(w['mm'])} mm, {rain_band(w['mm'])}). "
                      "Treat that day as an active alert: finish the steps below before it arrives, avoid unnecessary trips, "
                      "and stay away from low-lying roads, underpasses and riverbanks.")
    elif w and w["mm"] >= 15.6 and risk in ("Medium", "High"):
        urgent.append(f"Moderate rain is forecast in the next 3 days (up to {_fmt_mm(w['mm'])} mm). "
                      f"With a {risk} seasonal risk here, keep drains clear and avoid waterlogged stretches.")
    r = ctx["river"]
    if r and r["key"] in ("orange", "red"):
        urgent.append(f"**River flow is forecast to rise {'sharply' if r['key'] == 'red' else 'well above normal'}**"
                      + (f" (peak {r['peak_label']})" if r["peak_label"] else "") +
                      ". If you live or work near the river, move valuables up now, avoid the riverbank and "
                      "causeways, and be ready to leave if authorities advise.")
    elif r and r["key"] == "yellow":
        urgent.append("River flow is forecast to run above recent levels — keep an eye on local updates if you are near it.")
    if urgent:
        out.append("**Right now**\n" + "\n".join("- " + u for u in urgent))
    elif ex and w:
        out.append("**Right now:** no heavy rain is forecast for the next 3 days, so this is a good time to get prepared "
                   "rather than react.")

    out.append(f"**{title}**\n" + "\n".join("- " + i for i in items))

    extras = []
    for pat, who, tips in _PERSONA:
        if re.search(pat, t):
            extras.append(f"**{who}**\n" + "\n".join("- " + tip for tip in tips))
    if extras:
        out.extend(extras[:2])
    else:
        out.append("_Tell me about your situation — elderly family, young children, pets or livestock, a farm, a vehicle, "
                   "a ground-floor home or a shop — and I'll add tips for it._")

    if risk == "Low":
        out.append("_A Low seasonal level doesn't remove the risk of a sudden local cloudburst, so the daily forecast still matters._")
    return "\n\n".join(out), []


# ---- 4. travel ------------------------------------------------------------

def _pick_days(text, fc):
    """Which forecast days does the person mean? -> (indices, window_note)."""
    t = text.lower()
    n = len(fc)
    if re.search(r"\bday after( tomorrow)?\b", t):
        idx = [2]
    elif re.search(r"\btomorrow\b", t):
        idx = [1]
    elif re.search(r"\b(today|tonight|right now|this (morning|afternoon|evening))\b", t):
        idx = [0]
    elif re.search(r"\bin (\d+) days?\b", t):
        idx = [int(re.search(r"\bin (\d+) days?\b", t).group(1))]
    elif re.search(r"\bweekend\b", t):
        idx = [i for i, d in enumerate(fc) if date.fromisoformat(d["date"]).weekday() >= 5]
    else:
        m = re.search(r"\b(?:on |this |next |coming )?" + _DAY_WORDS + r"\b", t)
        if m:
            names = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
            target = names.index(m.group(1)[:3])
            idx = [i for i, d in enumerate(fc) if date.fromisoformat(d["date"]).weekday() == target][:1]
            if not idx:
                return [], "beyond"
        else:
            return list(range(n)), None
    idx = [i for i in idx if 0 <= i < n]
    return (idx, None) if idx else ([], "beyond")


_TRAVEL_TIPS = {
    0: "No special precautions beyond the usual.",
    1: "Carry rain gear, allow extra time, and watch for slippery roads and puddles that hide potholes. "
       "Heavier showers can still cause short-lived waterlogging in low spots.",
    2: "Postpone if you can. If you must go: travel in daylight, avoid underpasses, low bridges and waterlogged stretches, "
       "keep the fuel tank topped up, and tell someone your route.",
    3: "Avoid non-essential travel. Rain at this level can waterlog roads and cut off low-lying areas. "
       "If you can't postpone, check road conditions with local police first and never drive or walk through floodwater.",
}


def answer_travel(ctx, message=""):
    fc = ctx["forecast"]
    place = _place(ctx)
    if not ctx["location"]:
        return ("Pick a place first — search a city, district or state above — and I'll read its 7-day rainfall "
                "forecast to advise on travel."), []
    if not fc:
        return (f"I couldn't load a rainfall forecast for **{place}** just now. Check the IMD forecast or your local "
                f"news before travelling, and try asking again in a moment."), []

    idx, note = _pick_days(message, fc)
    if note == "beyond" or not idx:
        return (f"My forecast only covers the next {len(fc)} days "
                f"({_fmt_day(fc[0]['date'])} – {_fmt_day(fc[-1]['date'])}), so I can't speak to that day yet. "
                "Ask about a day in that window, or check back closer to your trip."), []

    def label(i):
        d = fc[i]
        rel = {0: "Today", 1: "Tomorrow"}.get(i)
        return f"{rel}, {_fmt_day(d['date'])}" if rel else _fmt_day(d["date"])

    def line(i):
        d = fc[i]
        v = VERDICTS[travel_level(d["mm"], d["gust"])]
        chance = f", {d['prob']}% chance" if d["prob"] is not None else ""
        return f"- **{label(i)}** — {v['mark']} {v['label']}: {rain_band(d['mm'])}, ≈{_fmt_mm(d['mm'])} mm{chance}"

    out = []
    focused = len(idx) <= 2
    if focused:
        out.append(f"**Travel outlook for {place}**")
        for i in idx:
            d = fc[i]
            lvl = travel_level(d["mm"], d["gust"])
            v = VERDICTS[lvl]
            out.append(line(i)[2:].replace("**", "**", 1))  # drop the bullet for single-day layout
            tip = _TRAVEL_TIPS[lvl]
            if d["gust"] is not None and d["gust"] >= 50:
                tip += f" Gusts up to {d['gust']:.0f} km/h are forecast — take care on two-wheelers and with high-sided vehicles."
            if i >= 4:
                tip += " This is several days out, so the forecast may still shift."
            out.append(tip)
    else:
        levels = [travel_level(d["mm"], d["gust"]) for d in fc]
        worst = max(range(len(fc)), key=lambda i: fc[i]["mm"])
        if max(levels) == 0:
            head = "Good news: the forecast is essentially dry, so travel conditions look fine."
        elif max(levels) <= 1:
            head = f"No heavy rain is forecast; the wettest day is {label(worst)} (≈{_fmt_mm(fc[worst]['mm'])} mm)."
        else:
            head = (f"Heavy rain is in the forecast: the worst day is **{label(worst)}** "
                    f"(≈{_fmt_mm(fc[worst]['mm'])} mm, {rain_band(fc[worst]['mm'])}).")
        out.append(f"**Travel outlook for {place}**\n{head}")
        out.append("\n".join(line(i) for i in idx))
        best = min(idx, key=lambda i: (travel_level(fc[i]["mm"], fc[i]["gust"]), fc[i]["mm"], i))
        bad = [label(i).split(",")[0] if i < 2 else _fmt_day(fc[i]["date"]).split()[0]
               for i in idx if travel_level(fc[i]["mm"], fc[i]["gust"]) >= 2]
        tail = f"**Best day to travel:** {label(best)}."
        if bad:
            tail += f" **Better to avoid:** {_join(bad)}."
        out.append(tail)

    # Overlays: river + wet season
    r = ctx["river"]
    chosen_levels = [travel_level(fc[i]["mm"], fc[i]["gust"]) for i in idx]
    if r and r["key"] in ("orange", "red"):
        out.append(f"**River alert:** flow near {place} is forecast to rise "
                   f"{'sharply' if r['key'] == 'red' else 'well above normal'}"
                   + (f" (peak {r['peak_label']})" if r["peak_label"] else "") +
                   ". Avoid riverside roads, causeways and low bridges.")
    ex = ctx["explain"]
    if ex and ex["risk"] == "High" and max(chosen_levels) >= 1:
        out.append(f"This region had an unusually wet {_season_name(ctx)} (High risk), so give low-lying roads extra "
                   "caution whenever rain is forecast.")

    out.append("_Rainfall-based guide using IMD intensity bands. It doesn't include road closures or traffic — check local "
               "police and IMD warnings before you set off. Forecasts are less certain beyond about 3 days._")
    return "\n\n".join(out), []


# ---- river / climate / about ---------------------------------------------

def answer_river(ctx):
    place = _place(ctx)
    if not ctx["location"]:
        return "Search a place first and I'll look at the river-flow outlook near it.", []
    r = ctx["river"]
    if not r:
        return (f"I don't have a river-flow outlook for **{place}**. Either the check hasn't been run yet, or no modelled "
                "river passes within about 5 km of this point. Rain-based guidance still applies — ask me about travel or "
                "precautions."), []
    lines = [f"**River outlook near {place}:** {r['label']}"
             + (f" ({r['trend']})." if r["trend"] else ".")]
    bits = []
    if r["peak"] is not None:
        bits.append(f"forecast peak ≈{r['peak']:.3g} m³/s" + (f" ({r['peak_label']})" if r["peak_label"] else ""))
    if r["baseline"] is not None:
        bits.append(f"usual flow ≈{r['baseline']:.3g} m³/s")
    if r["ratio"] is not None:
        bits.append(f"about {r['ratio']:.1f}× the usual")
    if bits:
        lines.append("- " + "; ".join(bits).capitalize() + ".")
    advice = {
        "red": "A sharp rise is forecast. Keep away from the river and low-lying areas nearby, and follow official flood warnings.",
        "orange": "A significant rise is forecast. Stay alert near rivers and in low-lying areas, and be ready to move.",
        "yellow": "Flow is forecast to run above recent levels. Keep an eye on local updates if you are near the river.",
        "green": "No significant rise is forecast over the next 7 days.",
    }[r["key"]]
    lines.append(advice)
    lines.append("_This compares the forecast with that river's own recent flow — it is a trend signal, not an official "
                 "flood-stage reading. For warnings, check CWC, IMD or your state disaster-management authority._")
    return "\n\n".join(lines), []


def answer_climate(ctx):
    ex = ctx["explain"]
    loc = ctx["location"]
    if not loc or not loc["subdivision"]:
        return "Search a place first and I'll show its usual June–September rainfall pattern.", []
    from predict import get_normal_rainfall
    n = get_normal_rainfall(loc["subdivision"])
    if not n:
        return "I don't have long-term averages for this region.", []
    wettest = max(MONSOON, key=lambda m: n[m])
    driest = min(MONSOON, key=lambda m: n[m])
    rows = "\n".join(f"- {MONTH_NAME[m]}: ≈{n[m]:,.0f} mm" for m in MONSOON)
    return (f"**Usual monsoon rainfall in {_region(ctx)}** (1901–2015 average):\n\n{rows}\n\n"
            f"{MONTH_NAME[wettest]} is typically the wettest month and {MONTH_NAME[driest]} the driest of the four, "
            f"so flood-related disruption is most likely around {MONTH_NAME[wettest]}. "
            "For a specific trip, ask me about the next 7 days and I'll use the live forecast."), []


def answer_about():
    return (
        "**How AquaShield AI works**\n\n"
        "- **Risk level:** a completed June–September season is classed Low / Medium / High by comparing its total rainfall with "
        "that region's own 1901–2015 history (a direct calculation). While a season is still under way, a logistic-regression "
        "model trained on IMD data gives an early outlook from the months so far; June alone is too little to forecast from.\n"
        "- **Rain data:** this season's actual rainfall for the place, from Open-Meteo. A month still in progress is projected from the days so far.\n"
        "- **Forecast and travel advice:** Open-Meteo daily rainfall forecasts, read against IMD's rainfall intensity bands.\n"
        "- **River outlook:** Open-Meteo's flood API (Copernicus GloFAS), judged against that river's own recent flow.\n\n"
        "**Limits worth knowing:** the labels come from rainfall statistics, not recorded flood events; the model can't see "
        "terrain, drainage, dams or local conditions; and the place-to-region match is approximate. Treat it as guidance and "
        "follow IMD and your district administration for official warnings."), []


# ---- 5. emergency ---------------------------------------------------------

_EMERGENCY_NUMBERS = ("Emergency numbers (India): {tel:112} national emergency · {tel:108} ambulance · "
                      "{tel:100} police · {tel:101} fire · {tel:1078} disaster-management helpline "
                      "(or your district control room).")

_E_GENERAL = ("If flooding is happening or about to", [
    "**Move to higher ground or an upper floor now.** Don't wait to see how far the water rises.",
    "**Don't walk, swim or drive through floodwater.** About 15 cm (6 in) of moving water can knock an adult over; "
    "30 cm (1 ft) can float a car; 60 cm (2 ft) can carry it away.",
    "**Stay away from electricity.** Don't touch switches, wires or appliances while wet or standing in water. "
    "Switch off the mains only if the switchboard is dry and reachable without wading. Keep clear of fallen power lines.",
    "**Take essentials only:** phone and power bank, medicines, ID, torch, water. Leave the rest.",
    "**Tell people where you are.** Call {tel:112}, share your live location with family, and save phone battery.",
    "**Follow evacuation orders** from the police, district administration or NDRF/SDRF without delay and go to the "
    "designated relief centre.",
    "**Don't go into a closed attic or basement** — you can get trapped. If you must go to the roof, take a torch, whistle "
    "and something bright to signal with.",
])

_E_SCENARIOS = [
    ("vehicle", r"\b(car|vehicle|bike|scooter|motorcycle|bus|truck|driving|driven|drive|road|auto)\b",
     "If you are in a vehicle", [
         "**Don't drive into water you can't see the bottom of.** Turn around and take another route.",
         "If the car stalls or water is rising around it, **leave the vehicle immediately** and move to higher ground — don't try to restart it.",
         "If the doors won't open because of water pressure, open a window (or break it) and climb out. Electric windows may fail once wet, so don't wait.",
         "Never shelter under or beside the vehicle; a car can float and then drift or roll.",
         "Call {tel:112} and give your location or the nearest landmark."]),
    ("electric", r"\b(electric\w*|power|current|shock|wire|wiring|switch|socket|inverter|generator)\b",
     "Electrical safety", [
         "**Don't touch anything electrical while standing in or near water.**",
         "Switch off the mains only if the switchboard is dry and you can reach it without stepping in water. Otherwise leave it and call the electricity board.",
         "Keep at least 10 m (about 30 ft) away from fallen or low-hanging power lines and anything in contact with them.",
         "Never run a generator or inverter indoors or in a closed space — carbon-monoxide poisoning is a real danger.",
         "Don't use wet appliances; have them checked before switching them on again."]),
    ("building", r"\b(house|home|room|building|flat|apartment|floor|roof|terrace|trapped|inside|indoors|basement|stairs)\b",
     "If you are in a building", [
         "**Go to the highest safe floor** (the upper floor or terrace) and take your phone, power bank, water, medicines and torch.",
         "Don't use the lift. Keep away from walls and doors that are being pushed by water.",
         "If you're trapped, call {tel:112}, give your exact address and floor, and say who needs help (children, elderly, anyone injured).",
         "Make yourself visible and audible: a bright cloth, torch or phone light, and a whistle. Don't stay on the ground floor.",
         "Don't try to wade out unless the water is shallow and slow and you know the route — floodwater hides open drains and debris."]),
    ("outdoors", r"\b(outside|outdoor\w*|street|walking|on foot|field|village|stream|bridge|nala|nullah|canal|crossing)\b",
     "If you are outdoors", [
         "**Get to higher ground immediately.** Flash floods can arrive within minutes, even with a clear sky overhead.",
         "Don't cross streams, nalas, causeways or flooded bridges, even if they look shallow — turn back.",
         "Stay away from riverbanks, drains, culverts and manholes; the water often hides open covers.",
         "Avoid trees, hoardings and electric poles during storms.",
         "If you're swept into water, try to float on your back with feet pointing downstream and steer toward the bank."]),
    ("evacuate", r"\b(evacuat\w*|relief (camp|centre|center)|shelter|leave home|go-?bag)\b",
     "If you are told to evacuate", [
         "**Leave early** — roads can close quickly.",
         "Take the go-bag: ID and papers in a waterproof pouch, medicines, power bank, torch, water, dry food, warm clothes.",
         "Lock up, and switch off gas and (if safe and dry) the mains before leaving.",
         "Use the routes the authorities specify; don't take shortcuts through low ground.",
         "Take pets and tell a neighbour or relative where you are going. Register at the relief centre."]),
    ("after", r"\b(after|receded|subsid\w*|gone down|clean ?up|cleaning|return\w*|recover\w*|drinking water|safe to drink|contaminat\w*|disease|cholera|snake\w*|food)\b",
     "After the water goes down", [
         "**Return only when the authorities say it is safe,** and check for cracks or leaning walls before going in.",
         "Treat floodwater as contaminated (sewage, chemicals, sharp debris). Wear boots and gloves, and wash with clean water and soap.",
         "**Don't drink tap water until it is declared safe.** Boil water for at least 1 minute or use chlorine tablets; use ORS for diarrhoea and see a doctor if it lasts.",
         "Throw away food and medicines that touched floodwater.",
         "Don't use electrical appliances or the mains until an electrician has checked them. Watch for snakes and insects in debris.",
         "Photograph damage before cleaning up, for relief and insurance claims."]),
]


def answer_emergency(ctx, message, urgent):
    t = message.lower()
    out = []
    if urgent:
        out.append("**⚠ If you are in immediate danger, call {tel:112} now.** Then follow these steps.")
    else:
        out.append("**Flood emergency guidance**")

    matched = [s for s in _E_SCENARIOS if re.search(s[1], t)]
    # "after" wins when it is clearly about recovery; a bare "road/drive" shouldn't drown out a more specific match
    if len(matched) > 1:
        specific = [s for s in matched if s[0] != "vehicle" or re.search(r"\b(car|vehicle|bike|scooter|bus|truck|driv\w+)\b", t)]
        matched = specific or matched
    matched = matched[:2]

    if matched:
        for _, _, title, steps in matched:
            out.append(f"**{title}**\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1)))
        out.append("Tell me where you are — in a **vehicle**, **building**, **outdoors** — or ask about **after the flood**, "
                   "and I'll give the specific steps for that.")
    else:
        title, steps = _E_GENERAL
        out.append(f"**{title}**\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1)))
        out.append("Tell me where you are — in a **vehicle**, **building** or **outdoors** — and I'll give steps for exactly that.")

    out.append(_EMERGENCY_NUMBERS)

    ex, r = ctx["explain"], ctx["river"]
    bits = []
    if ex:
        bits.append(f"seasonal flood risk is **{ex['risk']}**")
    near = _near_term(ctx, 3)
    w = _worst_day(near)
    if w and w["mm"] >= 15.6:
        bits.append(f"up to {_fmt_mm(w['mm'])} mm of rain is forecast in the next 3 days")
    if r and r["key"] in ("orange", "red"):
        bits.append("river flow is forecast to rise sharply")
    if bits and ctx["location"]:
        out.append(f"_For {_place(ctx)}: " + "; ".join(bits) + ". I can't see live road or water-level conditions, "
                   "so rely on local alerts and the authorities._")
    return "\n\n".join(out), []


# ---- flood outlook / rainfall so far / amounts / glossary / misc ----------

_VERDICT_OUTLOOK = {
    0: "Nothing in the forecast points to flooding in the next 7 days.",
    1: "Some rain is on the way. Flooding isn't indicated, but keep an eye on the daily updates.",
    2: "Heavy rain or a notable river rise is in the picture, so local waterlogging and flash flooding are possible. Stay alert.",
    3: "Very heavy rain or a sharp river rise is forecast, so flooding is a real possibility. Treat it as an active alert.",
}


def answer_outlook(ctx):
    """'Will it flood?' - read the rain forecast, river outlook and season together. Never a flood probability."""
    if not ctx["location"]:
        return ("Pick a place first — search a city, district or state above — and I'll check its 7-day rain forecast "
                "and river outlook."), []
    place = _place(ctx)
    fc, ex, r = ctx["forecast"], ctx["explain"], ctx["river"]
    level, bullets = 0, []

    if fc:
        week = fc[:7]
        w = _worst_day(week)
        vheavy = [d for d in week if d["mm"] >= 115.6]
        heavy = [d for d in week if 64.5 <= d["mm"] < 115.6]
        moderate = [d for d in week if 15.6 <= d["mm"] < 64.5]
        level = 3 if vheavy else 2 if heavy else 1 if moderate else 0
        if w["mm"] < 2.5:
            bullets.append(f"**Rain forecast ({len(week)} days):** essentially dry.")
        else:
            n_big = len(vheavy) + len(heavy)
            more = f" {n_big} day{'s' if n_big != 1 else ''} of heavy rain or more." if n_big else ""
            bullets.append(f"**Rain forecast ({len(week)} days):** wettest on {_fmt_day(w['date'])}, about "
                           f"{_fmt_mm(w['mm'])} mm ({rain_band(w['mm'])}).{more}")
    if r:
        level = max(level, {"green": 0, "yellow": 1, "orange": 2, "red": 3}[r["key"]])
        bullets.append(f"**Nearest river:** {r['label'].lower()}.")
    if ex:
        bullets.append(f"**This season's rainfall:** {ex['risk']} versus normal ({_signed_pct(ex['pct_vs_normal'])}).")
        if ex["risk"] == "High" and level >= 1:
            level = min(3, level + 1)
            bullets.append("After an unusually wet season, drains and ground are more likely to be saturated, "
                           "so I'm treating the rain above as more serious.")

    if not fc and not r:
        return (f"I couldn't load a rain forecast or river outlook for **{place}** just now, so I can't say anything "
                "about the next few days. Check the IMD forecast or local news, and try again in a moment."), []

    actions = []
    if not ex and ctx["location"]["subdivision"]:
        actions.append({"id": "run_check", "label": f"Run flood-risk check for {place}"})
    out = [f"**Flood outlook for {place}**", _VERDICT_OUTLOOK[level], "\n".join("- " + b for b in bullets),
           "_I can't predict a specific flood. This reads the rain forecast, river outlook and season together. "
           "Flash floods can still happen locally, so follow IMD, CWC and your district administration for official warnings._"]
    return "\n\n".join(out), actions


def answer_rainfall(ctx, message=""):
    """How much rain this season, and is it normal? Uses the figures the page is showing."""
    if not ctx["location"]:
        return "Search a place first and I'll show how much rain it has had this season.", []
    note = _note_unplaced(ctx)
    if note:
        return note, []
    ex, rain = ctx["explain"], ctx["rain"]
    if not ex or not rain:
        msg, actions = _need_check(ctx)
        return msg, actions
    place = _place(ctx)
    done = ex["season_complete"]
    out = [f"**{place}: {_season_name(ctx)} rainfall**" + ("" if done else " (so far)")]
    total = (f"- **Total:** {ex['total_mm']:,} mm vs {ex['normal_total_mm']:,} mm normal for {_region(ctx)} "
             f"({_signed_pct(ex['pct_vs_normal'])})")
    if ex["basis"] == "observed":
        z = ex["z_score"]
        total += f", {abs(z):.1f} standard deviations {'above' if z >= 0 else 'below'} normal"
    bullets = [total + "."]
    for d in ex["drivers"]:
        pct = d["pct_vs_normal"]
        vs = "near normal" if pct is None or abs(pct) < 10 else _signed_pct(pct) + " vs normal"
        bullets.append(f"- {MONTH_NAME[d['month']]}: {_fmt_mm(rain[d['month']])} mm (normal {_fmt_mm(d['normal_mm'])} mm, {vs})")
    out.append("\n".join(bullets))
    top = max(ex["drivers"], key=lambda d: d["delta_mm"])
    if top["delta_mm"] > 0 and top["pct_vs_normal"] is not None and top["pct_vs_normal"] >= 10:
        out.append(f"{MONTH_NAME[top['month']]} ran furthest above normal ({top['delta_mm']:+,.0f} mm).")
    if re.search(r"\b(last year|previous|earlier years?|past years?|before)\b", message.lower()):
        out.append("_I only hold this season's figures and the 1901–2015 normal, so I can't compare with a specific earlier year._")
    s = ctx["season"]
    if s and s["partial"]:
        out.append("_The latest month is still in progress and is projected from the days so far._")
    return "\n\n".join(out), []


_DAILY_IMPACT = [
    (15.6, "This is usually manageable: wet roads and some slippery stretches, little disruption."),
    (64.5, "Expect slippery roads, slow traffic and minor waterlogging where drains are poor."),
    (115.6, "Local waterlogging and traffic delays are likely, and low-lying areas and underpasses can flood."),
    (204.5, "Widespread waterlogging is likely, with flash-flood risk in low-lying, urban and hilly areas and serious travel disruption."),
    (float("inf"), "This is a very high flash-flood risk, with landslide danger on slopes and severe disruption. Treat it as an alert and avoid travel."),
]


def answer_amount(ctx, message):
    """The person quoted an amount in mm: a day's rain ('what if it rains 200 mm') or a season's total."""
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(?:mm|millimet\w+)", message.lower())
    try:
        mm = float(m.group(1).replace(",", ""))
    except (AttributeError, ValueError):
        return None
    loc = ctx["location"]
    sub = loc["subdivision"] if loc else None

    if mm >= 400:  # season-sized
        from predict import season_band
        sb = season_band(sub, mm) if sub else None
        if not sb:
            return (f"AquaShield judges a season's rainfall against that region's own history, so whether {mm:,.0f} mm is a "
                    "lot depends on the region. Search a place (one it can match to an IMD region) and ask again."), []
        way = "above" if sb["z_score"] >= 0 else "below"
        return (f"**{mm:,.0f} mm over June–September in {_region(ctx)}** would be {_signed_pct(sb['pct_vs_normal'])} vs the "
                f"{sb['normal_total_mm']:,} mm normal ({abs(sb['z_score']):.1f} standard deviations {way}), which AquaShield "
                f"would class as **{sb['risk']}**.\n\n"
                "_That is a rainfall measure, not a flood threshold: whether it floods depends on where and how fast the rain "
                "falls, plus drainage and terrain._"), []

    impact = next(text for limit, text in _DAILY_IMPACT if mm < limit)
    out = [f"**{mm:,.0f} mm in a day** falls in IMD's **{rain_band(mm)}** category.\n\n{impact}"]
    ex = ctx["explain"]
    if ex and ex["risk"] == "High" and mm >= 15.6:
        out.append(f"{_place(ctx)} just had an unusually wet season, so drains and ground may already be saturated.")
    out.append("_Rough guide from IMD intensity bands. Local drainage and how quickly the rain falls matter a lot._")
    return "\n\n".join(out), []


_GLOSSARY = [
    ("zscore", r"z[- ]?scores?|\bsigma\b",
     "**z-score:** how many standard deviations a season's total rainfall is above or below that region's own average: "
     "z = (season total − normal) ÷ standard deviation. Below 0 is Low, 0 up to 1 is Medium, 1 or more is High."),
    ("std", r"standard deviations?|std dev\w*",
     "**Standard deviation:** how much a region's seasonal rainfall typically swings from year to year. "
     "Roughly two years in three land within one standard deviation of normal."),
    ("imd", r"\bimd\b",
     "**IMD:** the India Meteorological Department, the national weather agency. AquaShield uses its 1901–2015 regional rainfall "
     "records and its rainfall-intensity bands for the travel advice."),
    ("ndrf", r"\b(ndrf|sdrf)\b",
     "**NDRF / SDRF:** the National and State Disaster Response Forces, specialist teams for flood rescue and relief. "
     "You reach them through the authorities: call {tel:112} or the disaster-management helpline {tel:1078}."),
    ("glofas", r"\bglofas\b|copernicus",
     "**GloFAS:** the Copernicus Global Flood Awareness System, a modelled river-discharge forecast. AquaShield compares it "
     "with that river's own recent flow, so it's a trend signal, not an official flood-stage reading."),
    ("flash", r"flash ?floods?",
     "**Flash flood:** a sudden flood, often within minutes to a few hours of intense rain (or a dam or embankment failure), "
     "with little warning. It can happen even in a season classed Low."),
    ("cloudburst", r"cloud ?bursts?",
     "**Cloudburst:** extremely intense rain over a small area in a short time, roughly 10 cm (100 mm) in an hour. "
     "It can trigger flash floods and landslides."),
    ("logreg", r"logistic regression",
     "**Logistic regression:** a simple statistical model that turns a few inputs into class probabilities. "
     "AquaShield uses one for the early-season outlook, from June–July or June–August rainfall."),
    ("anomaly", r"anomal(?:y|ies)",
     "**Rainfall anomaly:** how far a period's rainfall is from the region's normal, in mm or in standard deviations."),
    ("levels", r"\b(low|medium|high)\b", None),
]


def answer_glossary(ctx, message):
    t = message.lower()
    for key, pat, text in _GLOSSARY:
        if not re.search(pat, t):
            continue
        if key != "levels":
            return text, []
        out = ["**Low / Medium / High** describe how wet a June–September season is compared with that region's own "
               "1901–2015 history: **Low** is at or below its average, **Medium** is up to one standard deviation above, "
               "**High** is one standard deviation or more above."]
        sub = ctx["location"]["subdivision"] if ctx["location"] else None
        if sub:
            from predict import season_band
            b = season_band(sub, 0)["bands"]
            out.append(f"For {_region(ctx)}: Low below {b['medium_from_mm']:,} mm · Medium {b['medium_from_mm']:,}–"
                       f"{b['high_from_mm']:,} mm · High {b['high_from_mm']:,} mm or more over the season.")
        out.append("_They describe rainfall, not recorded flood events._")
        return "\n\n".join(out), []
    return ("I can explain: **z-score**, **standard deviation**, what **Low / Medium / High** mean, **IMD**, **NDRF / SDRF**, "
            "**GloFAS**, **flash floods** and **cloudbursts**. Which one?"), []


def answer_future():
    return ("I can't forecast a future monsoon season. What AquaShield can do is classify a finished season, and give an "
            "early outlook once the first months' rainfall is in. Even that is a modest signal, and June alone isn't enough. "
            "For the coming monsoon, IMD's long-range forecast (issued each April and updated in May) is the official source."), []


def answer_claims():
    return ("**Relief and insurance after a flood**\n\n"
            "1. **Document first:** photograph or film damage, including water marks, before cleaning up.\n"
            "2. **Keep records:** receipts for repairs, emergency stays and replaced items; copies of ID and property papers.\n"
            "3. **Tell your insurer early:** policies set their own notice deadlines and what they cover.\n"
            "4. **Report losses locally:** contact the district control room, tehsil or revenue office, or the state "
            "disaster-management authority about relief assessment. Eligibility and amounts vary by state.\n"
            "5. For helplines, call {tel:1078} or {tel:112}.\n\n"
            "_I can't advise on a specific policy or on eligibility. The authorities and your insurer decide that._"), []


def answer_otherplace(name, ctx):
    cur = _place(ctx)
    return (f"I can only work with the place selected on the page, which is **{cur}**, and I can't switch places from the "
            f"chat. To look at **{_title(name)}**, search it above and run the check, then ask me again."), []


def answer_nonenglish():
    return ("I can only read English right now, so I may miss what you're asking. Try, for example: _Is it safe to travel "
            "tomorrow?_ or _What should I do during a flood?_\n\n"
            "If you are in danger, call {tel:112} (ambulance {tel:108}) and move to higher ground.\n"
            "आपातकाल में 112 पर कॉल करें। · అత్యవసరం అయితే 112 కి కాల్ చేయండి."), []


_PLACE_STOP = set("""the a an my our this that these those it its here there today tomorrow tonight yesterday now week weekend month year
next last coming monday tuesday wednesday thursday friday saturday sunday mon tue wed thu fri sat sun
january february march april may june july august september october november december jan feb mar apr jun jul aug sep oct nov dec
rain rainfall river flood flooding floods risk travel trip precautions safety forecast weather home house car area place city town village
me us you them general particular case emergency monsoon season normal average""".split())

_PLACE_PATTERNS = [
    r"^\W*(?:and |so )?(?:what|how) about (?:in |for |at )?([a-z][a-z .'-]{1,40}?)\W*$",
    r"\b(?:switch|change|move|go|look up|search|check)(?: it| this)?(?: over)? (?:to|for) ([a-z][a-z .'-]{1,40}?)\W*$",
    r"\b(?:risk|flood risk|forecast|weather|rain|rainfall|flooding|travel|safe|precautions?)\b.{0,12}\b(?:in|for|at|near|of) "
    r"([a-z][a-z .'-]{1,40}?)\W*$",
]


def _other_place(message, ctx):
    """A different place named in the message (the chat can't switch places), else None."""
    loc = ctx["location"]
    if not loc:
        return None
    t = re.sub(r"\s+", " ", message.lower()).strip()
    for pat in _PLACE_PATTERNS:
        m = re.search(pat, t)
        if not m:
            continue
        cand = m.group(1).strip(" .'-")
        words = cand.split()
        if not words or len(words) > 4 or any(w in _PLACE_STOP for w in words):
            continue
        here = (loc["label"] + " " + (loc["subdivision"] or "")).lower()
        if cand in here or any(w in here.split() for w in words if len(w) > 3):
            continue
        return cand
    return None


# ---- small talk / fallback ------------------------------------------------

def _suggestions(ctx, done=()):
    ex, loc = ctx["explain"], ctx["location"]
    if not loc or not loc["subdivision"]:
        s = ["What to do during a flood?", "How does the prediction work?", "Emergency numbers"]
    elif not ex:
        s = ["Will it flood this week?", "Can I travel tomorrow?", "What to do during a flood?"]
    else:
        s = [f"Why is it {ex['risk']} risk?", "Will it flood this week?", "What precautions should I take?",
             "How much rain did we get?", "Can I travel tomorrow?", "What if flooding starts?", "Is the river a concern?"]
    mapping = {"explain": "Why is it", "precautions": "What precautions", "travel": "Can I travel",
               "emergency": "What if flooding", "river": "Is the river", "outlook": "Will it flood",
               "rainfall": "How much rain"}
    for intent in done:
        key = mapping.get(intent)
        if key:
            s = [x for x in s if not x.startswith(key)]
    return s[:3]


def _greeting(ctx):
    ex, loc = ctx["explain"], ctx["location"]
    if ex:
        status = (f"I'm looking at **{loc['label']}**: **{ex['risk']}** flood risk for the {_season_name(ctx)}.")
    elif loc and loc["subdivision"]:
        status = f"I'm looking at **{loc['label']}**, but you haven't run the flood-risk check yet."
    elif loc:
        status = _note_unplaced(ctx)
    else:
        status = "Search a place above and I'll tailor everything to it."
    return ("Hi, I'm the AquaShield AI assistant. " + status + "\n\n"
            "Ask me about **risk**, **precautions**, **travel** or **what to do in a flood**.")


def _fallback(ctx):
    return ("I'm not sure I understood that. Try asking about this place's flood risk, precautions, "
            "travel safety, or what to do if flooding starts.\n\n"
            "In danger right now? Call {tel:112}, move to higher ground and stay out of floodwater.")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def respond(message, context=None, last_intent=None):
    ctx = clean_context(context)
    intents, urgent = detect_intents(message, last_intent)
    actions, parts = [], []
    severity = "urgent" if urgent else "info"

    # The chat can't switch places; say so rather than answering about the wrong one.
    other = None if "emergency" in intents else _other_place(message, ctx)
    if other:
        intents = ["otherplace"]

    def add(res):
        text, acts = res
        parts.append(text)
        for a in acts:
            if a not in actions:
                actions.append(a)

    if not intents:
        parts.append(_fallback(ctx))
    for intent in intents:
        if intent == "emergency":
            add(answer_emergency(ctx, message, urgent))
            if any(ord(c) > 0x24F for c in message):
                parts[-1] += "\n\nआपातकाल में 112 पर कॉल करें। · అత్యవసరం అయితే 112 కి కాల్ చేయండి."
        elif intent == "otherplace":
            add(answer_otherplace(other, ctx))
        elif intent == "nonenglish":
            add(answer_nonenglish())
        elif intent == "explain":
            detail = bool(re.search(r"\b(detail|technical|break ?down|under the hood|how (is|was|does).{0,20}(calculat|work|decid))", message.lower())) \
                or last_intent == "explain" and bool(re.search(r"\b(more|detail|elaborate)\b", message.lower()))
            add(answer_explain(ctx, detail))
        elif intent == "risk":
            if ctx["explain"]:
                parts.append(answer_risk(ctx))
            elif _note_unplaced(ctx):
                parts.append(_note_unplaced(ctx))
            else:
                msg, acts = _need_check(ctx)
                add((msg, acts))
        elif intent == "outlook":
            add(answer_outlook(ctx))
        elif intent == "worried":
            if ctx["location"]:
                text, acts = answer_outlook(ctx)
                add(("That's understandable. Here is what I can see for your area.\n\n" + text
                     + "\n\n_If you are in danger right now, call {tel:112}._", acts))
            else:
                parts.append("That's understandable. Search your place above and I'll check the forecast and river for it. "
                             "If you are in danger right now, call {tel:112} and move to higher ground.")
        elif intent == "rainfall":
            add(answer_rainfall(ctx, message))
        elif intent == "amount":
            res = answer_amount(ctx, message)
            add(res if res else (_fallback(ctx), []))
        elif intent == "glossary":
            add(answer_glossary(ctx, message))
        elif intent == "future":
            add(answer_future())
        elif intent == "claims":
            add(answer_claims())
        elif intent == "precautions":
            add(answer_precautions(ctx, message))
            if ctx["location"] and ctx["location"]["subdivision"] and not ctx["explain"]:
                actions.append({"id": "run_check", "label": f"Run flood-risk check for {_place(ctx)}"})
        elif intent == "travel":
            add(answer_travel(ctx, message))
        elif intent == "river":
            add(answer_river(ctx))
        elif intent == "climate":
            add(answer_climate(ctx))
        elif intent == "about":
            res = answer_about()
            if re.search(r"\b(are|r) (you|u)\b", message.lower()):
                res = ("I'm AquaShield's built-in assistant: a rule-based program, not a general-purpose AI chatbot. "
                       "Everything I say is built from this app's model and live data.\n\n" + res[0], res[1])
            add(res)
        elif intent in ("help", "greeting"):
            parts.append(_greeting(ctx))
            if ctx["location"] and ctx["location"]["subdivision"] and not ctx["explain"]:
                actions.append({"id": "run_check", "label": f"Run flood-risk check for {_place(ctx)}"})
        elif intent == "thanks":
            parts.append("You're welcome. Stay safe — ask me anything else about the forecast, precautions or what to do in a flood.")
        elif intent == "bye":
            parts.append("Take care and stay safe. I'm here whenever you need me.")

    return {
        "reply": "\n\n---\n\n".join(parts),
        "intents": intents,
        "suggestions": [] if intents == ["emergency"] and urgent else _suggestions(ctx, intents),
        "actions": actions,
        "severity": severity,
    }
