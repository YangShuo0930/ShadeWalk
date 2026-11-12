"""Builds data.js for the route prototype from the project's GIS files.

Run: python build_data.py <path to DATA SOURCE.zip>
Needs geopandas, rasterio, shapely. Re-run after adding SVI scores.
"""
import heapq, io, json, math, os, pathlib, re, sys, zipfile
from collections import Counter, defaultdict
import geopandas as gpd, numpy as np, rasterio, shapely
from rasterio.features import shapes
from rasterio.warp import transform as rio_transform
from rasterio.windows import from_bounds
from shapely.geometry import shape

sys.stdout.reconfigure(encoding="utf-8")
HERE = pathlib.Path(__file__).parent
D = HERE.parent
M, W = 3414, 4326
STEP = 5.0
SA, OSM, LTA = D / "Study Area Data.gpkg", D / "OSM Walk and Buildings.gpkg", D / "LTA Pedestrian Data.gpkg"
ESA = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_N00E102_Map.tif"
os.environ["GDAL_DISABLE_READDIR_ON_OPEN"] = "EMPTY_DIR"

SUN_DATE = (2026, 11, 15)
TIMES = [9, 13, 17]
WEIGHTS = [1.5, 2.5, 4.0]
STATIONS = ["CITY HALL", "ESPLANADE", "RAFFLES PLACE", "CLARKE QUAY", "FORT CANNING", "BRAS BASAH", "BENCOOLEN", "DHOBY GHAUT", "BUGIS", "PROMENADE"]
# source title prefix, display en, display zh, category
POIS = [
    ("National Gallery Singapore", "National Gallery", "国家美术馆", "museum"),
    ("Asian Civilisations Museum", "Asian Civilisations Museum", "亚洲文明博物馆", "museum"),
    ("National Museum of Singapore", "National Museum", "国家博物馆", "museum"),
    ("Peranakan Museum", "Peranakan Museum", "土生华人博物馆", "museum"),
    ("Merlion Park", "Merlion Park", "鱼尾狮公园", "landmark"),
    ("Esplanade Theatres on the Bay", "Esplanade", "滨海艺术中心", "landmark"),
    ("Fort Canning Park", "Fort Canning Park", "福康宁公园", "park"),
    ("Raffles Singapore", "Raffles Hotel", "莱佛士酒店", "heritage"),
    ("CHIJMES", "CHIJMES", "赞美广场", "heritage"),
    ("Armenian Church", "Armenian Church", "亚美尼亚教堂", "heritage"),
    ("St Andrew", "St Andrew's Cathedral", "圣安德烈座堂", "heritage"),
    ("Victoria Theatre", "Victoria Theatre", "维多利亚剧院", "heritage"),
    ("The Civilian War Memorial", "Civilian War Memorial", "战时死难人民纪念碑", "heritage"),
    ("Raffles Statue", "Raffles Landing Site", "莱佛士登陆遗址", "heritage"),
]


def text(v):
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else str(v)


def solar(year, month, day, hour, lat=1.29, lon=103.85, tz=8):
    """NOAA approximation. Returns elevation and azimuth clockwise from north, in degrees."""
    import datetime
    n = datetime.date(year, month, day).timetuple().tm_yday
    g = 2 * math.pi / 365 * (n - 1 + (hour - 12) / 24)
    eq = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    dec = 0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g)
    tst = hour * 60 + eq + 4 * lon - 60 * tz
    ha = math.radians(tst / 4 - 180)
    la = math.radians(lat)
    cz = math.sin(la) * math.sin(dec) + math.cos(la) * math.cos(dec) * math.cos(ha)
    z = math.acos(max(-1, min(1, cz)))
    az = math.degrees(math.atan2(math.sin(ha), math.cos(ha) * math.sin(la) - math.tan(dec) * math.cos(la))) + 180
    return 90 - math.degrees(z), az % 360


