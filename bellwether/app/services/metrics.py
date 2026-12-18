"""Pure business rules (no database): comparing results with forecasts, surprises and news tags."""
import re

# ---------- economic releases: actual vs forecast ------------------------------------------

_NUMBER_RE = re.compile(r"^[<>~≈\s]*([-+]?)\s*[$€£]?\s*([-+]?\d[\d,]*\.?\d*)\s*([KMBTkmbt]?)\s*%?")
_MULT = {"K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}

# For these indicators a HIGHER number is bad news (unemployment, jobless claims ...)
LOWER_IS_BETTER = ("unemployment", "jobless", "claims")


def parse_value(text: str | None) -> float | None:
    """'0.2%' -> 0.2, '-1.2M' -> -1200000, '215K' -> 215000, '$3.5B' -> 3.5e9, '' -> None."""
    if not text:
        return None
    match = _NUMBER_RE.match(text.strip())
    if not match:
        return None
    sign, digits, suffix = match.groups()
    try:
        number = float(digits.replace(",", ""))
    except ValueError:
        return None
    if sign == "-":
        number = -abs(number)
    return number * _MULT.get(suffix.upper(), 1.0)


def compare_actual(actual: str | None, forecast: str | None, previous: str | None,
                   title: str) -> tuple[str | None, str | None]:
    """Return (direction, sentiment).

    direction: 'above' | 'below' | 'inline' - the actual figure relative to the forecast
               (relative to the previous figure when no forecast exists)
    sentiment: 'good' | 'bad' | 'neutral' - taking into account that for some indicators
               (unemployment ...) a lower number is better.
    """
    a = parse_value(actual)
    if a is None:
        return None, None
    reference = parse_value(forecast)
    if reference is None:
        reference = parse_value(previous)
    if reference is None:
        return None, None
    if abs(a - reference) < 1e-9:
        return "inline", "neutral"
    direction = "above" if a > reference else "below"
    lower_better = any(word in title.lower() for word in LOWER_IS_BETTER)
    good = (direction == "below") if lower_better else (direction == "above")
    return direction, "good" if good else "bad"


# ---------- earnings: surprise ----------------------------------------------------------------

BEAT_THRESHOLD_PCT = 1.0


def surprise_pct(actual: float | None, forecast: float | None) -> float | None:
    if actual is None or forecast is None or forecast == 0:
        return None
    return round((actual - forecast) / abs(forecast) * 100, 2)


def earnings_result(pct: float | None) -> str | None:
    if pct is None:
        return None
    if pct > BEAT_THRESHOLD_PCT:
        return "beat"
    if pct < -BEAT_THRESHOLD_PCT:
        return "miss"
    return "inline"


# ---------- news tagging ----------------------------------------------------------------------

TAG_KEYWORDS: dict[str, tuple[str, ...]] = {
    "earnings": ("earnings", "quarterly results", "eps", "revenue", "profit", "guidance"),
    "fed": ("federal reserve", "the fed", "fomc", "powell", "interest rate", "rate cut", "rate hike"),
    "inflation": ("inflation", "cpi", "pce", "consumer prices"),
    "jobs": ("jobs report", "payrolls", "unemployment", "jobless", "labor market"),
    "stocks": ("stocks", "s&p 500", "dow", "nasdaq", "wall street", "shares"),
    "bonds": ("treasury", "bond", "yield"),
    "oil": ("oil", "crude", "opec", "brent"),
    "crypto": ("bitcoin", "crypto", "ethereum"),
    "ipo": ("ipo", "initial public offering"),
    "tech": ("nvidia", "apple", "microsoft", "alphabet", "google", "amazon", "meta ", "tesla", "ai "),
    "currency": ("dollar", "euro", "yen", "forex", "currency"),
}


def derive_tags(*texts: str) -> list[str]:
    haystack = " ".join(texts).lower() + " "
    return [tag for tag, words in TAG_KEYWORDS.items() if any(w in haystack for w in words)]
