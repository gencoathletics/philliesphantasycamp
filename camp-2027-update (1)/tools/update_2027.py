"""Rebuild 2027 season stats, career totals and standings from the stats workbook in data/2027/.

Safe to run any number of times: it always rebuilds from the workbook plus
the frozen career totals in data/baseline/.
"""
import csv, difflib, glob, io, os, re, sys, warnings

import openpyxl

SEASON = "2027"
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DATA = os.path.join(ROOT, "data")
HIT = ["AB", "H", "R", "RBI", "2B", "3B", "HR"]
PIT = ["K", "W", "S", "BB", "R", "H"]
errors = []


def read(path):
    raw = open(path, "rb").read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")
    reader = csv.DictReader(io.StringIO(text, newline=""))
    head = [h.strip().upper() for h in reader.fieldnames or []]
    reader.fieldnames = head
    return head, list(reader)


def render(head, rows):
    out = io.StringIO()
    w = csv.DictWriter(out, head, extrasaction="ignore", lineterminator="\r\n")
    w.writeheader()
    w.writerows(rows)
    return "\ufeff" + out.getvalue()


def number(row, col, where):
    v = (row.get(col) or "").strip()
    if not v:
        return 0
    if not v.isdigit():
        errors.append(f"{where}: {col} should be a whole number, got '{v}'")
        return 0
    return int(v)


def outs(value, where):
    """Innings to outs. Accepts 5, 5.1, 5.2, 5 2/3, 2/3, 5.33, 5.67."""
    v = (value or "").strip()
    if not v:
        return 0
    m = re.fullmatch(r"(?:(\d+)\s+)?([12])/3", v)
    if m:
        return int(m[1] or 0) * 3 + int(m[2])
    m = re.fullmatch(r"(\d*)(?:\.(\d*))?", v)
    if m and (m[1] or m[2]):
        frac = {"": 0, "0": 0, "1": 1, "2": 2, "33": 1, "333": 1,
                "67": 2, "66": 2, "667": 2}.get(m[2] or "")
        if frac is not None:
            return int(m[1] or 0) * 3 + frac
    errors.append(f"{where}: can't read innings '{v}'")
    return 0


def ip_text(o):
    whole, part = divmod(o, 3)
    if not part:
        return str(whole)
    return f"{whole} {part}/3" if whole else f"{part}/3"


def hit_values(t):
    return {**{c: t[c] for c in HIT}, "AVG": f"{t['H'] / t['AB'] if t['AB'] else 0:.3f}"}


def pit_values(t):
    ip = t["OUTS"] / 3 or 0.1  # same convention as existing 0-inning rows
    return {**{c: t[c] for c in PIT}, "IP": ip_text(t["OUTS"]),
            "ERA": f"{t['R'] * 7 / ip:.2f}", "WHIP": f"{(t['BB'] + t['H']) / ip:.2f}"}


def key(first, last):
    return (" ".join(first.split()).lower(), " ".join(last.split()).lower())


