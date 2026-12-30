"""Snow Days dashboard. Run: streamlit run app.py"""
import json
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

CRASH, SNOW, MUTED, GRID = "#e76624", "#338ced", "#a5b3c2", "#263342"
PAGE, NO_DATA = "#0d131b", "#2b333c"
SNOW_RAMP = ["#1d2733", "#1757ac", "#338ced", "#9dc8f7", "#e6f1fd"]
CRASH_RAMP = ["#3a2114", "#a04519", "#e76624", "#f59b6c", "#fdd3bd"]
ROADS = {"Dry": "#5d6f82", "Wet": SNOW, "Snow or ice": CRASH, "Other or unknown": "#333f4c"}
RESULTS = Path(__file__).parent / "data" / "results.json"
PLAIN = {
    "Straight and Grade": "Straight hill", "Curve and Grade": "Curved hill",
    "Curve and Level": "Flat curve", "Straight and Level": "Flat straight road",
    "Straight at Hill Crest": "Straight hillcrest", "Curve at Hill Crest": "Curved hillcrest",
    "Dark-Road Lighted": "Dark, street lit", "Dark-Road Unlighted": "Dark, no street lights",
}


@st.cache_data
def load_results(modified):
    """`modified` is only a cache key: a new results.json is picked up without a restart."""
    return json.loads(RESULTS.read_text())


def pct(ratio):
    """1.83 -> '+83%'"""
    return f"{(ratio - 1) * 100:+.0f}%"


def interval(estimate):
    return f"{pct(estimate[1])} to {pct(estimate[2])}"


def show(fig, height, key, **layout):
    """Apply the shared chart style and draw the figure."""
    fig.update_layout(height=height, margin=dict(l=0, r=10, t=10, b=0), paper_bgcolor=PAGE, plot_bgcolor=PAGE,
                      font=dict(color=MUTED, size=13), dragmode=False, **layout)
    fig.update_xaxes(automargin=True)
    fig.update_yaxes(automargin=True)
    st.plotly_chart(fig, key=key, theme=None, config={"displayModeBar": False, "scrollZoom": False})


def table(rows, label):
    with st.expander(label):
        st.dataframe(pd.DataFrame(rows), hide_index=True)


def county_map(data, values, hover, ramp, low, high, title):
    """Filled county map. Counties missing from `values` are drawn gray."""
    fig = go.Figure()
    missing = [f for f in data["names"] if f not in values]
    fig.add_choropleth(geojson=data["geo"], locations=missing, z=[0] * len(missing), showscale=False,
                       colorscale=[[0, NO_DATA], [1, NO_DATA]], marker_line=dict(color=PAGE, width=1),
                       text=[f"<b>{data['names'][f]}</b><br>Not enough data" for f in missing], hoverinfo="text")
    fig.add_choropleth(geojson=data["geo"], locations=list(values), z=list(values.values()), zmin=low, zmax=high,
                       colorscale=ramp, marker_line=dict(color=PAGE, width=1),
                       text=[hover[f] for f in values], hoverinfo="text",
                       colorbar=dict(title=dict(text=title, side="right"), thickness=12, len=0.6, outlinewidth=0))
    fig.update_geos(visible=False, bgcolor=PAGE, projection_type="mercator",
                    lonaxis_range=[-79.9, -71.7], lataxis_range=[40.4, 45.1])
    return fig