poly = gpd.read_file(SA, layer="study_area").to_crs(M).geometry.iloc[0]
area_km2 = poly.area / 1e6

# ------------------------------------------------------------- walkable graph
e = gpd.read_file(OSM, layer="walk_edges").to_crs(M)
n0 = len(e)
e = e[(e.MAIN_NET == 1) & ~e.highway.astype(str).str.contains("motorway|trunk")].reset_index(drop=True)
print(f"edges {n0} -> {len(e)} after removing disconnected and motorway or trunk edges")

# ------------------------------------------------------------- sample every segment
geoms = e.geometry.values
lens = shapely.length(geoms)
counts = np.maximum(np.ceil(lens / STEP).astype(int), 1)
seg_of = np.repeat(np.arange(len(e)), counts)
frac = np.concatenate([(np.arange(c) + 0.5) / c for c in counts])
points = shapely.line_interpolate_point(geoms[seg_of], frac, normalized=True)
print("sample points", len(points))
pxy = shapely.get_coordinates(points)


def raster_flag(path, test):
    with rasterio.open(path) as s:
        a = s.read(1)
        xs, ys = rio_transform(f"EPSG:{M}", s.crs, pxy[:, 0].tolist(), pxy[:, 1].tolist())
        r, c = rasterio.transform.rowcol(s.transform, xs, ys)
    r, c = np.array(r), np.array(c)
    ok = (r >= 0) & (c >= 0) & (r < a.shape[0]) & (c < a.shape[1])
    out = np.zeros(len(pxy), bool)
    out[ok] = test(a[r[ok], c[ok]])
    return out


tree = raster_flag(D / "Tree Canopy Height 1m.tif", lambda v: (v >= 3) & (v != 255)) | raster_flag(D / "ESA WorldCover 10m 2021.tif", lambda v: v == 10)
print(f"tree flag share {tree.mean():.3f}")

# shelter: LTA linkways, sheltered bridges and underpasses, and OSM covered, indoor or pedestrian-tunnel ways
cov = gpd.read_file(LTA, layer="covered_linkways").to_crs(M)
pob = gpd.read_file(LTA, layer="overhead_bridges_underpasses").to_crs(M)
pob = pob[pob.SHLTR_IND == "Y"]
shelter_geoms = np.concatenate([shapely.buffer(cov.geometry.values, 4), shapely.buffer(pob.geometry.values, 2)])
tree_idx = shapely.STRtree(shelter_geoms)
hit = tree_idx.query(points, predicate="intersects")[0]
shelter = np.zeros(len(points), bool)
shelter[hit] = True
print(f"shelter from LTA share {shelter.mean():.3f}")
walkish = e.highway.astype(str).str.contains("footway|corridor|steps|path|pedestrian")
tag = (e.covered.astype(str).isin(["yes", "building_arcade", "arcade"]) | (e.indoor == "yes") | (walkish & e.tunnel.notna() & (e.tunnel != "no"))).values
shelter |= tag[seg_of]
print(f"shelter total share {shelter.mean():.3f}")

# building shadow: footprints plus the quad swept by every exterior edge
b3 = gpd.read_file(OSM, layer="buildings_3d").to_crs(M)
b3 = b3[~b3.HEIGHT_FLAG.astype(str).str.contains("not_a_finished")]
parts = b3.explode(index_parts=False)
parts = parts[parts.geom_type == "Polygon"]
foot_tree = shapely.STRtree(parts.geometry.values)
in_foot = np.zeros(len(points), bool)
in_foot[foot_tree.query(points, predicate="intersects")[0]] = True
print(f"inside footprint share {in_foot.mean():.3f}")
sun = [solar(*SUN_DATE, h) for h in TIMES]
print("sun (elevation, azimuth):", [(round(a, 1), round(b, 1)) for a, b in sun])
ring_coords, ring_h = [], []
for geom, h, mn in zip(parts.geometry, parts.HEIGHT_EST_M, parts.MIN_HEIGHT_EST_M):
    c = np.array(geom.exterior.coords)
    ring_coords.append(c)
    ring_h.append((float(h), float(mn or 0)))
