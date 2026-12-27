"""Rebuild 2027 season stats, career totals and standings from data/2027/day*.csv.

Safe to run any number of times: it always rebuilds from the daily files plus
the frozen career totals in data/baseline/.
"""
import csv, difflib, glob, io, os, re, sys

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

    names, by_id = {}, {}
    for r in hc + pc:
        pid = r["PLAYER ID"]
        by_id[pid] = (r["FIRST NAME"].strip(), r["LAST NAME"].strip())
        names.setdefault(key(*by_id[pid]), set()).add(pid)
    next_id = max(int(p) for p in by_id if p.isdigit()) + 1
    new_players = []

    def find(row, where):
        nonlocal next_id
        pid = (row.get("PLAYER ID") or "").strip()
        first = (row.get("FIRST NAME") or "").strip()
        last = (row.get("LAST NAME") or "").strip()
        found = names.get(key(first, last), set())
        if pid.upper() == "NEW":
            if not found:
                pid = str(next_id)
                next_id += 1
                by_id[pid] = (first, last)
                names[key(first, last)] = {pid}
                new_players.append(f"{first} {last} (ID {pid})")
                return pid
            if len(found) == 1 and next(iter(found)) in [p.split("ID ")[1][:-1] for p in new_players]:
                return next(iter(found))
            errors.append(f"{where}: {first} {last} is marked NEW but already exists, ID {', '.join(sorted(found))}")
        elif pid:
            if pid in by_id and (not (first or last) or key(*by_id[pid]) == key(first, last)):
                return pid
            errors.append(f"{where}: ID {pid} does not match '{first} {last}'")
        elif len(found) == 1:
            return next(iter(found))
        elif found:
            errors.append(f"{where}: more than one {first} {last}; put the PLAYER ID in (one of {', '.join(sorted(found))})")
        else:
            close = difflib.get_close_matches(f"{first} {last}", [f"{a} {b}" for a, b in by_id.values()], 3)
            errors.append(f"{where}: no player '{first} {last}'. Similar: {', '.join(close) or 'none'}. "
                          "If they are a first-time camper, put NEW in PLAYER ID.")
        return None

    def daily(kind, required):
        for path in sorted(glob.glob(os.path.join(DATA, SEASON, f"day*_{kind}.csv"))):
            head, rows = read(path)
            name = os.path.basename(path)
            missing = [c for c in required if c not in head]
            if missing:
                errors.append(f"{name}: missing column(s) {', '.join(missing)}")
                continue
            for n, row in enumerate(rows, 2):
                if any((v or "").strip() for v in row.values() if isinstance(v, str)):
                    yield f"{name} line {n}", row

    hit, pit = {}, {}
    for where, row in daily("hitting", ["PLAYER ID", "FIRST NAME", "LAST NAME"] + HIT):
        pid = find(row, where)
        if pid:
            t = hit.setdefault(pid, dict.fromkeys(HIT, 0))
            v = {c: number(row, c, where) for c in HIT}
            if v["H"] > v["AB"] or v["2B"] + v["3B"] + v["HR"] > v["H"]:
                errors.append(f"{where}: more hits than at-bats, or more extra-base hits than hits")
            for c in HIT:
                t[c] += v[c]
    for where, row in daily("pitching", ["PLAYER ID", "FIRST NAME", "LAST NAME", "IP"] + PIT):
        pid = find(row, where)
        if pid:
            t = pit.setdefault(pid, dict.fromkeys(PIT + ["OUTS"], 0))
            t["OUTS"] += outs(row["IP"], where)
            for c in PIT:
                t[c] += number(row, c, where)

    _, teams = read(os.path.join(DATA, "standings2027.csv"))
    table = {t["TEAM"].lower(): {"DIVISION": t["DIVISION"], "TEAM": t["TEAM"],
                                 **dict.fromkeys(["W", "L", "T", "PTS", "RS", "RA"], 0)} for t in teams}
    for where, row in daily("games", ["TEAM 1", "RUNS 1", "TEAM 2", "RUNS 2"]):
        a, b = (table.get((row[c] or "").strip().lower()) for c in ("TEAM 1", "TEAM 2"))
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
