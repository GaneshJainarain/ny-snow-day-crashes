# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "statsmodels>=0.14"]
# ///
"""Model winter-weather crashes and write data/results.json. Run: uv run analyze.py"""
import json
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from pandas.tseries.holiday import USFederalHolidayCalendar

HERE = Path(__file__).parent
RAW = HERE / "data" / "raw"
ICY = ["Snow/Ice", "Slush"]
DAYS = pd.date_range("2021-01-01", "2024-12-31")
WINTER_MONTHS = [11, 12, 1, 2, 3, 4]
BINS = [-1, 0.099, 1, 3, 6, 10, 999]
LABELS = ["none", "0.1–1", "1–3", "3–6", "6–10", "10+"]


def load(name):
    df = pd.concat(pd.DataFrame(json.loads(p.read_text())) for p in sorted(RAW.glob(f"{name}_*.json")))
    df["n"] = df["n"].astype(int)
    return df.rename(columns={"road_surface_conditions": "surface"}).reset_index(drop=True)


def split_reading(inches, hour):
    """Divide a 24h gauge total between (yesterday, today) by hours of the window in each."""
    today = inches * hour / 24
    return inches - today, today


def county_snow(midnight_only=False):
    """Mean daily snowfall (inches) per county, aligned to calendar days."""
    totals = {}
    for s in json.loads((RAW / "snow.json").read_text())["data"]:
        fips = s["meta"].get("county")
        # WBAN stations (id type 1) report midnight to midnight and carry no hour.
        airport = any(x.endswith(" 1") for x in s["meta"]["sids"])
        if not fips:
            continue
        vals = np.full((2, len(DAYS) + 1), np.nan)  # [portion for yesterday, portion for today]
        for i, ((v, hour),) in enumerate(s["data"]):
            hour = 24 if airport and hour <= 0 else hour
            if hour <= 0 or (midnight_only and hour != 24):
                continue  # unknown reading time cannot be placed on a day
            try:
                inches = 0.05 if v == "T" else float(v)
            except ValueError:
                continue  # M missing, S/A multi-day accumulation
            vals[0, i], vals[1, i] = split_reading(inches, hour)
            if hour == 24:
                vals[0, i] = np.nan  # nothing belongs to yesterday
        midnight = np.isnan(vals[0]) & ~np.isnan(vals[1])
        day = np.where(midnight[:-1], vals[1, :-1], vals[1, :-1] + vals[0, 1:])
        totals.setdefault(fips, []).append(day)
    out = {}
    for fips, rows in totals.items():
        a = np.array(rows)
        n = (~np.isnan(a)).sum(0)
        out[fips] = np.where(n > 0, np.nansum(a, 0) / np.maximum(n, 1), np.nan)
    return pd.DataFrame(out, index=DAYS).rename_axis(index="date", columns="fips").stack().rename("snow")


def design(df, snow=True, year_month=True):
    parts = [pd.get_dummies(df["fips"], prefix="c"), pd.get_dummies(df["dow"], prefix="d", drop_first=True),
             pd.get_dummies(df["ym" if year_month else "month"], prefix="m", drop_first=True),
             df[["holiday", "xmas"]]]
    if snow:
        parts += [pd.get_dummies(df["bin"], prefix="s").drop(columns="s_none"),
                  pd.get_dummies(df["prev_bin"], prefix="p").drop(columns="p_none")]
    return pd.concat(parts, axis=1).astype(float)


def fit(y, X, dates):
    # Clustered by date: one storm hits many counties, so their errors are not independent.
    return sm.GLM(y, X, family=sm.families.Poisson()).fit(
        cov_type="cluster", cov_kwds={"groups": pd.factorize(dates)[0]})


def effect(m, term):
    b, se = m.params[term], m.bse[term]
    return [round(float(np.exp(b + z * se)), 3) for z in (0, -1.96, 1.96)]


def snow_curve(m, prefix="s"):
    return [[1, 1, 1]] + [effect(m, f"{prefix}_{b}") for b in LABELS[1:]]


