"""Build a compact, anonymous place/day snapshot from the consolidated GeoPackage.

No network calls. Instagram tag IDs and reference POI IDs remain separate entities.
Run from any directory with --workspace pointing to the study workspace.
"""
import argparse
import collections
import datetime as dt
import json
from pathlib import Path
import sqlite3

import geopandas as gpd
import numpy as np
from pyproj import Transformer

HERE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument('--workspace', type=Path, default=HERE.parents[2])
args = parser.parse_args()
source = args.workspace / 'output/instagram/caption_analysis_2026_11_04/instagram_caption_results.gpkg'
reference = args.workspace / 'output/poi/initial_leisure_pois.gpkg'
network = json.loads((HERE / 'network.js').read_text(encoding='utf-8').split('=', 1)[1].rstrip(';'))
transform = Transformer.from_crs(4326, 3414, always_xy=True)
nx, ny = transform.transform(*np.array(network['nodes']).T)

def connection(lng, lat):
    x, y = transform.transform(lng, lat)
    distances = np.hypot(nx-x, ny-y)
    node = int(distances.argmin())
    distance = round(float(distances[node]), 1)
    # A straight connector is only a prototype; long connectors stay browse-only.
    return dict(node=node, snap=distance, routable=distance <= 100)

categories = {'Artwork': 'artwork', 'Museum': 'museum', 'Gallery': 'museum',
              'Park': 'park', 'Garden': 'park', 'Viewpoint': 'landmark',
              'Attraction': 'landmark', 'Shopping mall': 'shopping',
              'Aquarium': 'landmark', 'Theme park': 'landmark'}
places = []
refs = gpd.read_file(reference, layer='poi_points').to_crs(4326)
for _, r in refs.iterrows():
    lng, lat = float(r.geometry.x), float(r.geometry.y)
    places.append(dict(id=r.poi_id, en=r['name'], zh=r.get('name_zh') or r['name'],
                       cat=categories.get(r.category, 'heritage'), category=r.category,
                       source='reference', lng=lng, lat=lat, days=[], **connection(lng, lat)))
lookup = {p['id']: p for p in places}
counts = collections.defaultdict(collections.Counter)
seen = set()
with sqlite3.connect(source) as con:
    con.row_factory = sqlite3.Row
    rows = con.execute('''SELECT post_key,posted_at_utc,location_id,metadata_name,
        location_name,display_name,poi_id,longitude,latitude,placement_method
        FROM study_posts_all_dates ORDER BY post_key''').fetchall()
    for r in rows:
        assert r['post_key'] not in seen, 'Duplicate post in input layer'
        seen.add(r['post_key'])
        inferred = r['placement_method'] == 'caption_semantic_review'
        key = r['poi_id'] if inferred else 'ig:' + r['location_id']
        if key not in lookup:
            assert not inferred, 'Caption POI missing from reference gazetteer'
            name = r['metadata_name'] or r['location_name'] or r['display_name']
            lng, lat = r['longitude'], r['latitude']
            p = dict(id=key, en=name, zh=name, cat='observed', category='Instagram location',
                     source='instagram', lng=lng, lat=lat, days=[], **connection(lng, lat))
            lookup[key] = p
            places.append(p)
        timestamp = dt.datetime.fromisoformat(r['posted_at_utc'].replace('Z', '+00:00'))
        day = timestamp.astimezone(dt.timezone(dt.timedelta(hours=8))).date().isoformat()
        counts[key][(day, int(inferred))] += 1
for p in places:
    # [Singapore posting date, tag count, caption-inferred count]. No personal data.
    by_day = collections.defaultdict(lambda: [0, 0])
    for (day, inferred), n in counts[p['id']].items():
        by_day[day][inferred] += n
    p['days'] = [[d, *v] for d, v in sorted(by_day.items())]
    if not isinstance(p['zh'], str):
        p['zh'] = p['en']
meta = dict(snapshot='2026-11-04', timezone='Asia/Singapore',
            windowStart='2026-08-06', windowEnd='2026-11-03',
            earliest='2014-01-26', latest='2026-11-04',
            totalCollected=10692, insideAllDates=4548, inside90Days=1649,
            tagInside=4320, strictCaptionInside=228,
            referencePlaces=len(refs), instagramLocations=len(places)-len(refs),
            routable=sum(p['routable'] for p in places),
            sourceFile=source.name, inputLayer='study_posts_all_dates',
            entityPolicy='Separate Instagram location IDs and OSM POI IDs; no proximity merging.',
            routePolicy='Nearest main-network node, <=100m straight connector, not a verified entrance.',
            credits='© OpenStreetMap contributors, ODbL 1.0 · Public Instagram sample collected with Apify')
assert sum(sum(d[1]+d[2] for d in p['days']) for p in places) == 4548
assert sum(sum(d[1]+d[2] for d in p['days'] if meta['windowStart'] <= d[0] <= meta['windowEnd']) for p in places) == 1649
payload = dict(meta=meta, places=places)
(HERE/'popularity-data.js').write_text('window.POPULARITY_DATA='+json.dumps(payload, ensure_ascii=False, separators=(',', ':'), allow_nan=False)+';', encoding='utf-8')
(HERE/'popularity-summary.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')
print(json.dumps(meta, indent=2))
