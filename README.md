# Snow Days: how snowfall changes crashes on New York roads

[![Test dashboard](https://github.com/GaneshJainarain/ny-snow-day-crashes/actions/workflows/test.yml/badge.svg)](https://github.com/GaneshJainarain/ny-snow-day-crashes/actions/workflows/test.yml)

**Crashes peak on ordinary snow days, not in the biggest storms.** This project matches 1,525,123 New York crash reports (2021 to 2024) to daily snowfall, models the effect, and presents it in an interactive dashboard. It is written in Python and SQL.

[![Walkthrough of the dashboard](docs/walkthrough.gif)](docs/walkthrough.mp4)

*An 83-second captioned walkthrough with no sound. [Watch the sharper MP4 version](docs/walkthrough.mp4), which you can pause.*

## Key findings

| Finding | Number |
|---|---|
| Crashes on days with 3 to 6 inches of snow, compared with no snow | **+83%** (95% interval: +64% to +105%) |
| Injury and fatal crashes on the same days | **+41%** (+26% to +57%) |
| Crashes the day after 10 or more inches | **−26%** (−40% to −9%) |
| Crashes that hurt someone, snow or ice against dry road | **16%** against **30%** |
| Drop in prediction error on snowy 2024 days once the model knows the snowfall | **35%** |

## Contents

- [Run it](#run-it)
- [The visuals](#the-visuals)
- [How it works](#how-it-works)
- [SQL and the data lake](#sql-and-the-data-lake)
- [Limits](#limits)
- [Sources](#sources)

## Run it

You need [uv](https://docs.astral.sh/uv/). The results are included, so the dashboard starts without downloading any data.

```bash
uv run --with-requirements requirements.txt streamlit run app.py
```

To rebuild everything from the public sources (about 100 MB of downloads):

```bash
python3 fetch.py        # download crash counts, snowfall and county shapes
uv run analyze.py       # fit the models and write data/results.json
uv run lake.py          # build the data lake and run the SQL queries
```

To test the dashboard against every storm and county:

```bash
uv run --with-requirements requirements.txt test_app.py
```

## The visuals

The dashboard has three tabs: **The story**, **Explore a county** and **Check the model**. Hovering over any mark shows its exact numbers, and nearly every chart has a table version.

### The story

#### 1. Five winters of crashes on snow and ice

![Daily crashes on snow or ice, one row per winter](docs/images/winters.png)

- **How to read it:** each bar is one day, statewide. Each row is a winter, November to April, on the same scale.
- **What it shows:** crashes on snow and ice come in short bursts. The worst day, January 16, 2024, had 1,342.
- **Note:** the data runs January 2021 to December 2024, so the first and last winters are partial.

#### 2. Replay a storm

![Map of snowfall and extra crashes on March 12, 2022](docs/images/storm-map.png)

- **How to read it:** brighter blue means more snow. Orange circles are crashes beyond what the model expects for that county and date without snow.
- **What it shows:** on March 12, 2022, New York had about 715 more crashes than a snow-free Saturday at that time of year.
- **Interactive:** choose from six storms and drag through five days of each. Five are the largest by extra crashes. The sixth, the December 2022 Buffalo blizzard, was added by hand, and by Christmas Day crashes had fallen below normal.

#### 3. Crashes peak at 3 to 6 inches

![Change in crashes by inches of snow, with confidence bands](docs/images/snow-curve.png)

- **How to read it:** each point compares a snowy day with a snow-free one, holding county, weekday, month and holidays constant. Bands are 95% confidence intervals.
- **What it shows:** crashes rise to a peak of 83% at 3 to 6 inches, and bigger storms show no further rise. Past 6 inches, there is no clear increase in injury crashes.
- **Possible reason:** people may stay home when a big storm is forecast. Crash reports can't confirm that.

#### 4. The day after

![Change in crashes by the previous day's snowfall](docs/images/day-after.png)

- **How to read it:** dots are estimates and lines are 95% confidence intervals, after accounting for snow falling on the day itself.
- **What it shows:** light snow leaves a small increase the next day. After 6 or more inches, the next day has fewer crashes than normal.

#### 5. The same inch hits some counties harder

![Map of the change in crashes on snow days by county](docs/images/county-map.png)

- **How to read it:** lighter means a larger increase in crashes on days with at least 1 inch of snow. Gray means too little data, or an effect too uncertain to call.
- **What it shows:** Essex County has the largest estimated increase (+145%), followed by Cortland (+126%). Queens and Nassau are among the smallest.

#### 6. Mornings are the icy hours

![Heatmap of the share of crashes on snow or ice by weekday and hour](docs/images/hours.png)

- **How to read it:** each square is one hour of one weekday. Lighter means more of that hour's winter crashes were on snow, ice or slush.
- **What it shows:** the share is highest in the morning, and the peak comes later on weekends.

#### 7. Hills and guide rails give ice away

![Bar chart of crash patterns ranked by lift](docs/images/patterns.png)

- **How to read it:** the dashed line at 1× means no difference. A bar at 2.6× means the pattern is 2.6 times as common on snow or ice as expected for the same counties and months.
- **What it shows:** sliding off hills into guide rails, trees and ditches is typical of icy roads. Hitting a deer or a pedestrian is not.

### Explore a county

#### 8. Crashes by month and road surface

![Stacked bars of monthly crashes by road surface](docs/images/months.png)

- **How to read it:** bar height is the number of crashes, and colors show the road surface.
- **Interactive:** choose any of the 62 counties, or all of New York, and the whole tab updates. Click a surface in the legend to hide it.

#### 9. How often crashes hurt someone

![Share of crashes with an injury or death by road surface](docs/images/severity.png)

- **How to read it:** each bar is the share of crashes on that surface with an injury or death.
- **What it shows:** statewide, 16% of crashes on snow or ice hurt someone, against 30% on dry roads.

### Check the model

#### 10. Predicted against actual

![Scatter plot of predicted and actual daily crashes in 2024](docs/images/predictions.png)

- **How to read it:** each dot is one winter day of 2024, which the model never saw during training. Dots on the dashed line were predicted exactly.
- **What it shows:** ordinary days sit close to the line. The model guesses too low on several of the snowiest days, because it knows how much snow fell but not when, or how much traffic there was.

## How it works

```mermaid
flowchart LR
    A[NYS DMV crash reports] --> F[fetch.py]
    B[NOAA snowfall] --> F
    C[County shapes] --> F
    F --> N[analyze.py]
    N --> R[data/results.json]
    R --> D[app.py dashboard]
    F --> L[lake.py]
    L --> Q[queries.sql]
```

| File | What it does |
|---|---|
| `fetch.py` | Downloads crash counts, snowfall and county shapes |
| `analyze.py` | Cleans the data, fits the models, mines patterns and saves the results |
| `app.py` | The Streamlit and Plotly dashboard, with one function per section |
| `queries.sql` | Seven SQL queries, from a simple `GROUP BY` to window functions |
| `lake.py` | Builds a partitioned Parquet data lake and runs the queries with DuckDB |
| `test_app.py` | Runs every storm and county through the dashboard and fails on any error |
| `.github/workflows/test.yml` | Runs that test on GitHub after every push |

**Snowfall alignment.** Most gauges are read in the morning, so a reading covers parts of two days. Each one is split between those days by the hours it covers, then averaged across the county's gauges. Using only midnight-to-midnight stations gives a similar curve, with +87% at 3 to 6 inches.

**Regression.** A Poisson regression on 37,953 county-days estimates the effect of snowfall, controlling for county, weekday, month and holidays. Standard errors are clustered by date, because one storm hits many counties at once.

**Holdout test.** Trained on 2021 to 2023 and tested on 2024, against a model that only knows the calendar:

| Average miss, in crashes per day statewide | Calendar only | With snowfall |
|---|---|---|
| All 182 winter days | 102 | 80 |
| 22 days averaging 1 inch or more | 268 | 175 |

**Pattern mining.** Association rules search combinations of road shape, light and collision type. Expected counts are adjusted for county and month, so hilly, snowy regions don't create false patterns. A longer rule is kept only if it beats every simpler rule inside it by at least 10%.

## SQL and the data lake

`lake.py` stores the data as Parquet files with one folder per year, so a query for 2024 reads only that folder. `queries.sql` then answers seven questions:

| # | Question | SQL used |
|---|---|---|
| 1 | What is in the lake? | `GROUP BY` |
| 2 | Which counties had the most icy crashes in 2024? | `WHERE`, `HAVING` |
| 3 | Can the road surface column be trusted? | `CASE`, data quality |
| 4 | Which counties have no snowfall readings? | `LEFT JOIN` |
| 5 | How do crashes change with snowfall? | CTEs and joins |
| 6 | What were the worst three days of each year? | `RANK()` |
| 7 | Which days were furthest above normal? | Moving average |

Query 5 finds the same peak at 3 to 6 inches using SQL alone (+71%). The regression says +83% because it also adjusts for weekday, month and holidays.

## Limits

- These are reported crashes, not crash risk per mile. Traffic volume isn't in the model.
- Days with 10 or more inches are rare (28 county-days), so that end of the curve is the least certain.
- Snowfall is averaged across a county, so a narrow lake-effect band can be understated.
- Bronx, Kings, Seneca and Sullivan counties had too few usable snow days for a county estimate.
- About 5% of reports list the road surface as unknown. They count in the snowfall model, but not in the hourly, pattern or injury charts.

## Sources

- Crashes: [NYS DMV, Motor Vehicle Crashes, Case Information](https://data.ny.gov/d/e8ky-4vqe)
- Snowfall: [NOAA Regional Climate Centers, ACIS](https://www.rcc-acis.org/)
- County shapes: [Plotly datasets](https://github.com/plotly/datasets)

This is an independent project, not a state publication.
