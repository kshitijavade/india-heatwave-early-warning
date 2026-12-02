"""Validate the heat risk logic against IMD-style heatwave days (2019-2024, Mar-Jun).

Ground truth: IMD station criteria applied to ERA5 data from Open-Meteo.
  Plains:  (Tmax >= 40 and departure >= 4.5) or Tmax >= 45
  Coastal: (Tmax >= 37 and departure >= 4.5)
Departure = Tmax minus the 1991-2020 normal for that calendar day.
Run:  python validate.py
"""
import numpy as np
import pandas as pd
import requests

ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
# name: (lat, lon, coastal?)
CITIES = {
    "Nagpur": (21.1458, 79.0882, False), "Delhi": (28.6139, 77.2090, False),
    "Jaipur": (26.9124, 75.7873, False), "Ahmedabad": (23.0225, 72.5714, False),
    "Hyderabad": (17.3850, 78.4867, False), "Kolkata": (22.5726, 88.3639, False),
    "Chennai": (13.0827, 80.2707, True), "Mumbai": (19.0760, 72.8777, True),
}


# Copied from app.py so this script runs without Streamlit.
def heat_index_c(tc, rh):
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


def fetch(lat, lon, start, end, kind, variables):
    r = requests.get(ARCHIVE, timeout=120, params={
        "latitude": lat, "longitude": lon, "start_date": start, "end_date": end,
        kind: variables, "timezone": "Asia/Kolkata"})
    r.raise_for_status()
    return pd.DataFrame(r.json()[kind])


def normals(lat, lon):
    d = fetch(lat, lon, "1991-01-01", "2020-12-31", "daily", "temperature_2m_max")
    d["doy"] = pd.to_datetime(d["time"]).dt.dayofyear.clip(upper=365)
    n = d.groupby("doy")["temperature_2m_max"].mean()
    wrap = pd.concat([n.iloc[-15:], n, n.iloc[:15]]).rolling(15, center=True).mean()
    return wrap.iloc[15:-15]  # smoothed, index = day of year 1..365


def city_days(name, lat, lon, coastal):
    n = normals(lat, lon)
    h = fetch(lat, lon, "2019-01-01", "2024-12-31", "hourly", "temperature_2m,relative_humidity_2m")
    h["time"] = pd.to_datetime(h["time"])
    h["hi"] = heat_index_c(h["temperature_2m"], h["relative_humidity_2m"])
    h["date"] = h["time"].dt.normalize()
    g = h.groupby("date")
    d = pd.DataFrame({"t": g["temperature_2m"].max(), "hi": g["hi"].max(),
                      "rh": h.loc[g["temperature_2m"].idxmax(), "relative_humidity_2m"].values})
    d = d[d.index.month.isin([3, 4, 5, 6])].copy()
    doy = np.minimum(d.index.dayofyear.to_numpy(), 365)
    d["dep"] = d["t"] - n.reindex(doy).to_numpy()
    truth = (d["t"] >= (37 if coastal else 40)) & (d["dep"] >= 4.5)
    if not coastal:
        truth |= d["t"] >= 45
    d["truth"] = truth
    d["ours"] = risk_level(d["t"].values, d["hi"].values) >= 2   # High or Extreme
    d["temp_only"] = d["t"] >= 40                                # simple baseline
    d["city"] = name
    return d


def scores(df, col):
    tp = int((df[col] & df["truth"]).sum())
    fp = int((df[col] & ~df["truth"]).sum())
    fn = int((~df[col] & df["truth"]).sum())
    p = tp / (tp + fp) if tp + fp else float("nan")
    r = tp / (tp + fn) if tp + fn else float("nan")
    f = 2 * p * r / (p + r) if p + r else float("nan")
    return dict(truth_days=tp + fn, flagged=tp + fp, tp=tp, fp=fp, fn=fn,
                precision=round(p, 2), recall=round(r, 2), f1=round(f, 2))


if __name__ == "__main__":
    all_days = pd.concat([city_days(c, *v) for c, v in CITIES.items()])
    rows = []
    for method in ["ours", "temp_only"]:
        for city, sub in list(all_days.groupby("city")) + [("ALL", all_days)]:
            rows.append({"method": method, "city": city, **scores(sub, method)})
    out = pd.DataFrame(rows)
    out.to_csv("validation_results.csv", index=False)
    print(out.to_string(index=False))
    print("\nSaved validation_results.csv")
