# GUI design and implementation

The built-in Image Gen tool produced `design-concept.png` as the design reference. The GUI is real HTML, CSS and JavaScript, not a screenshot. No generated raster asset is required at runtime; weather symbols are scalable vector icons and all text is selectable.

## Design brief

Complete desktop weather lookup screen, 1536 × 1024, brand Weatherly, “Powered by OpenWeather” attribution, headline “A little clarity for your day.”, subtitle “Find the weather, wherever you are.”, Country dropdown, PIN / postal code input, Find weather action, one pale sage weather result panel, location, large temperature, condition symbol, feels-like/humidity/wind/visibility, fetch age and six-hour freshness, and a restrained footer. No forecasts or unrelated dashboards. Stack form controls on mobile.

## Implementation tokens

| Element | Choice |
| --- | --- |
| Page | Light gray/off-white `#f5f6f4` |
| Text | Deep green `#123b30` |
| Primary action | Green `#124b39` |
| Result panel | Pale sage `#deebd7` |
| Borders | Muted green `#8ca397` |
| Typeface | Inter if locally available, then Helvetica Neue/Arial/system sans-serif |
| Panel radius | 14px |
| Control radius | 12px |
| Desktop content | 86% width, maximum 1320px |
| Responsive layout | Intermediate changes at 1100px; stacked layout below 650px |
| Motion | Short result fade/translation, disabled for reduced-motion users |

Component families: simple wordmark/header, labeled form controls, primary button, empty/loading/error states, one conditions panel, four-metric row, freshness line and footer. There is no frontend build step or CDN dependency.

## Intentional functional differences from the sample image

- The first visit is an honest empty state rather than invented Bengaluru readings.
- Weather values, location names, observations and condition icons come from real API responses.
- “Fetched … · Refreshes in …” replaces the static freshness copy so a six-hour cached observation is not presented as current live data.
- Empty/error/loading text is necessary to complete the customer workflow.
- Country choices include all ISO countries; OpenWeather's actual postal coverage still determines whether a lookup succeeds.

The screenshot comparison and interaction results are recorded in `VERIFICATION.md` after deployment testing.
