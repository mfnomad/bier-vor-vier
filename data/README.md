# Dataset notes

There are exactly five cafés and five bars. `venues.csv` preserves the requested
seven columns; `venues.metadata.json` supplies categories and provenance.

All coordinates were read from `geo.position` metadata in the Stuttgart-Marketing
pages below on **28 December 2026**. They are listing points, not surveyed
entrances. Ratings are snapshots returned by business-search listings on the same
date; listing identifiers and review counts are recorded in the JSON file.
Ratings from small review populations should not be compared as if equally reliable.

**Prices and outdoor-seating booleans are illustrative sample values.** They are
not verified current prices, offers, availability or seating policies. Coffee
style, beer serving size and drink availability are unspecified. Empty prices
mean unknown. Do not infer that a café never sells beer or a bar never sells coffee
from an empty cell. The frontend labels these limitations as well.

| Venue | Category | Coordinate / venue source |
| --- | --- | --- |
| GLORA Kaffeehaus | Café | https://www.stuttgart-tourist.de/a-glora-kaffeehaus-calwer-strasse |
| Kuchenliebe | Café | https://www.stuttgart-tourist.de/a-kuchenliebe |
| Weltcafé | Café | https://www.stuttgart-tourist.de/a-weltcafe |
| Maison Karl | Café | https://www.stuttgart-tourist.de/a-maison-karl |
| 2D Café DA Stuttgart | Café | https://www.stuttgart-tourist.de/a-2d-cafe |
| Jigger & Spoon | Bar | https://www.stuttgart-tourist.de/a-jigger-spoon |
| Schwarz Weiß Bar | Bar | https://www.stuttgart-tourist.de/a-schwarz-weiss-bar |
| FOU FOU | Bar | https://www.stuttgart-tourist.de/a-fou-fou |
| PAUL & GEORGE | Bar | https://www.stuttgart-tourist.de/a-paul-george-barhouse |
| Oblomow | Bar | https://www.stuttgart-tourist.de/a-oblomow |

CSV encoding: UTF-8; delimiter: comma. Latitude and longitude use decimal points.
Stars deliberately use a decimal comma inside a quoted field, e.g. `"4,8 /5"`.
Booleans are lowercase `true` / `false`. Monetary values are numeric EUR with no
currency symbols. `langtitude` maps to latitude and `longtitude` maps to longitude.
These exact user-requested spellings are converted to `latitude` / `longitude`
in the JSON API.

All ten sample points fall inside the HFT 10 km circle. Unit tests use separate
synthetic outside/boundary points, preserving the requested ten central entries.
