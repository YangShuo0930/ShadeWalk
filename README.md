# ShadeWalk

A prototype that recommends shaded leisure walks between MRT stations in Singapore's Central Area.
Built for NUS AR5958A *AI for Urbanism*, Group 1, 2026.

**Posts choose where to stop, and shade chooses how to walk between the stops.**

## Try it

- Open `index.html` in a browser. An internet connection is needed for the map library and base map.
- Or serve the folder locally: `python -m http.server 8765`, then open <http://localhost:8765>.
- The panel switches between English and Chinese.

## What it does

- **Four routes on one walking network** (12,179 street segments, 467.4 km): Shortest, Linkway, Shade and Popular.
- **One cost rule** for all four: `cost = ((L − G) × w + G) × p`. L is segment length, G is "good" metres, w is 1.5, 2.5 or 4 (Shorter, Balanced, Detours OK) and p is 1.5 on primary roads, 1.2 on service roads and 1 elsewhere. Each route changes only what counts as good:

  | Route | Good metres |
  |---|---|
  | Shortest | none, distance only |
  | Linkway | covered paths in LTA and OSM data |
  | Shade | VLM rating on street view, 3D shade model elsewhere |
  | Popular | streets within 60 m of places with more posts |

- **Stops** are suggested from 1,649 sampled Instagram posts (last 90 days) located to 274 places, greedy by post count and at least 200 m apart.
- **Exits** are chosen by cost from 138 MRT exits at 27 stations, not fixed in advance.
- **Shade** comes from a vision-language model (VLM) rating of street-view images, which covers 53.7% of the network by length. A 3D model of buildings and tree canopy fills the rest.
- **Map styles**: Standard, Shade (flowing streamlines, blue for cool and red for exposed) and Popularity (heat map of posts).

## Files

| File | Purpose |
|---|---|
| `index.html` | The page, its styles and the main app logic |
| `routing-engine.js` | Weighted shortest paths and the lowest-cost exit for each leg |
| `popular-route.js` | Street weights for the Popular route |
| `exits.js` | Snaps MRT exits to the walking network |
| `route-geometry.js` | Draws the selected route |
| `map-modes.js`, `flow.js` | Shade and Popularity map styles |
| `svi-ui.js`, `popularity-ui.js`, `*.css` | Panels and labels for the shade and popularity layers |
| `data.js`, `network.js` | Walking network, base map and route data |
| `svi-data.js` | Street-view shade scores |
| `popularity-data.js` | Post counts per place and day (no captions, URLs or usernames) |
| `exits-data.js` | MRT exits |
| `build_*.py`, `verify_data_and_routes.cjs` | Scripts that rebuilt the data files and checked the routes |
| `README_SVI.md`, `README_Popularity.md` | Method notes for the shade and popularity layers |

The build scripts read the original GIS files, which are not in this repository, so they do not run from here on their own.
`ORIGINAL_PACKAGE_NOTES.txt` is an early note in Chinese and describes an older version.

## Data sources

- OpenStreetMap, © OpenStreetMap contributors, ODbL (downloaded 2026-11-04)
- LTA DataMall: Covered Linkway, Footpath, Pedestrian Overhead Bridge and Underpass (September 2026 release)
- data.gov.sg: SLA National Map Line, LTA MRT Station Exit, STB Tourist Attractions, NParks Parks
- Meta/WRI tree canopy height (Tolan et al., 2024, CC BY 4.0) and ESA WorldCover 2021 v200 (CC BY 4.0)
- A public Instagram sample collected through Apify (snapshot 2026-11-04). Only anonymised place and date counts are included.
- Street-view shade scores and image segmentation from group members

## Limitations

- This is a prototype, and no result has been field-checked.
- The shade rating has no manual or field validation.
- Post counts are a sample of public posts, not visitor numbers.
- Stops are chosen by posts first, so shade does not change which places are visited.
- Routes are not verified pedestrian navigation. Entrances, opening hours, steps and accessibility have not been checked.

## Use of this repository

This is a course project, and no open-source licence is granted.
Some values are derived from LTA DataMall datasets, whose terms limit use to personal, non-commercial purposes, so check those terms before reusing the data.
