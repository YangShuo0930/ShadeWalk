# Routes, street-view shade (SVI) and popularity

Builds on the popularity prototype (see `README_Popularity.md`). An earlier version of the site is kept in `../web-prototype_v2_before_merge`.

## The four routes

All four visit the same chosen places, in the order that suits each route, and end at the cheapest of the 10 MRT stations. Cost is `((length - good) * weight + good) * road penalty`, with weights 1.5, 2.5 or 4.

| Route | "Good" metres | Code |
|---|---|---|
| Shade | Merged shade, mainly SVI | `D<time><weight>` |
| Popular | Length weighted by nearby Instagram posts | `P<version>_<weight>` |
| Linkway | Covered paths | `B<weight>` |
| Shortest | None, distance only | `A` |

`C<time><weight>` (3D model only) is kept as the baseline row in the Compare tab, not as a route card.

## MRT exits and map styles

`build_exits.py` exports every exit of the named stations around the study area from `Study Area Data.gpkg` to `exits-data.js`. `exits.js` snaps each exit to the nearest walking-network node in the browser and leaves out exits more than 120 m away. Start and end can each be set to a station and exit, or left automatic; automatic keeps the cheapest exit and station for each route. Stations listed only by a line code (CC32, DT18) are not included.

`map-modes.js` adds three map styles: standard; shade, which colours every network segment by its SVI level (grey where SVI covers under half the segment, blue where more than half is covered path); and popularity, a heat map of sampled posts for the selected period with circles sized by post count.

## Merged shade

SVI is a data source only and is not drawn on the map.

For each segment: shaded metres = covered metres + the rest × f, where f = (scored length × level ÷ 3 + unscored length × 3D model share) ÷ length. The 3D model share is for the selected time, so a route's shade can change with time only on streets without SVI. The linear level conversion is a prototype assumption.

## SVI inputs and join (`build_svi.py`)

- `../data/shade_level_by_coordinate.xlsx`: VLM shade level per point. None 0, low 1, medium 2, high 3, averaged over valid images. 240 of 4,176 points have no valid image and stay blank.
- `../data/point_ratios_left_right.csv`, `../data/point_ratios_front_back.csv`: image segmentation shares, used only to describe what the level follows.

Each 5 m of network takes the nearest scored point within 20 m (half the ~40 m point spacing), joined by the original `SEGMENT_ID`. Indoor, corridor and pedestrian-tunnel segments are not matched. Result: 3,844 scored points, 8,429 of 12,179 segments, 250.9 km of 467.4 km (53.7% by length).

## Popular route (`popular-route.js`)

For the selected post period, each segment sums the sampled posts of places within 60 m. The street weight is `log(1 + posts) / log(1 + the 98th percentile)`, capped at 1. It is used for routing only: the page shows post counts, with no invented popularity score. Posts are a sample, not visitor numbers, and a place may appear in both catalogues, so route totals are sums over catalogue records, not unique venues.

## Out-and-back display (`route-geometry.js`)

Routes are drawn on a canvas that repaints with every map frame, in screen pixels: simplify the line, split repeated streets into lanes on the right of travel, join each reversal with a half-circle U-turn, then round every corner. A hairpin opens gradually as it grows on screen and merges into one line when zoomed out. Each leg is its own layer, with later legs on top of earlier ones, and colour runs too short to read join their neighbour. This changes the drawing only, not distances.

## SVI compared with the 3D model (`svi-summary.json`)

On 264.2 km of comparable segments, Spearman correlation between SVI level and modelled shade at 13:00 is 0.21. SVI level correlates with visible sky at -0.51 and with visible trees at 0.17.

- SVI high (level 2 or more), model low (under 30%): 16.6 km
- SVI low (under 1), model high (70% or more): 6.9 km
- SVI high with little satellite tree cover or shelter: 21.9 km

These streets are the most useful field-check sample. Neither source has been field-checked, so these figures show disagreement, not accuracy.

## Limits

- Street view is a snapshot; 77% of images are from 2024 or later and 13% from before 2020. Capture time of day is not known here.
- Level appears to follow visible sky closely, which is not the same as shade on the footpath.
- Car-mounted views cannot see under linkways, so covered paths count as shaded from LTA and OSM data instead.
- If the images are Google Street View, check the terms before publishing derived data. Section 3.2.3 of the Google Maps Platform Terms restricts bulk download and use outside its services.

## Checks

`verify_data_and_routes.cjs` was extended for the new route codes, but Node.js is not installed on this computer, so it has not been re-run. The stored `verification.json` is the teammate's earlier result. Equivalent checks are run in the browser.