def winters_section(data):
    st.header("Five winters of crashes on snow and ice")
    st.write("Each bar is one day, statewide. The data runs January 2021 to December 2024, "
             "so the first and last winters are partial.")
    days = pd.DataFrame({"date": pd.date_range("2021-01-01", "2024-12-31"), "crashes": data["calendar"]})
    days = days[days["date"].dt.month.isin([11, 12, 1, 2, 3, 4])]
    first_year = days["date"].dt.year - (days["date"].dt.month < 11)
    fig = go.Figure()
    top = days["crashes"].max() * 1.25
    for row, (year, winter) in enumerate(days.groupby(first_year)):
        # Put every winter on one shared Nov-Apr axis. 2023-24 has a leap day, so it is the template.
        position = [d.replace(year=2023 if d.month > 10 else 2024) for d in winter["date"]]
        axis = "y" if row == 0 else f"y{row + 1}"
        fig.add_bar(x=position, y=winter["crashes"], yaxis=axis, marker=dict(color=CRASH, line_width=0),
                    customdata=winter["date"].dt.strftime("%b %-d, %Y"),
                    hovertemplate="<b>%{y:,} crashes on snow or ice</b><br>%{customdata}<extra></extra>")
        fig.update_layout({axis.replace("y", "yaxis"): dict(
            domain=[1 - (row + 1) * 0.2 + 0.02, 1 - row * 0.2], range=[0, top], showticklabels=False,
            showgrid=False, zeroline=True, zerolinecolor="#48596b",
            title=dict(text=f"{year}–{year % 100 + 1}", font_size=13))})
        peak = winter.loc[winter["crashes"].idxmax()]
        fig.add_annotation(x=peak["date"].replace(year=2023 if peak["date"].month > 10 else 2024), y=peak["crashes"],
                           yref=axis, text=f"<b>{peak['date']:%b %-d}: {peak['crashes']:,}</b>",
                           showarrow=False, yshift=10, font_color="#eef3f8")
    show(fig, 460, "winters", showlegend=False, bargap=0.15,
         xaxis=dict(tickformat="%b", dtick="M1", anchor="y5", showgrid=False))
    worst = days.nlargest(20, "crashes")
    table({"Day": worst["date"].dt.strftime("%b %-d, %Y"), "Crashes on snow or ice": worst["crashes"]}, "20 worst days")


def storm_section(data):
    st.header("Replay a storm")
    st.write("Counties brighten as snow falls. Orange circles are crashes beyond what the model expects for that "
             "county and date without snow. Rain, wind or holiday traffic can add to them too.")
    left, right = st.columns([1, 2])
    storm = left.selectbox("Storm", data["storms"], format_func=lambda s: f"{pd.Timestamp(s['id']):%b %-d, %Y}"
                           + (" (Buffalo blizzard)" if s["picked"] else ""))
    frames = {f["date"]: f["c"] for f in storm["frames"]}
    date = right.select_slider("Day", list(frames), value=storm["id"], key=f"day-{storm['id']}",
                               format_func=lambda d: f"{pd.Timestamp(d):%a, %b %-d}")
    day = pd.DataFrame.from_dict(frames[date], orient="index", columns=["snow", "crashes", "expected"])
    day["extra"] = day["crashes"] - day["expected"]
    day["county"] = day.index.map(data["names"])

    chart, side = st.columns([2, 1])
    with chart:
        hover = {f: f"<b>{r.county}</b><br>{r.snow} in of snow<br>{r.crashes:.0f} crashes, {r.expected} expected without snow"
                 for f, r in day.iterrows()}
        fig = county_map(data, day["snow"].to_dict(), hover, SNOW_RAMP, 0, 10, "Inches of snow")
        more = day[day["extra"] >= 1]
        fig.add_scattergeo(lon=[data["centers"][f][0] for f in more.index], lat=[data["centers"][f][1] for f in more.index],
                           marker=dict(size=more["extra"], sizemode="area", sizeref=0.08, color=CRASH, opacity=0.85,
                                       line=dict(color=PAGE, width=1.5)),
                           text=[hover[f] for f in more.index], hoverinfo="text", showlegend=False)
        show(fig, 500, "storm-map")
    with side:
        st.metric("Extra crashes statewide", f"{day['extra'].sum():+,.0f}")
        st.caption(f"Compared with a snow-free {pd.Timestamp(date):%A} at this time of year")
        worst = day.nlargest(8, "extra")
        st.dataframe(pd.DataFrame({"County": worst["county"], "Snow (in)": worst["snow"],
                                   "Crashes": worst["crashes"], "Extra": worst["extra"].round()}), hide_index=True)
    if storm["picked"]:
        st.caption("This storm was added by hand because of the Buffalo blizzard. By Christmas Day, crashes had fallen "
                   "below normal. The others are the five largest by extra crashes over three days.")
    else:
        st.caption("One of the five largest storms by extra crashes over three days.")


