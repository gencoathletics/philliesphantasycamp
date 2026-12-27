# Nightly stats, 2027

Each night, fill in that day's three files in `data/2027/` (N = day 1 to 4):

- `dayN_hitting.csv`: one line per player
- `dayN_pitching.csv`: one line per pitcher
- `dayN_games.csv`: one line per game, e.g. `Doc,5,Vuk,3`

Rules

- Enter only THAT DAY's numbers, not running totals.
- Leave PLAYER ID blank for returning campers. Type NEW for a first-timer.
- Innings: 2.1 = 2 1/3, 2.2 = 2 2/3 (safest in Excel, which can turn 2/3 into a date).
- Save as CSV with the same file name.

Upload on github.com: open `data/2027`, then Add file > Upload files > Commit changes.
Wait a few minutes, then refresh the site. A red X under the Actions tab means
nothing was updated; open that run to see which line to fix.
To correct a mistake, fix that day's file and upload it again.