def main():
    hc_head, hc = read(os.path.join(DATA, "baseline", "hittingcareer_through2026.csv"))
    pc_head, pc = read(os.path.join(DATA, "baseline", "pitchingcareer_through2026.csv"))

    books = [p for p in glob.glob(os.path.join(DATA, SEASON, "*.xlsx"))
             if not os.path.basename(p).startswith("~")]
    if len(books) != 1:
        sys.exit(f"NOTHING WAS UPDATED. data/{SEASON} must hold exactly one .xlsx file, found {len(books)}.")
    warnings.filterwarnings("ignore")
    book = openpyxl.load_workbook(books[0], data_only=True, read_only=True)

    def sheet(name):
        if name not in book.sheetnames:
            sys.exit(f"NOTHING WAS UPDATED. The workbook has no '{name}' tab.")
        for n, cells in enumerate(book[name].iter_rows(values_only=True), 1):
            yield n, ["" if v is None else v for v in cells] + [""] * 25

    def text(v):
        if isinstance(v, float):
            v = int(v) if v.is_integer() else round(v, 2)
        return str(v).strip()

    by_id = {}
    for r in hc + pc:
        by_id[r["PLAYER ID"]] = (r["FIRST NAME"].strip(), r["LAST NAME"].strip())
    on_site = {key(*v): pid for pid, v in by_id.items()}

    def surname(x):
        return x.lower().replace(" jr.", "").strip()

    roster, new_players = {}, []
    for n, c in sheet("Player_List"):
        pid, first, last = text(c[0]), text(c[1]), text(c[2])
        if n == 1 or not (pid or first or last):
            continue
        where = f"Player_List row {n} ({first} {last}, ID {pid})"
        if not pid.isdigit() or pid in roster:
            errors.append(f"{where}: ID is missing, not a number, or used twice")
            continue
        roster[pid] = (first, last)
        if pid in by_id:
            old = by_id[pid]
            if difflib.SequenceMatcher(None, surname(old[1]), surname(last)).ratio() < 0.8:
                errors.append(f"{where}: that ID belongs to {old[0]} {old[1]}")
        elif key(first, last) in on_site:
            errors.append(f"{where}: already on the site as ID {on_site[key(first, last)]}")

    hit, pit = {}, {}
    header = next(sheet("Game_Entry"))[1]
    expected = ["AB", "H", "R", "RBI", "2B", "3B", "HR", "AVG", "IP", "K", "W", "S", "BB", "R", "H"]
    if [text(v).upper() for v in header[5:20]] != expected:
        sys.exit("NOTHING WAS UPDATED. The columns on Game_Entry have moved.")
    for n, c in sheet("Game_Entry"):
        if n == 1:
            continue
        pid, where = text(c[0]), f"Game_Entry row {n}"
        batting = [text(v) for v in c[5:12]]     # F to L
        pitching = [text(v) for v in c[13:20]]   # N to T
        if not any(batting) and not any(pitching):
            continue
        if pid not in roster:
            errors.append(f"{where}: PLAYER_ID '{pid}' is blank or not on Player_List")
            continue
        if pid not in by_id:
            by_id[pid] = roster[pid]
            new_players.append(f"{by_id[pid][0]} {by_id[pid][1]} (ID {pid})")
        if any(batting):
            row = dict(zip(HIT, batting))
            v = {col: number(row, col, where) for col in HIT}
            if v["H"] > v["AB"] or v["2B"] + v["3B"] + v["HR"] > v["H"]:
                errors.append(f"{where}: more hits than at-bats, or more extra-base hits than hits")
            t = hit.setdefault(pid, dict.fromkeys(HIT, 0))
            for col in HIT:
                t[col] += v[col]
        if any(pitching):
            row = dict(zip(["IP"] + PIT, pitching))
            t = pit.setdefault(pid, dict.fromkeys(PIT + ["OUTS"], 0))
            t["OUTS"] += outs(row["IP"], where)
            for col in PIT:
                t[col] += number(row, col, where)

    _, teams = read(os.path.join(DATA, "standings2027.csv"))
    table = {t["TEAM"].lower(): {"DIVISION": t["DIVISION"], "TEAM": t["TEAM"],
                                 **dict.fromkeys(["W", "L", "T", "PTS", "RS", "RA"], 0)} for t in teams}
    aliases = {"bowa": "bo"}
    for n, c in sheet("Scores"):
        if n == 1 or not any(text(v) for v in c[:4]):
            continue
        where = f"Scores row {n}"
        row = dict(zip(["TEAM 1", "RUNS 1", "TEAM 2", "RUNS 2"], [text(v) for v in c[:4]]))
        a, b = (table.get(aliases.get(row[c].lower(), row[c].lower())) for c in ("TEAM 1", "TEAM 2"))
        if not a or not b or a is b or not (row["RUNS 1"] or "").strip() or not (row["RUNS 2"] or "").strip():
            errors.append(f"{where}: check team names and that both scores are filled in")
            continue
        x, y = number(row, "RUNS 1", where), number(row, "RUNS 2", where)
        for team, mine, theirs in ((a, x, y), (b, y, x)):
            team["RS"] += mine
            team["RA"] += theirs
            col = "W" if mine > theirs else "L" if mine < theirs else "T"
            team[col] += 1
            team["PTS"] += {"W": 3, "T": 1, "L": 0}[col]

    # Season files: keep every other year untouched, replace 2027.
    outputs = {}
    for fname, totals, calc in (("hitting", hit, hit_values), ("pitching", pit, pit_values)):
        path = os.path.join(DATA, f"{fname}_normalized.csv")
        head, rows = read(path)
        rows = [r for r in rows if r["SEASON"] != SEASON]
        for pid, t in totals.items():
            rows.append({"PLAYER ID": pid, "FIRST NAME": by_id[pid][0], "LAST NAME": by_id[pid][1],
                         "SEASON": SEASON, **calc(t)})
        outputs[path] = render(head, rows)

    # Career files: frozen totals through 2026 plus 2027.
    hit_ids = {r["PLAYER ID"] for r in hc}
    for pid in list(hit) + list(pit):  # every new player needs a row to appear in the directory
        if pid not in hit_ids and (pid in hit or f"(ID {pid})" in " ".join(new_players)):
            hc.append({"PLAYER ID": pid, "FIRST NAME": by_id[pid][0], "LAST NAME": by_id[pid][1]})
            hit_ids.add(pid)
    for r in hc:
        pid = r["PLAYER ID"]
        new_row = r.get("AB") is None
        if pid in hit or new_row:
            t = hit.get(pid, dict.fromkeys(HIT, 0))
            r.update(hit_values({c: (0 if new_row else int(r[c] or 0)) + t[c] for c in HIT}))
    pit_ids = {r["PLAYER ID"] for r in pc}
    for pid in pit:
        if pid not in pit_ids:
            pc.append({"PLAYER ID": pid, "FIRST NAME": by_id[pid][0], "LAST NAME": by_id[pid][1]})
    for r in pc:
        t = pit.get(r["PLAYER ID"])
        if t:
            total = {c: int(r.get(c) or 0) + t[c] for c in PIT}
            total["OUTS"] = outs(r.get("IP"), "career") + t["OUTS"]
            r.update(pit_values(total))
    outputs[os.path.join(DATA, "hittingcareer_normalized.csv")] = render(hc_head, hc)
    outputs[os.path.join(DATA, "pitchingcareer_normalized.csv")] = render(pc_head, pc)
    outputs[os.path.join(DATA, "standings2027.csv")] = render(
        ["DIVISION", "TEAM", "W", "L", "T", "PTS", "RS", "RA"], list(table.values())).lstrip("\ufeff")

    if errors:
        print("NOTHING WAS UPDATED. Fix these and upload again:")
        print("\n".join("  - " + e for e in errors))
        sys.exit(1)
    for path, text in outputs.items():
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
    print(f"Updated: {len(hit)} hitters, {len(pit)} pitchers.")
    if new_players:
        print("New players added:", ", ".join(new_players))


if __name__ == "__main__":
    main()
