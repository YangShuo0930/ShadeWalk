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



# Export every usable edge, preserving source SEGMENT_ID for future SVI joins.
OX, OY, K = 103.8, 1.25, 1e5
node_list = sorted(main)
node_index = {v:i for i,v in enumerate(node_list)}
def enc(coords):
    xy = np.round((coords - np.array([OX,OY])) * K).astype(int)
    return np.diff(np.vstack([[0,0],xy]),axis=0).ravel().tolist()
ge = gpd.GeoSeries(geoms,crs=M).to_crs(W).values
keep = [i for i in range(len(e)) if int(e.u.iloc[i]) in main and int(e.v.iloc[i]) in main]
node_geom = nd.set_index('osmid').to_crs(W).geometry
out=[]
reversed_count=0
for i in keep:
    g=shapely.simplify(ge[i],1e-5)
    cs=shapely.get_coordinates(g)
    u=node_geom.loc[int(e.u.iloc[i])]
    if np.linalg.norm(cs[-1]-[u.x,u.y]) < np.linalg.norm(cs[0]-[u.x,u.y]):
        cs=cs[::-1]; reversed_count+=1
    out.append([enc(cs),round(float(lens[i]),1),round(float(shelter_m[i]),1),round(float(tree_m[i]),1),[round(float(x[i]),1) for x in bld_m],[round(float(x[i]),1) for x in union_m],node_index[int(e.u.iloc[i])],node_index[int(e.v.iloc[i])],str(e.SEGMENT_ID.iloc[i]),1.5 if 'primary' in str(e.highway.iloc[i]) else 1.2 if 'service' in str(e.highway.iloc[i]) else 1.0])
llnodes = nd.set_index('osmid').loc[node_list].to_crs(W).geometry
old=json.loads((HERE/'data.js').read_text(encoding='utf-8').split('=',1)[1].rstrip(';'))
# Remap the existing planning audit to the expanded edge array by encoded geometry.
bygeo={}
for i,g in enumerate(out):
    bygeo[json.dumps(g[0],separators=(',',':'))]=i
    cs=np.cumsum(np.array(g[0]).reshape(-1,2),axis=0)[::-1]
    rev=np.diff(np.vstack([[0,0],cs]),axis=0).ravel().tolist()
    bygeo[json.dumps(rev,separators=(',',':'))]=i
print('Normalized geometry directions:',reversed_count)
for row in old['plan']:
    row['segs']=[bygeo[json.dumps(old['segs'][i][0],separators=(',',':'))] for i in row['segs']]
payload=dict(segs=out,nodes=[[round(g.x,7),round(g.y,7)] for g in llnodes],exits=[dict(x,node=node_index[x['node']]) for x in exits],plan=old['plan'])
(HERE/'network.js').write_text('window.SHADE_NETWORK='+json.dumps(payload,separators=(',',':'),ensure_ascii=False)+';',encoding='utf-8')
print('Network exported:',len(out),'segments;',len(node_list),'nodes')
