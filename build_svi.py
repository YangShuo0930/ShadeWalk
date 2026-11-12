"""Joins the teammate's street-view shade scores to the walking network by SEGMENT_ID.

Run from web-prototype: python build_svi.py
Reads ../data (SVI files), ../OSM Walk and Buildings.gpkg, ../Study Area Data.gpkg and network.js.
Writes svi-data.js and svi-summary.json. Needs geopandas, pandas, openpyxl, shapely.
Missing scores stay missing: nothing is filled in here.
"""
import json, pathlib, re, sys
import geopandas as gpd, numpy as np, pandas as pd, shapely

sys.stdout.reconfigure(encoding="utf-8")
HERE = pathlib.Path(__file__).resolve().parent
D = HERE.parent
X = D / "data"
M = 3414
STEP = 5.0
MATCH_M = 20.0  # half the ~40 m spacing between SVI points

# ------------------------------------------------------------- points
s = pd.read_excel(X / "shade_level_by_coordinate.xlsx", usecols=["longitude", "latitude", "shade_level", "image_count", "valid_image_count"])
key = lambda d: d.longitude.round(6).astype(str) + "," + d.latitude.round(6).astype(str)
lr = pd.read_csv(X / "point_ratios_left_right.csv")
fb = pd.read_csv(X / "point_ratios_front_back.csv")
s["k"], lr["k"], fb["k"] = key(s), key(lr), key(fb)
assert s.k.is_unique and lr.k.is_unique and fb.k.is_unique
assert set(s.k) == set(lr.k) == set(fb.k)
FEATURES = ["tree", "canopy", "shelter", "umbrella", "sky", "building", "shadow"]
lr_i, fb_i = lr.set_index("k"), fb.set_index("k")
for f in FEATURES:
    s[f] = ((lr_i[f + "_ratio"] + fb_i[f + "_ratio"]) / 2).reindex(s.k).values
s["pano"] = lr_i.pano_date.reindex(s.k).values
s["point_id"] = lr_i.point_id.reindex(s.k).values

poly = gpd.read_file(D / "Study Area Data.gpkg", layer="study_area").to_crs(M).geometry.iloc[0]
pts = gpd.GeoDataFrame(s, geometry=gpd.points_from_xy(s.longitude, s.latitude), crs=4326).to_crs(M)
near = pts[pts.within(poly.buffer(200))].copy()
valid = near[near.shade_level.notna()]
print(f"points {len(pts)}, within 200 m of study area {len(near)}, with a score {len(valid)}")

# ------------------------------------------------------------- network, by SEGMENT_ID
net = json.loads(re.sub(r";\s*$", "", (HERE / "network.js").read_text(encoding="utf8").split("=", 1)[1]))
ids = [g[8] for g in net["segs"]]
e = gpd.read_file(D / "OSM Walk and Buildings.gpkg", layer="walk_edges").to_crs(M).set_index("SEGMENT_ID").loc[ids]
geoms = e.geometry.values
lens = shapely.length(geoms)
walkish = e.highway.astype(str).str.contains("footway|corridor|steps|path|pedestrian")
hidden = ((e.indoor == "yes") | e.highway.astype(str).str.contains("corridor") | (walkish & e.tunnel.notna() & (e.tunnel != "no"))).values
print(f"network {lens.sum()/1000:.1f} km; indoor or tunnel, not matched to street view {lens[hidden].sum()/1000:.1f} km")

counts = np.maximum(np.ceil(lens / STEP).astype(int), 1)
seg_of = np.repeat(np.arange(len(e)), counts)
frac = np.concatenate([(np.arange(c) + 0.5) / c for c in counts])
samples = shapely.line_interpolate_point(geoms[seg_of], frac, normalized=True)
tree = shapely.STRtree(valid.geometry.values)
si, pi = tree.query_nearest(samples, max_distance=MATCH_M, all_matches=False)
keep = ~hidden[seg_of[si]]
si, pi = si[keep], pi[keep]
level = valid.shade_level.values[pi]
seg = seg_of[si]
n_hit = np.bincount(seg, minlength=len(e))
lev_sum = np.bincount(seg, weights=level, minlength=len(e))
cov_m = n_hit / counts * lens
lev = np.divide(lev_sum, n_hit, out=np.full(len(e), np.nan), where=n_hit > 0)
hasv = n_hit > 0
mean_level = float(np.nansum(lev * cov_m) / cov_m.sum())
print(f"covered {cov_m.sum()/1000:.1f} km = {cov_m.sum()/lens.sum():.1%} of network; {hasv.mean():.1%} of segments; mean level {mean_level:.2f}/3")

