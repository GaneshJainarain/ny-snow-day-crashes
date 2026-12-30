"""Download the raw inputs into data/raw. Standard library only: python3 fetch.py"""
import json
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RAW = Path(__file__).parent / "data" / "raw"
CRASHES = "https://data.ny.gov/resource/e8ky-4vqe.json"
YEARS = range(2021, 2025)
WINTER = " and date_extract_m(date) in (11,12,1,2,3,4)"
GEO = "https://raw.githubusercontent.com/plotly/datasets/master/geojson-counties-fips.json"
# Aggregated server-side, so we move about 1% of the 1.5M crash records.
SLICES = {
    "daily": ("date,county_name,road_surface_conditions,accident_descriptor", ""),
    "hourly": ("time,day_of_week,road_surface_conditions", WINTER),
    "mining": ("county_name,date_extract_m(date) as month,road_descriptor,"
               "lighting_conditions,event_descriptor,road_surface_conditions", WINTER),
}


def get(url, body=None):
    req = urllib.request.Request(url, body, {"Content-Type": "application/json"} if body else {})
    with urllib.request.urlopen(req, timeout=110) as r:
        return json.load(r)


def crash_slice(job):
    name, year = job
    cols, where = SLICES[name]
    limit = 500_000
    rows = get(CRASHES + "?" + urllib.parse.urlencode({
        "$select": f"{cols},count(*) as n", "$where": f"year='{year}'{where}",
        "$group": cols.replace(" as month", ""), "$limit": limit}))
    assert 0 < len(rows) < limit, f"{name} {year}: empty or truncated ({len(rows)} rows)"
    (RAW / f"{name}_{year}.json").write_text(json.dumps(rows))
    return f"{name}_{year}: {len(rows):,} rows, {sum(int(r['n']) for r in rows):,} crashes"


def snow(_):
    d = get("https://data.rcc-acis.org/MultiStnData", json.dumps({
        "state": "NY", "sdate": f"{YEARS[0]}-01-01", "edate": f"{YEARS[-1]}-12-31",
        "meta": ["name", "county", "sids"], "elems": [{"name": "snow", "add": "t"}]}).encode())
    (RAW / "snow.json").write_text(json.dumps(d))
    return f"snow: {len(d['data'])} stations"


def shapes(_):
    d = get(GEO)
    d["features"] = [f for f in d["features"] if f["properties"]["STATE"] == "36"]
    (RAW / "counties.json").write_text(json.dumps(d))
    return f"counties: {len(d['features'])}"


if __name__ == "__main__":
    RAW.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(5) as ex:
        jobs = [ex.submit(crash_slice, (n, y)) for n in SLICES for y in YEARS]
        jobs += [ex.submit(snow, 0), ex.submit(shapes, 0)]
        for j in jobs:
            print(j.result())