def panel(daily, geo, snow):
    """One row per county per winter day, including days with zero crashes."""
    idx = pd.MultiIndex.from_product([DAYS, geo.values()], names=["date", "fips"])
    df = pd.DataFrame(index=idx)
    by = ["date", "fips"]
    df["crashes"] = daily.groupby(by)["n"].sum()
    df["injury"] = daily[daily["accident_descriptor"] != "Property Damage Accident"].groupby(by)["n"].sum()
    df["icy"] = daily[daily["surface"].isin(ICY)].groupby(by)["n"].sum()
    df = df.fillna(0)
    df["snow"] = snow
    df["prev"] = df.groupby("fips")["snow"].shift(1)
    df = df.reset_index()
    df["dow"], df["month"] = df["date"].dt.day_of_week, df["date"].dt.month
    df["ym"] = df["date"].dt.strftime("%Y%m")
    df["holiday"] = df["date"].isin(USFederalHolidayCalendar().holidays(DAYS[0], DAYS[-1]))
    df["xmas"] = (df["month"] == 12) & df["date"].dt.day.between(23, 26)
    for col, out in (("snow", "bin"), ("prev", "prev_bin")):
        df[out] = pd.cut(df[col], BINS, labels=LABELS)
    return df[df["month"].isin(WINTER_MONTHS)].dropna(subset=["snow", "prev"]).reset_index(drop=True)


def holdout(df):
    """Train on 2021-23, predict 2024, with and without snowfall."""
    train, test = df["date"].dt.year < 2024, df["date"].dt.year == 2024
    out = {}
    for name, use in (("calendar", False), ("snow", True)):
        X = design(df, snow=use, year_month=False)
        m = sm.GLM(df.loc[train, "crashes"], X[train], family=sm.families.Poisson()).fit()
        t = df[test].assign(pred=m.predict(X[test])).groupby("date").agg(
            y=("crashes", "sum"), p=("pred", "sum"), snow=("snow", "mean"))
        err = (t["y"] - t["p"]).abs()
        daily = {"date": [f"{d:%Y-%m-%d}" for d in t.index], "actual": t["y"].astype(int).tolist(),
                 "predicted": t["p"].round(1).tolist(), "snow": t["snow"].round(2).tolist()}
        out[name] = {"mae": round(err.mean(), 1), "mae_snow": round(err[t["snow"] >= 1].mean(), 1)}
        out["days"], out["snow_days"] = len(t), int((t["snow"] >= 1).sum())
        out["mean"] = round(t["y"].mean(), 1)
    return out, daily  # the last model fitted is the one with snowfall


def explore(daily):
    """Counts for the county explorer: by month and by severity, for each road surface."""
    df = daily.dropna(subset=["fips"]).copy()
    df["road"] = df["surface"].map({"Dry": "Dry", "Wet": "Wet"} | dict.fromkeys(ICY, "Snow or ice")).fillna("Other or unknown")
    df["month"] = df["date"].dt.strftime("%Y-%m")
    df["injury"] = df["n"].where(df["accident_descriptor"] != "Property Damage Accident", 0)
    df["fatal"] = df["n"].where(df["accident_descriptor"] == "Fatal Accident", 0)
    return (df.groupby(["fips", "month", "road"])[["n", "injury", "fatal"]].sum()
            .reset_index().to_dict("list"))


