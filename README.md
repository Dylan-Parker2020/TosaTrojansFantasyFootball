# Tosa West Trojans Fantasy Football

A website for the Tosa West Trojans fantasy football league's history, 2015 to today.

## Tabs

- **Home**: the playoff bracket, current season standings, next week's matchups, and the league's champions
- **Seasons**: every season since 2016, with weekly scores, standings after each week, playoff brackets and final standings
- **Managers**: career pages with records, titles, luck, finishes by season, and records against every opponent
- **Head-to-head**: a grid of every manager against every other, plus a full rivalry page for any pair
- **Records**: top-10 lists for scores, blowouts, close games, streaks and best seasons, plus a sortable all-time table
- **Calvin's "Unrucky" Rankings**: who the schedule has robbed (see below)
- **Hall of Shame**: last-place finishes and the league's worst moments (see below)
- **Drafts**: draft boards coloured by position, traded picks, and draft-slot results
- **2026 moves**: every trade and FAAB pickup this season
- **Rosters**: each manager's roster week by week for 2025 and 2026

## Features explained

### 1. Playoff bracket (Home)

The top 8 make the winner's bracket, which is fixed: #8 vs #1 and #5 vs #4 meet in one semifinal, #6 vs #3 and #7 vs #2 in the other. Round 1 is NFL Week 15, the semifinals Week 16 and the championship Week 17.

Until the regular season ends, the bracket is a projection: "if the season ended today", seeded from the current standings. Once the season recap has the playoff seeding and scores, the bracket switches to the real results and fills in each week. When the championship is decided, the champion appears here and that year's banner goes up at the top of the site.

### 2. Hall of Shame

- **Last-place banners**: last place in this league is the worst regular-season record, the bottom of each season's final playoff seeding (ties broken the way the seeding breaks them). Each banner shows that team and its record, hung like the champion banners.
- **Most last-place finishes**: who has had the worst regular-season record most often, and when.
- **Week's lowest score, most times**: how many regular-season weeks each manager had the lowest score in the league.
- **Lowest scores ever** and **worst beatdowns taken**: the worst single scores and biggest losing margins. These use regular-season games only, because some consolation playoff games were recorded as 0.00.
- **Worst seasons**: the worst regular-season records, with points per game to break ties.
- **#1 seeds who folded**: every top seed who didn't win the title, and where they went out.

### 3. Calvin's "Unrucky" Rankings and luck stats

Luck measures how much a manager's record differs from what their scores deserved.

- **All-play record**: each week, a manager's score is compared with every other score that week, as if they had played the whole league. Beating 10 of 13 other teams counts as 10 all-play wins and 3 losses (a tie counts as half).
- **Expected wins**: the share of the league a manager beat each week, added up over the season. Beating 10 of 13 teams is worth 0.77 expected wins that week.
- **Luck**: actual wins minus expected wins. A negative number means a manager won fewer games than their scores deserved, so they were "unrucky". A positive number means they won more than they deserved.

The rankings tab sorts managers from unruckiest to luckiest, all-time or for one season, and lists the unruckiest losses (big scores that still lost) and the luckiest wins (low scores that still won). Each manager's page also shows their all-time luck and all-play win %. In the Seasons tab, each week has a **Robbed this week** note for the highest score that lost and a **Got away with one** note for the lowest score that won. All luck numbers use regular-season games only.

#### Injury-adjusted rankings

Below the main rankings, a second table adds injuries for the seasons whose roster sheets track them (2025 onward).

- **Injured**: a player marked out on the roster sheet that week, shown as "(1)", "(2)" and so on, or "(IR)". Byes don't count. The sheets don't record starting lineups, so bench players count too.
- **Cost of an injury**: the page measures it from the scores themselves. It compares every score with that manager's season average, adjusts for how high-scoring the week was, and fits how much lower scores ran with each extra injured player. For 2025 and 2026 it comes out to about 1.4 points per injured player per week.
- **Healthy scores**: each injured player adds that cost back to the team's score, and the all-play comparison is replayed with those healthy scores.
- **Schedule luck**: the same number as the main table, for these seasons.
- **Injury luck**: the change in expected wins once everyone is healthy. Negative means injuries cost a manager wins. Positive means they gained wins because rivals were hurt.
- **Total**: schedule and injury luck together, which is actual wins minus what a fully healthy roster should have won.

The table also shows each manager's injured player-weeks, estimated points lost, and how many injured players their opponents had. Injury effects are small next to normal week-to-week swings, so treat these as estimates.

### 4. Rivalry pages (Head-to-head)

Tap any square in the grid, or pick two managers from the menus under it, to see their full rivalry: the all-time series score, regular-season and playoff records, current and longest streaks, average score per meeting, each side's biggest win, the closest game, and every meeting with team names and scores. The swap button flips which manager is shown first. The page opens on the most-played rivalry in the league.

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

## Weekly updates

`.github/workflows/update-data.yml` runs every Tuesday at 6:00am and 5:00pm Central (and on demand from the Actions tab with **Run workflow**). It:

1. downloads the league history folder from OneDrive (`scripts/fetch_onedrive.py`),
2. rebuilds `data.json` from the recaps and spreadsheets (`scripts/build_data.py`),
3. commits `data.json` if anything changed, which republishes the site.

Keep the recap docs in their usual layout (headings like "NFL Week 5", "Post-Week 5 Standings", "Playoff Seeding", "Final Standings") so the rebuild can read them.

To rebuild locally: `python scripts/build_data.py "<history folder>" data.json`