bld = []
for (el, az) in sun:
    t = 1 / math.tan(math.radians(el))
    ux, uy = math.sin(math.radians(az + 180)) * t, math.cos(math.radians(az + 180)) * t
    quads = []
    for c, (h, mn) in zip(ring_coords, ring_h):
        a, z = c[:-1], c[1:]
        d0, d1 = np.array([ux * mn, uy * mn]), np.array([ux * h, uy * h])
        q = np.stack([a + d0, z + d0, z + d1, a + d1, a + d0], axis=1)
        quads.append(q)
    quads = np.concatenate(quads)
    quad_geoms = shapely.polygons(shapely.linearrings(quads))
    quad_geoms = shapely.make_valid(quad_geoms)
    t_idx = shapely.STRtree(quad_geoms)
    flag = in_foot.copy()
    flag[t_idx.query(points, predicate="intersects")[0]] = True
    bld.append(flag)
    print(f"  elevation {el:.1f}: building shade share {flag.mean():.3f}")


def seg_sum(flag):
    return np.bincount(seg_of, weights=flag.astype(float), minlength=len(e)) / counts * lens


shelter_m = seg_sum(shelter)
tree_m = seg_sum(tree)
bld_m = [seg_sum(f) for f in bld]
union_m = [seg_sum(f | tree | shelter) for f in bld]
for h, u in zip(TIMES, union_m):
    print(f"  {h}:00 network shade share {u.sum()/lens.sum():.3f}")

# ------------------------------------------------------------- graph and endpoints
nodes = {}
for u, g in zip(e.u, geoms):
    pass
adj = defaultdict(list)
for i, (u, v) in enumerate(zip(e.u.values, e.v.values)):
    adj[int(u)].append((int(v), i))
    adj[int(v)].append((int(u), i))
# largest component after filtering
seen, comps = set(), []
for s in adj:
    if s in seen:
        continue
    st, cur = [s], set([s])
    while st:
        x = st.pop()
        for y, _ in adj[x]:
            if y not in cur:
                cur.add(y)
                st.append(y)
    seen |= cur
    comps.append(cur)
main = max(comps, key=len)
nd = gpd.read_file(OSM, layer="walk_nodes").to_crs(M)
nd = nd[nd.osmid.isin(main)]
nid, nxy = nd.osmid.values, shapely.get_coordinates(nd.geometry.values)
print("graph nodes", len(main), "components after filter", len(comps))


def snap(g):
    d = np.hypot(nxy[:, 0] - g.x, nxy[:, 1] - g.y)
    i = int(d.argmin())
    return int(nid[i]), float(d[i])


ta = gpd.read_file(SA, layer="tourist_attractions").to_crs(M)
pois = []
for pre, en, zh, cat in POIS:
    s = ta[ta.NAME_CLEAN.astype(str).str.startswith(pre)]
    assert len(s) >= 1, pre
    r = s.iloc[0]
    nodeid, sd = snap(r.geometry)
    ll = gpd.GeoSeries([r.geometry], crs=M).to_crs(W).iloc[0]
    pois.append(dict(en=en, zh=zh, cat=cat, src=r.NAME_CLEAN, lng=round(ll.x, 5), lat=round(ll.y, 5), node=nodeid, snap=round(sd, 1)))
    print(f"  poi {en}: matched '{r.NAME_CLEAN}', snap {sd:.0f} m, {len(s)} record(s)")