def curve_section(data):
    st.header("Crashes peak at 3 to 6 inches")
    st.write("Change in a county's daily crashes compared with a day without snow, holding county, weekday, month and "
             "holidays constant. Bands show 95% confidence.")
    fig, rows = go.Figure(), {"Inches of snow": data["bins"], "County-days": data["bin_days"]}
    for name, curve, color, fill, side in (
            ("All crashes", data["curve"], CRASH, "rgba(231,102,36,0.15)", "top center"),
            ("Injury and fatal crashes", data["injury_curve"], SNOW, "rgba(51,140,237,0.15)", "bottom center")):
        mid, low, high = ([(v - 1) for v in col] for col in zip(*curve))
        fig.add_scatter(x=data["bins"], y=high, mode="lines", line_width=0, showlegend=False, hoverinfo="skip")
        fig.add_scatter(x=data["bins"], y=low, mode="lines", line_width=0, fill="tonexty", fillcolor=fill,
                        showlegend=False, hoverinfo="skip")
        fig.add_scatter(x=data["bins"], y=mid, name=name, mode="lines+markers+text", line=dict(color=color, width=2),
                        marker=dict(size=10, line=dict(color=PAGE, width=2)), textposition=side,
                        textfont=dict(color="#eef3f8", size=14),
                        text=[pct(c[0]) if b == "3–6" else "" for b, c in zip(data["bins"], curve)],
                        customdata=[interval(c) for c in curve],
                        hovertemplate="%{y:+.0%} (95%: %{customdata})")
        rows[name] = [pct(c[0]) for c in curve]
        rows[f"{name}, 95% interval"] = [interval(c) for c in curve]
    show(fig, 420, "curve", hovermode="x unified", hoverlabel_bgcolor="#04080d",
         legend=dict(orientation="h", y=1.08, x=0, traceorder="normal"),
         yaxis=dict(tickformat="+.0%", gridcolor=GRID, zerolinecolor="#48596b", dtick=0.5),
         xaxis=dict(title="Inches of snow that day", showgrid=False, type="category"))
    st.write("One likely reason for the plateau is that people stay home when a big storm is forecast. Crash reports "
             "can't confirm it, because they don't count the trips nobody took. Days with 10 or more inches are rare, "
             "so that end of the curve is the least certain.")
    table(rows, "Curve as a table")


def county_section(data):
    st.header("The same inch hits some counties harder")
    st.write("Change in crashes on days with at least 1 inch of snow. Gray counties have too little data, or an effect "
             "too uncertain to call.")
    ranked = sorted(data["county"].items(), key=lambda kv: -kv[1][0])
    clear = {f: (v[0] - 1) * 100 for f, v in ranked if v[1] > 1 or v[2] < 1}
    hover = {f: f"<b>{data['names'][f]}: {pct(v[0])}</b><br>95% interval {interval(v)}<br>{v[3]} snow days" for f, v in ranked}
    rows = pd.DataFrame([{"County": data["names"][f], "Change": pct(v[0]), "95% interval": interval(v),
                          "Snow days": v[3]} for f, v in ranked])
    chart, side = st.columns([2, 1])
    with chart:
        show(county_map(data, clear, hover, CRASH_RAMP, 0, 150, "% more crashes"), 500, "county-map")
    side.dataframe(rows, hide_index=True, height=480)


