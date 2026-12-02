# India Heatwave Early Warning Dashboard

An interactive dashboard that turns live weather forecasts into a 7-day heat risk outlook for eight Indian cities, with plain-language advisories.

> **Built with AI assistance (Claude).** I scoped the project, ran and debugged the code, validated it against IMD criteria, and deployed it.

**Live app:** [https://india-heatwave-early-warning-375pfgx36xigmphkzwsnaa.streamlit.app/]

![Overview, normal conditions](screenshots/overview.png)
![Overview with +5 °C scenario](screenshots/scenario.png)

## Why this project

Air temperature alone understates heat danger. Humid heat (Kolkata, Mumbai) feels far worse than the thermometer says, while very dry heat (Delhi, Jaipur) is dangerous at temperatures the heat index underrates. This dashboard combines both signals into one risk level per city per day, so a resident or local official can see at a glance where a warning is needed.

## Features

- **Live data:** hourly forecasts from the Open-Meteo API, refreshed every 30 minutes.
- **Risk grid:** 8 cities by 7 days, colour-coded Low, Caution, High or Extreme.
- **What-if sliders:** add up to +5 °C or shift humidity to see how warnings change.
- **Compare cities:** multi-line charts for heat index, max temperature or humidity.
- **Risk mix:** stacked bars, a temperature-vs-humidity scatter and a daily count of cities at high risk.
- **Advisories:** rule-based guidance for each city and day, with an optional AI rewrite.

## Method

1. For each hour, compute the **heat index** with the Rothfusz regression (plus the standard dry and humid adjustments).
2. For each day, take the hottest hour's temperature and heat index.
3. Assign a risk level:

| Level | Heat index | Temperature override |
|---|---|---|
| Low | below 32 °C | none |
| Caution | 32 to 40 °C | at least Caution from 40 °C |
| High | 41 to 51 °C | at least High from 43 °C |
| Extreme | 52 °C and above | Extreme from 47 °C |

The temperature override exists because in very dry air the heat index understates danger.

## Validation

`validate.py` tests the risk logic against IMD-style heatwave days on historical data (2019 to 2024, March to June, ERA5 via Open-Meteo). Ground truth follows IMD station criteria: for plains, Tmax of at least 40 °C with a departure of at least 4.5 °C from the 1991 to 2020 normal, or Tmax of at least 45 °C. For coastal stations, Tmax of at least 37 °C with the same departure.

Overall results across 8 cities (5,856 city-days, of which 143 were IMD-style heatwave days):

| Method | Days flagged | Precision | Recall | F1 |
|---|---|---|---|---|
| This system (High or Extreme) | 1,376 | 0.08 | 0.73 | 0.14 |
| Temperature-only baseline (Tmax ≥ 40 °C) | 964 | 0.13 | 0.91 | 0.23 |

Full per-city results are produced by running the script (`validation_results.csv`).

### What the results show

- **Both rules over-alert.** IMD-style heatwave days were about 2% of city-days, but this system flagged about 23% of them as High or Extreme. The simple baseline flagged about 16%.
- **The cause is a definition mismatch.** IMD's rule is anomaly-based: it needs Tmax at least 4.5 °C above the local normal. This system uses absolute thresholds, so in cities that are normally very hot in April to June it flags ordinary hot days. The temperature-only baseline does better overall for the same reason.
- **Humidity awareness helps on the coast.** In Mumbai, this system caught 43% of heatwave days against 7% for the baseline. The baseline is at a structural disadvantage there, because it uses 40 °C while IMD's coastal threshold is 37 °C.
- **Small samples.** Chennai had only 3 heatwave days and Hyderabad had none, so their scores are not meaningful.
- **Conclusion.** The risk score works as a heat-stress indicator, but it needs a departure-from-normal feature to match IMD's heatwave definition and to reduce false alarms. This is the first item under next steps.

## Limitations

- Ground truth comes from ERA5 reanalysis, not weather stations, and tends to read cooler than a station.
- IMD's rule uses temperature only, so this measures agreement with IMD's definition, not prediction of heat illness.
- IMD declares a heatwave for a sub-division only when at least two stations meet the criteria for two consecutive days. This project tests single city-days.
- Risk thresholds are simplified and not an official warning system.

## Run locally

```
pip install -r requirements.txt
python -m streamlit run app.py
python validate.py
```

To enable the optional AI advisory, add `ANTHROPIC_API_KEY` to `.streamlit/secrets.toml`. Never commit this file.

## Tech stack

Python, Streamlit, pandas, NumPy, Plotly, Open-Meteo API.

## Next steps

- Add a departure-from-normal feature (using 1991 to 2020 climatology) to cut false alarms and align with IMD's heatwave definition, then re-run the validation.
- Add more cities and district-level forecasts.
- Include night-time temperature (warm nights) in the risk score.
- Validate against station observations and health outcomes.
- Send automated alerts when a city reaches High risk.