# ------------------------------------------------------------- SVI against the existing model
L = np.array([g[1] for g in net["segs"]])
shel = np.array([g[2] for g in net["segs"]]) / np.maximum(L, 1e-6)
trees = np.array([g[3] for g in net["segs"]]) / np.maximum(L, 1e-6)
bld = np.array([g[4] for g in net["segs"]]) / np.maximum(L[:, None], 1e-6)
un = np.array([g[5] for g in net["segs"]]) / np.maximum(L[:, None], 1e-6)
ok = hasv & (cov_m >= .5 * lens) & (lens >= 10)
df = pd.DataFrame({"svi": lev[ok], "len": lens[ok], "shelter": shel[ok], "tree": trees[ok], "model9": un[ok, 0], "model13": un[ok, 1], "model17": un[ok, 2], "bld9": bld[ok, 0], "bld13": bld[ok, 1], "bld17": bld[ok, 2]})
corr = df.drop(columns="len").corr(method="spearman")["svi"].drop("svi").round(3).to_dict()
print("spearman with SVI level:", corr)
km = lambda m: round(float(df.len[m].sum() / 1000), 1)
agree = {
    "comparedKm": round(float(df.len.sum() / 1000), 1),
    "sviHighModelLow13": km((df.svi >= 2) & (df.model13 < .3)),
    "sviLowModelHigh13": km((df.svi < 1) & (df.model13 >= .7)),
    "sviHigh": km(df.svi >= 2),
    "sviLow": km(df.svi < 1),
    "sviHighNoTreeNoShelter": km((df.svi >= 2) & (df.tree < .1) & (df.shelter < .1)),
    "sviLowButSatelliteTree": km((df.svi < 1) & (df.tree >= .7)),
}
print("agreement km:", agree)
pc = pd.DataFrame({f: valid[f] for f in FEATURES})
pc["level"] = valid.shade_level.values
ratio_corr = pc.corr(method="spearman")["level"].drop("level").round(3).to_dict()
print("level vs image ratios (spearman):", ratio_corr)
year = (valid.pano // 100).astype(int)
print("image years share 2024+:", round(float((year >= 2024).mean()), 3), "before 2020:", round(float((year < 2020).mean()), 3))

# ------------------------------------------------------------- outputs
scores = {sid: [round(float(c), 1), round(float(v), 2)] for sid, c, v, h in zip(ids, cov_m, lev, hasv) if h}
summary = dict(
    points=len(pts), pointsNear=len(near), pointsScored=len(valid), matchMetres=MATCH_M,
    networkKm=round(float(lens.sum() / 1000), 1), coveredKm=round(float(cov_m.sum() / 1000), 1), coverage=round(float(cov_m.sum() / lens.sum()), 3),
    hiddenKm=round(float(lens[hidden].sum() / 1000), 1), meanLevel=round(mean_level, 3), segmentsScored=len(scores),
    spearman=corr, agreement=agree, ratioSpearman=ratio_corr,
    imageYears={"from2024": round(float((year >= 2024).mean()), 3), "before2020": round(float((year < 2020).mean()), 3), "min": int(year.min()), "max": int(year.max())},
    method="Each 5 m network sample takes the nearest scored SVI point within 20 m. Indoor and tunnel segments are not matched. Levels: none 0, low 1, medium 2, high 3.",
)
(HERE / "svi-data.js").write_text("window.SVI_DATA=" + json.dumps(dict(summary=summary, scores=scores), separators=(",", ":")) + ";", encoding="utf8")
(HERE / "svi-summary.json").write_text(json.dumps(summary, indent=2), encoding="utf8")
print("svi-data.js MB", round((HERE / "svi-data.js").stat().st_size / 1e6, 2))