def storms(df, model, X):
    """Worst multi-day events by crashes above the model's no-snow expectation."""
    calm = X.copy()
    calm[[c for c in X if c.startswith(("s_", "p_"))]] = 0
    df = df.assign(expected=model.predict(calm))
    df["excess"] = df["crashes"] - df["expected"]
    state = df.groupby("date").agg(excess=("excess", "sum"), snow=("snow", "mean"))
    score = state["excess"].where(state["snow"] >= 0.5, 0).rolling(3, center=True).sum().dropna()
    mids = []
    for d in score.sort_values(ascending=False).index:
        if all(abs((d - m).days) > 5 for m in mids):
            mids.append(d)
        if len(mids) == 5:
            break
    blizzard = pd.Timestamp("2022-12-24")  # Buffalo blizzard: chosen by hand, labelled so on the page
    if all(abs((blizzard - m).days) > 5 for m in mids):
        mids.append(blizzard)
    out = []
    for mid in sorted(mids):
        frames = []
        for d in pd.date_range(mid - pd.Timedelta(days=2), mid + pd.Timedelta(days=2)):
            g = df[df["date"] == d]
            if len(g):
                frames.append({"date": f"{d:%Y-%m-%d}", "c": {
                    r.fips: [round(r.snow, 1), int(r.crashes), round(r.expected, 1)] for r in g.itertuples()}})
        out.append({"id": f"{mid:%Y-%m-%d}", "picked": mid == blizzard, "frames": frames})
    return out


def county_effects(df):
    base = design(df).drop(columns=[f"s_{b}" for b in LABELS[1:]])
    hit = (df["snow"] >= 1).astype(float)
    inter = pd.get_dummies(df["fips"], prefix="x").astype(float).mul(hit, axis=0)
    light = df["bin"].eq("0.1–1").astype(float).rename("light")
    m = fit(df["crashes"], pd.concat([base, light, inter], axis=1), df["date"])
    days = hit.groupby(df["fips"]).sum()
    return {f: effect(m, f"x_{f}") + [int(days[f])] for f in df["fips"].unique() if days[f] >= 10}


EVENTS = {"Other Motor Vehicle, Collision With": "Hit another vehicle", "Deer": "Hit a deer",
          "Guide Rail - Not At End, Collision With Fixed Object": "Hit a guide rail",
          "Guide Rail - End, Collision With Fixed Object": "Hit a guide rail",
          "Earth Embankment/Rock Cut/Ditch, Collision With Fixed Object": "Hit an embankment or ditch",
          "Light Support/Utility Pole, Collision With Fixed Object": "Hit a utility pole",
          "Tree, Collision With Fixed Object": "Hit a tree", "Pedestrian, Collision With": "Hit a pedestrian",
          "Overturned, Non-Collision": "Overturned",
          "Ran Off Roadway Only, Non-Collision": "Ran off the road"}


def mine(df, min_support=300):
    """Association rules for '-> snowy or icy road', lift adjusted for county and month."""
    df = df[df["surface"] != "Unknown"].copy()
    df["event"] = df["event_descriptor"].map(EVENTS)
    df["icy"] = df["n"].where(df["surface"].isin(ICY), 0)
    g = df.groupby(["county_name", "month"])
    df["exp"] = df["n"] * g["icy"].transform("sum") / g["n"].transform("sum")
    cols = {"road_descriptor": "road", "lighting_conditions": "light", "event": "event"}
    rules = {}
    for k in (1, 2, 3):
        for keys in combinations(cols, k):
            d = df[~df[list(keys)].isin(["Unknown"]).any(axis=1)].dropna(subset=list(keys))
            for vals, r in d.groupby(list(keys))[["n", "icy", "exp"]].sum().iterrows():
                vals = vals if isinstance(vals, tuple) else (vals,)
                if r["icy"] < min_support:
                    continue
                lift = r["icy"] / r["exp"]
                key = frozenset(zip(keys, vals))
                # Keep a longer rule only if it beats every simpler rule inside it by 10%.
                if all(lift > 1.1 * v["lift"] for s, v in rules.items() if s < key):
                    rules[key] = {"items": list(vals), "lift": round(lift, 2), "icy": int(r["icy"]),
                                  "share": round(r["icy"] / r["n"], 3)}
    return sorted(rules.values(), key=lambda r: -r["lift"])