def hours_section(data):
    st.header("Mornings are the icy hours")
    st.write("Share of November to April crashes that happened on snowy, icy or slushy pavement, by hour.")
    hours = [f"{h % 12 or 12} {'am' if h < 12 else 'pm'}" for h in range(24)]
    share = [[icy / total for icy, total in row] for row in data["hours"].values()]
    fig = go.Figure(go.Heatmap(
        z=share, x=hours, y=list(data["hours"]), colorscale=CRASH_RAMP, xgap=2, ygap=2, customdata=list(data["hours"].values()),
        hovertemplate="<b>%{z:.0%} on snow or ice</b><br>%{y}, %{x}<br>%{customdata[0]:,} of %{customdata[1]:,} crashes<extra></extra>",
        colorbar=dict(tickformat=".0%", thickness=12, outlinewidth=0)))
    show(fig, 330, "hours", yaxis=dict(autorange="reversed"), xaxis=dict(tickvals=hours[::3]))
    table({"Hour": hours} | {d: [f"{v:.0%}" for v in r] for d, r in zip(data["hours"], share)}, "Hours as a table")


def rules_section(data):
    st.header("Hills and guide rails give ice away")
    st.write("Combinations of road, light and collision type, ranked by how much more often they occur on snow or ice "
             "than expected for the same counties and months. 1× means no difference.")
    rules = pd.DataFrame(data["rules"])
    rules["pattern"] = [" + ".join(PLAIN.get(i, i) for i in items).capitalize() for items in rules["items"]]
    shown = pd.concat([rules.head(10), rules.tail(4)])
    fig = go.Figure(go.Bar(
        x=shown["lift"], y=shown["pattern"], orientation="h", width=0.55, text=[f"<b>{v:.1f}×</b>" for v in shown["lift"]],
        textposition="outside", cliponaxis=False, textfont_color="#eef3f8", customdata=shown[["icy", "share"]],
        marker=dict(color=[CRASH if v > 1 else "#48596b" for v in shown["lift"]], cornerradius=4),
        hovertemplate="<b>%{x:.2f}× expected</b><br>%{y}<br>%{customdata[0]:,} crashes on snow or ice"
                      "<br>%{customdata[1]:.0%} of these crashes<extra></extra>"))
    fig.add_vline(x=1, line=dict(color=MUTED, width=1.5, dash="dash"), layer="below")
    show(fig, 500, "rules", yaxis=dict(autorange="reversed", automargin=True, ticksuffix="  "),
         xaxis=dict(range=[0, rules["lift"].max() * 1.25], showgrid=False, zeroline=False, tickvals=[1], ticktext=["1× expected"]))
    table({"Pattern": rules["pattern"], "Lift": rules["lift"], "On snow or ice": rules["icy"],
           "Share": rules["share"].map("{:.0%}".format)}, "All mined patterns")


def limits_section(data):
    st.header("Does the model hold up?")
    st.write("Trained on 2021 to 2023, then asked to predict statewide crashes for each winter day of 2024.")
    test = data["holdout"]
    before, after = test["calendar"], test["snow"]
    snowy, every = st.columns(2)
    snowy.metric("Error on snowy days", f"{after['mae_snow'] / before['mae_snow'] - 1:+.0%}")
    snowy.write(f"On the {test['snow_days']} days averaging an inch or more statewide, knowing the snowfall cut the "
                f"average miss from {before['mae_snow']:.0f} crashes to {after['mae_snow']:.0f}.")
    every.metric("Error on all winter days", f"{after['mae'] / before['mae'] - 1:+.0%}")
    every.write(f"Across all {test['days']} days, from {before['mae']:.0f} crashes to {after['mae']:.0f}. "
                f"A typical day has {test['mean']:.0f}.")
    missing = ", ".join(n for f, n in data["names"].items() if f not in data["county"])
    st.subheader("What this can't tell you")
    st.markdown(f"""
- These are reported crashes, not crash risk per mile. Traffic volume isn't in the model.
- Most gauges are read in the morning. Each reading is split between the two days it covers, which blurs storm timing.
  Midnight-to-midnight stations alone give the same shape: {pct(data['midnight_curve'][3][0])} at 3 to 6 inches.
- Snowfall is averaged across each county's gauges, so a narrow lake-effect band can be understated.
- {missing} had fewer than 10 usable snow days, so they have no county estimate.
- About 5% of reports list the road surface as unknown. They count in the snowfall model, but not in the hourly or pattern charts.

**Sources:** [NYS DMV crash reports](https://data.ny.gov/d/e8ky-4vqe) and [NOAA ACIS snowfall](https://www.rcc-acis.org/).
This is an independent project, not a state publication.""")