mrt = gpd.read_file(SA, layer="mrt_exits").to_crs(M)
station_rows, exits = [], []
for si, st in enumerate(STATIONS):
    s = mrt[mrt.STATION_NA == f"{st} MRT STATION"]
    assert len(s), st
    ll = s.to_crs(W).geometry
    station_rows.append(dict(name=st.title(), lng=round(float(ll.x.mean()), 5), lat=round(float(ll.y.mean()), 5)))
    for (_, r), p in zip(s.iterrows(), ll):
        nodeid, sd = snap(r.geometry)
        exits.append(dict(st=si, code=str(r.EXIT_CODE), lng=round(p.x, 5), lat=round(p.y, 5), node=nodeid, snap=round(sd, 1)))
print("stations", len(station_rows), "exits", len(exits), "max exit snap", max(x["snap"] for x in exits))


# ------------------------------------------------------------- routes
def dijkstra(src, w):
    dist, pre = {src: 0.0}, {}
    pq = [(0.0, src)]
    while pq:
        d, x = heapq.heappop(pq)
        if d > dist[x]:
            continue
        for y, i in adj[x]:
            nd_ = d + w[i]
            if nd_ < dist.get(y, 1e18):
                dist[y] = nd_
                pre[y] = (x, i)
                heapq.heappush(pq, (nd_, y))
    return dist, pre


def path(pre, src, dst):
    out, x = [], dst
    while x != src:
        p, i = pre[x]
        # sign: + when the stored geometry runs u -> v in travel direction, travel here is p -> x
        sgn = 1 if int(e.u.values[i]) == p else -1
        out.append(sgn * (i + 1))
        x = p
    out.reverse()
    return out


pen = np.where(e.highway.astype(str).str.contains("primary"), 1.5, np.where(e.highway.astype(str).str.contains("service"), 1.2, 1.0))
configs = {"A": lens.copy()}
for wi, w in enumerate(WEIGHTS):
    configs[f"B{wi}"] = ((lens - shelter_m) * w + shelter_m) * pen
    for ti in range(len(TIMES)):
        configs[f"C{ti}{wi}"] = ((lens - union_m[ti]) * w + union_m[ti]) * pen

used = set()
routes = {}
exit_nodes = defaultdict(list)
for xi, x in enumerate(exits):
    exit_nodes[x["st"]].append(xi)
for cfg, w in configs.items():
    table = {}
    wl = w.tolist()
    for pi, p in enumerate(pois):
        dist, pre = dijkstra(p["node"], wl)
        for qi in range(pi + 1, len(pois)):
            s = path(pre, p["node"], pois[qi]["node"])
            table[f"p{pi}p{qi}"] = s
            used.update(abs(v) - 1 for v in s)
        for si in range(len(STATIONS)):
            best = min(exit_nodes[si], key=lambda xi: dist.get(exits[xi]["node"], 1e18))
            s = path(pre, p["node"], exits[best]["node"])
            table[f"p{pi}s{si}"] = [best, s]
            used.update(abs(v) - 1 for v in s)
    routes[cfg] = table
    print("  routed", cfg, flush=True)

# planning view: heavily used, exposed links on the shortest paths between attractions, at 13:00
use = Counter()
for k, s in routes["A"].items():
    if "s" not in k:
        use.update(abs(v) - 1 for v in s)
groups = defaultdict(lambda: dict(segs=[], m=0.0, sun=0.0, score=0.0))
for i, c in use.items():
    nm = text(e.name.values[i]) if "name" in e else None
    if not nm:
        continue
    nm = nm.split(";")[0]
    g = groups[nm]
    g["segs"].append(i)
    g["m"] += lens[i]
    g["sun"] += lens[i] - union_m[1][i]
    g["score"] += c * (lens[i] - union_m[1][i])
plan = sorted(([k, v] for k, v in groups.items() if v["m"] >= 80), key=lambda kv: -kv[1]["score"])[:6]
for nm, v in plan:
    used.update(v["segs"])
    print(f"  planning: {nm} {v['m']:.0f} m, exposed {v['sun']/v['m']:.0%}, score {v['score']:.0f}")

# ------------------------------------------------------------- encode
OX, OY, K = 103.8, 1.25, 1e5


