# ShadeWalk: popularity integration prototype

Open **index.html** in a modern browser. Keep its companion files together. Internet access is needed for the existing MapLibre library. All popularity data is bundled locally; there is no new scrape, login, API key or paid service involved in using this prototype. This is a local course prototype, not a published app.

## How to use it

1. Pick **90-day study**, **All dates**, or a custom posting-date range. The study window is **6 August–3 November 2026 inclusive, Singapore time**; it is fixed to the collection snapshot, not today's rolling 90 days.
2. Choose a start MRT, walking limit and shade preference.
3. Browse **Instagram locations (466)**, **Reference POIs (331)**, or both. Search a name and select up to six stops. Each card shows the collected posts in the selected period. A dash means no matched evidence, not low popularity.
4. Alternatively choose **Suggest by popularity**, then **Suggest up to 3 stops**. It tries the first 80 positive-count matches in the chosen sort order and filters, greedily adds stops, keeps them at least 200 metres apart, and checks the complete itinerary from the chosen start to an exit MRT against the walking limit. It is a useful suggestion, not a globally optimal destination set. Press the suggestion button again after changing preferences.
5. Compare shortest, linkways-first and modelled-shade-first paths between your chosen stops. Manually selected stops can exceed the limit; the app reports the excess. The limit covers walking only, not time spent visiting.

The map shows selected stops and up to 40 matching catalogue records to limit clutter. The list can load all records. Numbers on itinerary stops update when the posting period changes.

## What the counts mean

Source: the existing **instagram_caption_results.gpkg**, layer **study_posts_all_dates**, produced from the public Instagram sample collected with Apify and the conservative caption review. No additional data was collected for this integration.

| Evidence | All dates inside boundary | 90-day study inside boundary |
|---|---:|---:|
| Instagram location tags | 4,320 | 1,518 |
| Conservative caption placements | 228 | 131 |
| Combined | 4,548 | 1,649 |

The collection contains 10,692 unique posts overall. Outside-boundary, coarse city/country and unresolved points are excluded from this app's popularity dataset. Inside-boundary posts range from 26 January 2014 to 4 November 2026. Posting date is not necessarily visit date. Instagram tags do not verify photo locations, and the original tagged sample can include promotions. Query terms and result caps affect coverage. Counts measure sampled post activity, not visitors, actual crowding, or a representative popularity census.

**797 catalogue records do not mean 797 unique physical venues.** The 331 original OSM reference POIs retain their source IDs; the 466 Instagram location tags retain their tag IDs. An Instagram-tagged post contributes only to its tag record. A conservative caption placement contributes only to its reviewed OSM POI record. These are disjoint assignments, so their totals reconcile without counting a post twice. Existing caption matches do not absorb the tagged posts at similarly named venues.

This deliberately preserves the unresolved overlap. The 200-metre spacing rule affects suggestions only; it never merges places or counts. To create a single canonical venue ranking later, review an explicit **Instagram location ID → reference POI ID** crosswalk using name, spatial context and evidence. Retain subplaces such as a park, its tree tunnel and an attraction within the park where they represent different destinations. Do not snap every post to its nearest reference POI. Then recompute distinct post totals by canonical venue and date.

## Walking and shade

The original 14-destination route tables could not support the expanded list. The integration now routes on the supplied main walking graph: **12,179 edges / 8,915 nodes**, using the same building, canopy and covered-path estimates as the supplied prototype. Exported line directions have been aligned with their source and target nodes so signed route paths and arrows connect correctly. The original 10 MRT starts and 54 exits remain available.

789 records are within 100 metres of a main-network node; eight remain browse-only. Displayed connectors are straight approximations, not verified entrances or access paths. Do not use this prototype as validated pedestrian navigation. It does not verify hours, public access, steps or accessible routing. The original graph is used as an undirected walking network.

Popularity selects **where to visit**. Distance, covered paths and shade determine **how to walk between stops**. The raw post counts are kept as interpretable counts; there is no invented 0–100 popularity score, no street-level crowd forecast, and no claim that the most-posted itinerary is the shortest or shadiest.

SVI is pending. The existing modelled shade estimates remain labelled, including their 15 November 2026 sun-model date in the Data tab. When the teammate's results arrive, join by the **original SEGMENT_ID** retained on every exported edge, not by array position or newly downloaded OSM IDs. Agree on score definition and direction, acquisition date/time, confidence, time-of-day relevance and network coverage. Keep missing scores as missing and report route coverage before enabling the SVI comparison option. No SVI observations have been fabricated.

The Planning tab remains the supplied audit of paths between the original 14 attractions; its explanation now explicitly says it has not been recomputed for popularity or the expanded catalogue.

## Files and refresh

- `popularity-data.js`: anonymous place coordinates, source IDs and daily aggregated tag/caption counts. It contains no captions, account names, post URLs or images.
- `build_popularity.py --workspace "C:\path\to\study workspace"`: rebuild this snapshot from the existing GeoPackages, locally. Needs geopandas, NumPy and pyproj. Source paths are declared at the top.
- `network.js`: full main walking graph with original segment identifiers and the supplied model estimates.
- `build_network.py`: rebuilds the network locally from the original data-package GIS files one folder above. The ESA and canopy rasters are read from the supplied package; no remote download occurs in this builder.
- `routing-engine.js`: graph routing and bounded cache.
- `popularity-ui.js` / `popularity.css`: date filtering, catalogue, counts and suggestions.
- `verify_data_and_routes.cjs`: `node verify_data_and_routes.cjs` checks period totals, source separation, connected paths, route comparisons and suggestion limits against the real dataset. `verification.json` records the result.

The compact web ZIP includes everything needed to open the app, plus the builders. Rebuilding the network requires the GIS inputs from the original ZIP; rebuilding popularity requires the study workspace. The original ZIP and the source GeoPackages have not been modified. No new QGIS project has been generated.

Credits: © OpenStreetMap contributors (ODbL 1.0), LTA, SLA, STB, ESA WorldCover 2021, Meta/WRI 2024; public Instagram sample retrieved with Apify. Preserve the original package's course/internal-use and attribution notes, including its LTA redistribution restriction, before sharing externally.