def next_day_section(data):
    st.header("The day after a big storm is quieter")
    st.write("Change in crashes by how much snow fell the day before, after accounting for any snow falling today. "
             "Lines show 95% confidence.")
    curve = data["next_day"][1:]
    mid = [c[0] - 1 for c in curve]
    fig = go.Figure(go.Scatter(
        x=data["bins"][1:], y=mid, mode="markers+text", marker=dict(size=12, color=CRASH),
        text=[f"  {pct(c[0])}" for c in curve], textposition="middle right", textfont=dict(color="#eef3f8", size=14),
        customdata=[interval(c) for c in curve], hovertemplate="%{y:+.0%} (95%: %{customdata})<extra></extra>",
        error_y=dict(array=[c[2] - c[0] for c in curve], arrayminus=[c[0] - c[1] for c in curve],
                     color=CRASH, thickness=2, width=0)))
    show(fig, 360, "next-day", showlegend=False,
         yaxis=dict(tickformat="+.0%", gridcolor=GRID, zerolinecolor="#8494a5", dtick=0.1),
         xaxis=dict(title="Inches of snow the day before", showgrid=False, type="category", range=[-0.4, 4.9]))
    table({"Inches the day before": data["bins"][1:], "Change": [pct(c[0]) for c in curve],
           "95% interval": [interval(c) for c in curve]}, "Day after as a table")


def explore_tab(data):
    df = pd.DataFrame(data["explore"])
    names = dict(sorted(data["names"].items(), key=lambda kv: kv[1]))
    place = st.selectbox("County", [None, *names], format_func=lambda f: names.get(f, "All of New York"))
    if place:
        df = df[df["fips"] == place]
    where = names.get(place, "New York")

    by_road = df.groupby("road")[["n", "injury", "fatal"]].sum().reindex(ROADS, fill_value=0)
    total = by_road.sum()
    for column, (label, value) in zip(st.columns(4), {
            "Crashes, 2021 to 2024": f"{total['n']:,}", "With an injury or death": f"{total['injury'] / total['n']:.0%}",
            "Fatal crashes": f"{total['fatal']:,}",
            "On snow or ice": f"{by_road.loc['Snow or ice', 'n'] / total['n']:.1%}"}.items()):
        column.metric(label, value)
    if not place:
        st.caption(f"Leaves out {data['totals']['all'] - total['n']} reports that list no county.")

    st.header(f"{where}: crashes by month")
    st.write("Bar height is the number of crashes. Colors show the road surface. Click a surface in the legend to hide it.")
    months = df.pivot_table(index="month", columns="road", values="n", aggfunc="sum", fill_value=0)
    months = months.reindex(index=sorted(set(data["explore"]["month"])), columns=list(ROADS), fill_value=0)
    fig = go.Figure()
    for road, color in ROADS.items():
        fig.add_bar(x=pd.to_datetime(months.index), y=months[road], name=road,
                    marker=dict(color=color, line=dict(color=PAGE, width=1)), hovertemplate="%{y:,}")
    show(fig, 420, "months", barmode="stack", bargap=0.2, hovermode="x unified", hoverlabel_bgcolor="#04080d",
         legend=dict(orientation="h", y=1.1, x=0, traceorder="normal"),
         yaxis=dict(gridcolor=GRID, tickformat=","), xaxis=dict(showgrid=False, hoverformat="%B %Y"))
    table(months.reset_index().rename(columns={"month": "Month"}), "Months as a table")

    st.header(f"{where}: how often crashes hurt someone")
    st.write("Share of crashes on each surface with an injury or death. Surfaces with fewer than 100 crashes are left out.")
    enough = by_road.drop("Other or unknown").query("n >= 100")
    share = enough["injury"] / enough["n"]
    fig = go.Figure(go.Bar(
        x=share, y=enough.index, orientation="h", width=0.5, marker=dict(color=[ROADS[r] for r in enough.index], cornerradius=4),
        text=[f"<b>{v:.0%}</b>" for v in share], textposition="outside", cliponaxis=False, textfont_color="#eef3f8",
        customdata=enough, hovertemplate="<b>%{x:.1%}</b><br>%{customdata[1]:,} of %{customdata[0]:,} crashes"
                                         "<br>%{customdata[2]:,} fatal<extra></extra>"))
    show(fig, 220, "severity", yaxis=dict(autorange="reversed", ticksuffix="  "),
         xaxis=dict(tickformat=".0%", gridcolor=GRID, zeroline=False, range=[0, share.max() * 1.2]))