def enc(coords):
    xs = np.round((coords[:, 0] - OX) * K).astype(int)
    ys = np.round((coords[:, 1] - OY) * K).astype(int)
    out, px, py = [], 0, 0
    for x, y in zip(xs.tolist(), ys.tolist()):
        if x == px and y == py and out:
            continue
        out += [x - px, y - py]
        px, py = x, y
    return out


used_list = sorted(used)
remap = {v: i for i, v in enumerate(used_list)}
ge = gpd.GeoSeries(geoms, crs=M).to_crs(W).values
segs = []
for i in used_list:
    g = shapely.simplify(ge[i], 1e-5)
    segs.append([enc(shapely.get_coordinates(g)), round(float(lens[i]), 1), round(float(shelter_m[i]), 1), round(float(tree_m[i]), 1),
                 [round(float(x[i]), 1) for x in bld_m], [round(float(x[i]), 1) for x in union_m]])


def reseg(s):
    return [int(math.copysign(remap[abs(v) - 1] + 1, v)) for v in s]


routes_out = {}
for cfg, table in routes.items():
    routes_out[cfg] = {k: ([v[0], reseg(v[1])] if "s" in k else reseg(v)) for k, v in table.items()}
plan_out = [dict(name=nm, m=round(v["m"]), sun=round(v["sun"]), segs=[remap[i] for i in v["segs"]]) for nm, v in plan]

# base map: walk network by class
rc = {"major": re.compile("primary|secondary|trunk"), "foot": re.compile("footway|path|pedestrian|steps|corridor")}
roads = [[], [], []]
all_e = gpd.read_file(OSM, layer="walk_edges").to_crs(W)
for g, h in zip(shapely.simplify(all_e.geometry.values, 1e-5), all_e.highway.astype(str)):
    cls = 0 if rc["major"].search(h) else (2 if rc["foot"].search(h) else 1)
    for part in (shapely.get_parts(g) if g.geom_type != "LineString" else [g]):
        roads[cls].append(enc(shapely.get_coordinates(part)))
print("base roads", [len(r) for r in roads])

bld_out = []
bb = gpd.read_file(OSM, layer="buildings_3d").to_crs(W)
for g, h, mn, fl in zip(bb.geometry, bb.HEIGHT_EST_M, bb.MIN_HEIGHT_EST_M, bb.HEIGHT_FLAG.astype(str)):
    unfinished = "not_a_finished" in str(fl)
    g = shapely.simplify(g, 1e-5)
    for part in (g.geoms if g.geom_type == "MultiPolygon" else [g]):
        if part.is_empty or part.geom_type != "Polygon":
            continue
        bld_out.append([3 if unfinished else int(round(h)), 0 if unfinished else int(round(mn or 0)), enc(np.array(part.exterior.coords))])
print("base buildings", len(bld_out))

# water and greenery from ESA WorldCover, wider than the study area so the map has context
bounds = gpd.GeoSeries([poly.buffer(2200)], crs=M).to_crs(W).total_bounds
with rasterio.open("/vsicurl/" + ESA) as s:
    w = from_bounds(*bounds, s.transform).round_offsets().round_lengths()
    lc = s.read(1, window=w)
    tf = s.window_transform(w)


def vectorise(mask, tol, min_area):
    out = []
    for gj, val in shapes(mask.astype("uint8"), mask=mask, transform=tf):
        g = shape(gj)
        if g.area * (111000 ** 2) < min_area:
            continue
        g = shapely.simplify(g, tol)
        if g.is_empty:
            continue
        rings = [enc(np.array(g.exterior.coords))] + [enc(np.array(r.coords)) for r in g.interiors if shapely.Polygon(r).area * (111000 ** 2) > min_area]
        out.append(rings)
    return out


water = vectorise(lc == 80, 4e-5, 1500)
green = vectorise(np.isin(lc, [10, 30]), 4e-5, 600)
print("water", len(water), "green", len(green))

