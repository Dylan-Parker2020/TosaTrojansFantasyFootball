# Tosa West Trojans Fantasy Football

A website for the Tosa West Trojans fantasy football league's history, 2015 to today.

## Tabs

- **Home**: current season standings, next week's matchups, and the league's champions
- **Seasons**: every season since 2016, with weekly scores, standings after each week, playoff brackets and final standings
- **Managers**: career pages with records, titles, finishes by season, and records against every opponent
- **Head-to-head**: a grid of every manager against every other, with the full game list for any pair
- **Record book**: top-10 lists for scores, blowouts, close games, streaks and best seasons, plus a sortable all-time table
- **Drafts**: draft boards coloured by position, traded picks, and draft-slot results
- **2026 moves**: every trade and FAAB pickup this season
- **Rosters**: each manager's roster week by week for 2025 and 2026

## Files

- `index.html`: the page itself (layout, styling and code)
- `data.json`: the league data, taken from the season recaps, stat books, draft boards and roster sheets

All records and head-to-head numbers are worked out in the page from the game scores in `data.json`.

## Viewing it

The page loads `data.json`, so it needs to be served rather than opened as a file:

```
python3 -m http.server
```

Then open http://localhost:8000.

To publish it, turn on GitHub Pages for this repository (Settings → Pages → deploy from the `main` branch, root folder).