def predictions_section(data):
    st.header("Predicted against actual, 2024")
    st.write("Each dot is one winter day the model had never seen. On the dashed line, the prediction was exactly right. "
             "Dots above it had more crashes than predicted.")
    df = pd.DataFrame(data["holdout_daily"])
    snowy = df["snow"] >= 1
    fig = go.Figure()
    for name, part, color in (("Under 1 inch statewide", df[~snowy], "#5d6f82"), ("1 inch or more", df[snowy], CRASH)):
        fig.add_scatter(x=part["predicted"], y=part["actual"], name=name, mode="markers",
                        marker=dict(size=11, color=color, line=dict(color=PAGE, width=1.5)),
                        customdata=list(zip(pd.to_datetime(part["date"]).dt.strftime("%a, %b %-d"), part["snow"])),
                        hovertemplate="<b>%{customdata[0]}</b><br>%{y:,} crashes, %{x:,.0f} predicted"
                                      "<br>%{customdata[1]:.1f} in of snow on average<extra></extra>")
    ends = [df[["actual", "predicted"]].min().min() * 0.95, df[["actual", "predicted"]].max().max() * 1.03]
    fig.add_shape(type="line", x0=ends[0], y0=ends[0], x1=ends[1], y1=ends[1], layer="below",
                  line=dict(color=MUTED, width=1.5, dash="dash"))
    show(fig, 520, "predictions", legend=dict(orientation="h", y=1.06, x=0),
         xaxis=dict(title="Predicted crashes", range=ends, gridcolor=GRID, tickformat=",", zeroline=False),
         yaxis=dict(title="Actual crashes", range=ends, gridcolor=GRID, tickformat=",", zeroline=False))
    miss = (df["actual"] - df["predicted"]).round()
    worst = df.assign(miss=miss).loc[miss.abs().nlargest(10).index]
    table({"Day": worst["date"], "Actual": worst["actual"], "Predicted": worst["predicted"].round(),
           "Miss": worst["miss"], "Snow (in)": worst["snow"]}, "10 biggest misses")


def main():
    st.set_page_config(page_title="Snow Days: winter crashes on New York roads", page_icon="❄️", layout="wide")
    data = load_results(RESULTS.stat().st_mtime)
    st.title("The ordinary snow day does the damage")
    st.write("New York roads see the sharpest jump in crashes at 3 to 6 inches of snow. Bigger storms show no further rise, "
             "and past 6 inches there is no clear increase in injury crashes. Here are "
             f"{data['totals']['all']:,} crash reports, 2021 to 2024, matched to daily snowfall.")
    story, explore, model = st.tabs(["The story", "Explore a county", "Check the model"])
    with story:
        for section in (winters_section, storm_section, curve_section, next_day_section, county_section,
                        hours_section, rules_section):
            section(data)
    with explore:
        explore_tab(data)
    with model:
        limits_section(data)
        predictions_section(data)


main()
