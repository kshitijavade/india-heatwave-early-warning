import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st

st.set_page_config(page_title="Heatwave Early Warning", layout="wide")

CITIES = {
    "Nagpur": (21.1458, 79.0882), "Delhi": (28.6139, 77.2090),
    "Jaipur": (26.9124, 75.7873), "Ahmedabad": (23.0225, 72.5714),
    "Hyderabad": (17.3850, 78.4867), "Kolkata": (22.5726, 88.3639),
    "Chennai": (13.0827, 80.2707), "Mumbai": (19.0760, 72.8777),
}
LEVELS = ["Low", "Caution", "High", "Extreme"]
COLORS = ["#3f8f6b", "#e3b73a", "#e0701f", "#b3261e"]
STEPS = [[0, COLORS[0]], [1/6, COLORS[0]], [1/6, COLORS[1]], [.5, COLORS[1]],
         [.5, COLORS[2]], [5/6, COLORS[2]], [5/6, COLORS[3]], [1, COLORS[3]]]


def heat_index_c(tc, rh):
    """Rothfusz regression with NWS adjustments. Input in C and %, output in C."""
    T = np.asarray(tc, dtype=float) * 9 / 5 + 32
    R = np.clip(np.asarray(rh, dtype=float), 10, 100)
    simple = 0.5 * (T + 61 + (T - 68) * 1.2 + R * 0.094)
    full = (-42.379 + 2.04901523 * T + 10.14333127 * R - 0.22475541 * T * R
            - 0.00683783 * T * T - 0.05481717 * R * R + 0.00122874 * T * T * R
            + 0.00085282 * T * R * R - 0.00000199 * T * T * R * R)
    dry = (R < 13) & (T >= 80) & (T <= 112)
    full -= np.where(dry, ((13 - R) / 4) * np.sqrt(np.abs((17 - np.abs(T - 95)) / 17)), 0)
    wet = (R > 85) & (T >= 80) & (T <= 87)
    full += np.where(wet, ((R - 85) / 10) * ((87 - T) / 5), 0)
    hi = np.where((simple + T) / 2 >= 80, full, simple)
    return (hi - 32) * 5 / 9


def risk_level(t, hi):
    lv = np.select([hi >= 52, hi >= 41, hi >= 32], [3, 2, 1], 0)
    return np.where(t >= 47, 3, np.where(t >= 43, np.maximum(lv, 2),
                    np.where(t >= 40, np.maximum(lv, 1), lv)))


@st.cache_data(ttl=1800, show_spinner="Fetching live forecasts...")
def fetch_raw(lat, lon):
    r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=15, params=dict(
        latitude=lat, longitude=lon, hourly="temperature_2m,relative_humidity_2m",
        forecast_days=7, timezone="Asia/Kolkata"))
    r.raise_for_status()
    h = pd.DataFrame(r.json()["hourly"])
    h["time"] = pd.to_datetime(h["time"])
    return h


def daily(city, h, dT, dH):
    h = h.copy()
    h["t"] = h["temperature_2m"] + dT
    h["rh"] = (h["relative_humidity_2m"] + dH).clip(10, 100)
    h["hi"] = heat_index_c(h["t"], h["rh"])
    h["date"] = h["time"].dt.date
    g = h.groupby("date")
    d = pd.DataFrame({"t": g["t"].max(), "hi": g["hi"].max(),
                      "rh": h.loc[g["t"].idxmax(), "rh"].values}).reset_index()
    d["level"] = risk_level(d["t"].values, d["hi"].values).astype(int)
    d["risk"] = d["level"].map(dict(enumerate(LEVELS)))
    d["city"] = city
    d["day"] = pd.to_datetime(d["date"]).dt.strftime("%a %d %b")
    return d


def advisory(row):
    tips = ["Normal outdoor activity is fine. Keep water with you.",
            "Avoid hard outdoor work from noon to 3 pm and drink water often.",
            "Limit outdoor exposure from 11 am to 4 pm. Check on elderly neighbours, children and outdoor workers.",
            "Stay indoors in the afternoon. Postpone outdoor labour. Seek medical care for dizziness, vomiting or confusion."]
    text = f"{row.city}, {row.day}: {row.risk} risk. Feels like {row.hi:.0f} C at {row.rh:.0f}% humidity. {tips[row.level]}"
    try:
        key = st.secrets.get("ANTHROPIC_API_KEY")
    except Exception:
        key = None
    if key and st.toggle("Rewrite with AI", help="Uses the Claude API for a plain-language advisory"):
        try:
            import anthropic
            msg = anthropic.Anthropic(api_key=key).messages.create(
                model="claude-sonnet-5-5", max_tokens=300,
                messages=[{"role": "user", "content":
                           f"Write a 3-sentence public heat advisory for residents. Facts: {text} "
                           "Be calm, specific and practical. Do not add facts."}])
            return msg.content[0].text
        except Exception as e:
            st.warning(f"AI advisory unavailable ({e}). Showing the rule-based version.")
    return text


