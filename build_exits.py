"""Exports every MRT exit of the stations that touch the study area to exits-data.js.

Run from web-prototype: python build_exits.py   (standard library only)
Reads ../Study Area Data.gpkg, layer mrt_exits. Exits are snapped to the walking network in the browser.
"""
import json, pathlib, re, sqlite3, struct, sys

sys.stdout.reconfigure(encoding="utf-8")
HERE = pathlib.Path(__file__).resolve().parent
GPKG = HERE.parent / "Study Area Data.gpkg"


def point(blob):
    flags = blob[3]
    env = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}[(flags >> 1) & 7]
    o = 8 + env
    e = "<" if blob[o] == 1 else ">"
    assert struct.unpack_from(e + "I", blob, o + 1)[0] % 1000 == 1
    return struct.unpack_from(e + "dd", blob, o + 5)


con = sqlite3.connect(f"{GPKG.as_uri()}?mode=ro", uri=True)
rows = con.execute('select STATION_NA, EXIT_CODE, IN_AREA, geom from "mrt_exits"').fetchall()
con.close()
exits, skipped, seen = [], set(), set()
for name, code, inside, geom in rows:
    station = re.sub(r"\s+MRT STATION$", "", str(name).strip(), flags=re.I)
    # Stations listed only by a line code have no public name in this release.
    if re.fullmatch(r"[A-Z]{2}\d+", station):
        skipped.add(station)
        continue
    lng, lat = point(geom)
    key = (station, str(code))
    if key in seen:
        continue
    seen.add(key)
    exits.append({"station": station.title(), "code": str(code).strip(), "lng": round(lng, 6), "lat": round(lat, 6), "inArea": int(inside)})
natural = lambda c: [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", c)]
exits.sort(key=lambda x: (x["station"], natural(x["code"])))
(HERE / "exits-data.js").write_text("window.MRT_EXITS=" + json.dumps(exits, ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf8")
print(f"{len(exits)} exits at {len({x['station'] for x in exits})} stations; skipped unnamed: {sorted(skipped)}")