def centers(geo_json):
    """Area centroid (lon, lat) of each county's largest polygon, for placing map circles."""
    out = {}
    for f in geo_json["features"]:
        g = f["geometry"]
        rings = [g["coordinates"][0]] if g["type"] == "Polygon" else [p[0] for p in g["coordinates"]]
        x, y = np.array(max(rings, key=len)).T
        cross = x[:-1] * y[1:] - x[1:] * y[:-1]
        out[f["id"]] = [round(float(((v[:-1] + v[1:]) * cross).sum() / (3 * cross.sum())), 4) for v in (x, y)]
    return out


def main():
    assert np.allclose(split_reading(24, 7), (17, 7)) and split_reading(5, 24) == (0, 5)
    geo_json = json.loads((RAW / "counties.json").read_text())
    geo = {f["properties"]["NAME"].upper(): f["id"] for f in geo_json["features"]}
    daily = load("daily")
    daily["date"] = pd.to_datetime(daily["date"])
    daily["fips"] = daily["county_name"].map(geo)
    unmapped = daily.loc[daily["fips"].isna(), "n"].sum()
    assert unmapped < 50, f"{unmapped} crashes have no county"

    df = panel(daily, geo, county_snow())
    X = design(df)
    crash_m, injury_m = fit(df["crashes"], X, df["date"]), fit(df["injury"], X, df["date"])
    mid = panel(daily, geo, county_snow(midnight_only=True))
    mid_m = fit(mid["crashes"], design(mid), mid["date"])

    icy = daily[daily["surface"].isin(ICY)]
    hourly = load("hourly")
    hourly = hourly[hourly["surface"] != "Unknown"]
    hourly["hour"] = hourly["time"].str.split(":").str[0].astype(int)
    hourly["icy"] = hourly["n"].where(hourly["surface"].isin(ICY), 0)
    h = hourly.groupby(["day_of_week", "hour"])[["n", "icy"]].sum()

    test, test_daily = holdout(df)
    out = {
        "totals": {"all": int(daily["n"].sum()), "icy": int(icy["n"].sum()),
                   "icy_injury": int(icy.loc[icy["accident_descriptor"] != "Property Damage Accident", "n"].sum()),
                   "icy_fatal": int(icy.loc[icy["accident_descriptor"] == "Fatal Accident", "n"].sum()),
                   "county_days": len(df), "counties": df["fips"].nunique()},
        "calendar": icy.groupby("date")["n"].sum().reindex(DAYS, fill_value=0).tolist(),
        "bins": LABELS, "bin_days": df["bin"].value_counts().reindex(LABELS).tolist(),
        "curve": snow_curve(crash_m), "injury_curve": snow_curve(injury_m), "next_day": snow_curve(crash_m, "p"),
        "midnight_curve": snow_curve(mid_m), "holdout": test,
        "holdout_daily": test_daily, "explore": explore(daily),
        "storms": storms(df, crash_m, X), "county": county_effects(df),
        "hours": {d: [[int(h.loc[(d, i), "icy"]), int(h.loc[(d, i), "n"])] for i in range(24)]
                  for d in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")},
        "rules": mine(load("mining")), "centers": centers(geo_json),
        "names": {f["id"]: f["properties"]["NAME"] for f in geo_json["features"]}, "geo": geo_json,
    }
    (HERE / "data" / "results.json").write_text(json.dumps(out, ensure_ascii=False))
    return out


if __name__ == "__main__":
    o = main()
    for k in ("totals", "bins", "bin_days", "curve", "injury_curve", "next_day", "midnight_curve", "holdout"):
        print(k, o[k])
    for s in o["storms"]:
        print(s["id"], s["picked"], [(f["date"][5:], round(sum(v[1] - v[2] for v in f["c"].values())),
              round(sum(v[0] for v in f["c"].values()) / len(f["c"]), 1)) for f in s["frames"]])
    names = o["names"]
    ce = sorted(((v, names[f]) for f, v in o["county"].items()), reverse=True)
    print(len(ce), ce[:8], ce[-8:], "missing", set(names.values()) - {n for _, n in ce})
    print(len(o["rules"]), *o["rules"][:10], "...", *o["rules"][-6:], sep="\n")