st.title("Heatwave Early Warning Dashboard")
st.caption("Live hourly forecasts from Open-Meteo, cached for 30 minutes. Demonstration only, not an official warning.")

with st.sidebar:
    st.header("What-if scenario")
    dT = st.slider("Temperature change (C)", -3.0, 5.0, 0.0, 0.5)
    dH = st.slider("Humidity change (%)", -20, 20, 0, 5)
    city = st.selectbox("City", list(CITIES))

try:
    df = pd.concat([daily(c, fetch_raw(*xy), dT, dH) for c, xy in CITIES.items()], ignore_index=True)
except Exception as e:
    st.error(f"Could not reach the weather service: {e}")
    st.stop()

tab1, tab2, tab3, tab4 = st.tabs(["Overview", "Compare cities", "Risk mix", "Method"])

with tab1:
    piv = df.pivot(index="city", columns="day", values="level").reindex(list(CITIES))
    txt = df.pivot(index="city", columns="day", values="hi").reindex(list(CITIES)).round(0)
    days = list(dict.fromkeys(df["day"]))
    fig = go.Figure(go.Heatmap(z=piv[days].values, x=days, y=piv.index, text=txt[days].values,
                               texttemplate="%{text}", colorscale=STEPS, zmin=0, zmax=3, showscale=False))
    fig.update_layout(title="Heat index (C) and risk level by day", yaxis_autorange="reversed", height=380)
    st.plotly_chart(fig, use_container_width=True)
    c1, c2 = st.columns([1.6, 1])
    sub = df[df.city == city]
    with c1:
        f = px.line(sub, x="day", y=["t", "hi"], markers=True, title=f"{city}: max temperature vs heat index",
                    labels={"value": "C", "variable": ""})
        f.add_hline(y=41, line_dash="dash", annotation_text="High-risk heat index")
        st.plotly_chart(f, use_container_width=True)
    with c2:
        pick = st.selectbox("Day", sub["day"].tolist())
        st.subheader("Advisory")
        st.write(advisory(sub[sub.day == pick].iloc[0]))

with tab2:
    m = st.radio("Measure", ["hi", "t", "rh"], horizontal=True,
                 format_func=lambda k: {"hi": "Heat index", "t": "Max temperature", "rh": "Humidity"}[k])
    chosen = st.multiselect("Cities", list(CITIES), default=list(CITIES))
    st.plotly_chart(px.line(df[df.city.isin(chosen)], x="day", y=m, color="city", markers=True),
                    use_container_width=True)

with tab3:
    mix = df.groupby(["city", "risk"]).size().reset_index(name="days")
    st.plotly_chart(px.bar(mix, x="days", y="city", color="risk", orientation="h",
                           color_discrete_map=dict(zip(LEVELS, COLORS)),
                           category_orders={"risk": LEVELS, "city": list(CITIES)}), use_container_width=True)
    a, b = st.columns(2)
    a.plotly_chart(px.scatter(df, x="rh", y="t", color="risk", hover_data=["city", "day"],
                              color_discrete_map=dict(zip(LEVELS, COLORS)),
                              title="Temperature vs humidity"), use_container_width=True)
    cnt = df[df.level >= 2].groupby("day").size().reindex(days, fill_value=0).reset_index(name="cities")
    b.plotly_chart(px.bar(cnt, x="day", y="cities", title="Cities at high risk or worse"), use_container_width=True)

with tab4:
    st.markdown("""
**Heat index:** Rothfusz regression on temperature and humidity, with the standard dry and humid adjustments.

| Level | Heat index | Temperature override |
|---|---|---|
| Low | below 32 C | none |
| Caution | 32 to 40 C | at least Caution from 40 C |
| High | 41 to 51 C | at least High from 43 C |
| Extreme | 52 C and above | Extreme from 47 C |

Daily values use the hottest hour of each day. Thresholds are loosely based on IMD heatwave criteria and are not official.
""")