# context roads from the SLA national map, read straight out of the zip
context = [[], []]
if len(sys.argv) > 1 and pathlib.Path(sys.argv[1]).exists():
    zf = zipfile.ZipFile(sys.argv[1])
    member = next(n for n in zf.namelist() if n.endswith("NationalMapLine.geojson"))
    buf = None
    with io.TextIOWrapper(zf.open(member), encoding="utf8") as fh:
        for line in fh:
            s_ = line.rstrip("\r\n")
            if buf is None:
                if s_ == "\t\t{":
                    buf = ["{"]
                continue
            if s_ in ("\t\t}", "\t\t},"):
                buf.append("}")
                f = json.loads("".join(buf))
                buf = None
                fp = f["properties"]["FOLDERPATH"]
                cls = 0 if fp == "Layers/Major_Road" else (1 if fp.startswith("Layers/Expressway") else None)
                if cls is None or not f["geometry"]:
                    continue
                cs = f["geometry"]["coordinates"]
                lines = cs if f["geometry"]["type"] == "MultiLineString" else [cs]
                for ln in lines:
                    a = np.array(ln)[:, :2]
                    if ((a[:, 0] > bounds[0]) & (a[:, 0] < bounds[2]) & (a[:, 1] > bounds[1]) & (a[:, 1] < bounds[3])).any():
                        context[cls].append(enc(a))
            else:
                buf.append(s_.strip())
print("context roads", [len(c) for c in context])

area_ll = gpd.GeoSeries([poly], crs=M).to_crs(W).iloc[0]
data = dict(
    origin=[OX, OY, K],
    bounds=[round(float(x), 4) for x in bounds],
    area=enc(np.array(shapely.simplify(area_ll, 2e-5).exterior.coords)),
    times=[dict(h=h, el=round(a, 1), az=round(b, 1)) for h, (a, b) in zip(TIMES, sun)],
    sunDate="%d-%02d-%02d" % SUN_DATE,
    weights=WEIGHTS,
    pois=[{k: p[k] for k in ("en", "zh", "cat", "lng", "lat", "snap")} for p in pois],
    stations=station_rows,
    exits=[{k: x[k] for k in ("st", "code", "lng", "lat", "snap")} for x in exits],
    segs=segs,
    routes=routes_out,
    plan=plan_out,
    roads=roads,
    context=context,
    buildings=bld_out,
    water=water,
    green=green,
    stats=dict(areaKm2=round(area_km2, 2), edges=len(e), networkKm=round(float(lens.sum()) / 1000, 1),
               shadeShare=[round(float(u.sum() / lens.sum()), 3) for u in union_m], shelterShare=round(float(shelter_m.sum() / lens.sum()), 3),
               treeShare=round(float(tree_m.sum() / lens.sum()), 3)),
)
txt = "window.SHADE_DATA=" + json.dumps(data, separators=(",", ":"), ensure_ascii=False) + ";"
(HERE / "data.js").write_text(txt, encoding="utf8")
print("data.js MB", round(len(txt.encode("utf8")) / 1e6, 2), "segs", len(segs))

# sanity checks on one route
def metric(cfg, key, ti=1):
    s = routes_out[cfg][key]
    s = s[1] if "s" in key else s
    idx = [abs(v) - 1 for v in s]
    L = sum(segs[i][1] for i in idx)
    sh = sum(segs[i][5][ti] for i in idx)
    return round(L), round(sh / L, 3)


for key in ["p0p4", "p0p6", "p2p5", "p3s0"]:
    print(key, {c: metric(c, key) for c in ["A", "B1", "C10", "C11", "C12"]})
bad = 0
for key in routes_out["A"]:
    a = metric("A", key)[0]
    for c in routes_out:
        if metric(c, key)[0] < a - 2:
            bad += 1
print("routes shorter than the shortest path:", bad)
