// Reads GameChanger box score PDFs and writes them into the stats workbook.
// Used by converter.html. Nothing is sent anywhere; it all runs in the browser.
(function (root) {
  const BAT = ["AB", "R", "H", "RBI", "BB", "SO"];
  const PIT = ["IP", "H", "R", "ER", "BB", "SO", "HR"];
  const clean = s => String(s == null ? "" : s).replace(/\s+/g, " ").trim();
  const norm = s => clean(s).toLowerCase().replace(/[.'’]/g, "");
  const noSuffix = s => norm(s).replace(/ (jr|sr|ii|iii)$/, "");
  const teamKey = t => { const k = norm(t).replace(/^team /, ""); return k === "bowa" ? "bo" : k; };
  const outs = ip => { const [w, f] = String(ip).split("."); return Number(w) * 3 + Number(f || 0); };

  // Group the PDF's text into visual lines, top to bottom.
  async function readLines(pdfjs, data) {
    const doc = await pdfjs.getDocument({ data }).promise;
    const lines = [];
    for (let n = 1; n <= doc.numPages; n++) {
      const content = await (await doc.getPage(n)).getTextContent();
      const page = [];
      content.items.filter(i => i.str.trim()).sort((a, b) => b.transform[5] - a.transform[5]).forEach(i => {
        const y = i.transform[5];
        let line = page.find(l => Math.abs(l.y - y) < 3);
        if (!line) page.push(line = { y, items: [] });
        line.items.push({ x: i.transform[4], w: i.width, s: clean(i.str) });
      });
      page.forEach(l => l.items.sort((a, b) => a.x - b.x));
      lines.push(...page);
    }
    return lines;
  }

  function parseName(raw) {
    let s = clean(raw);
    const num = (s.match(/#(\d+)/) || [])[1] || "";
    s = s.replace(/\([^)]*\)/g, "").replace(/#\d+/, "");
    const cut = /…|\.\.\./.test(s);
    s = clean(s.replace(/…|\.\.\./g, ""));
    const m = s.match(/^(\S+) (.+)$/);
    return { text: s, initial: m ? m[1][0] : "", last: m ? m[2] : s, cut, num };
  }

  function sameName(short, full) {
    if (norm(short.initial) !== norm(full.initial)) return false;
    return short.cut ? norm(full.last).startsWith(norm(short.last)) : norm(short.last) === norm(full.last);
  }

  // Parses the notes under one table column: "2B: A Smith, B Jones 2, HR: ..."
  function parseNotes(text) {
    const notes = {};
    const parts = clean(text).split(/(?:^|[ ,])(2B|3B|HR|TB|HBP|SF|SAC|SB|CS|LOB|CI|PIK|E|W|L|SV|S|H|BS|P-S|WP|BF):/);
    for (let i = 1; i < parts.length; i += 2) {
      notes[parts[i]] = parts[i + 1].split(",").map(clean).filter(Boolean).map(e => {
        const m = e.match(/^(.*?)(?: (\d+))?$/);
        return { name: m[1], n: Number(m[2] || 1) };
      });
    }
    return notes;
  }

  function parseGame(lines) {
    const problems = [];
    const text = l => l.items.map(i => i.s).join(" ");
    const scoreAt = lines.findIndex(l => l.items.some(i => /^\d+ ?- ?\d+$/.test(i.s)));
    const bat = lines.findIndex(l => text(l) === "BATTING");
    const pit = lines.findIndex(l => text(l) === "PITCHING");
    if (scoreAt < 0 || bat < 0 || pit < 0) throw new Error("This does not look like a GameChanger box score.");
    const head = lines[scoreAt].items;
    const s = head.findIndex(i => /^\d+ ?- ?\d+$/.test(i.s));
    const names = [head.slice(0, s), head.slice(s + 1)].map(a => clean(a.map(i => i.s).join(" ")));
    const scores = head[s].s.split("-").map(Number);
    const date = (lines.map(text).join(" | ").match(/(January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, \d{4}/) || [""])[0];
    const teams = names.map((n, i) => ({ name: n.replace(/^Team /, ""), score: scores[i], players: [], batTotals: null, pitTotals: null, notes: "", pnotes: "" }));
    const SPLIT = 310;

    function section(from, to, cols, kind) {
      const header = lines.slice(from, to).find(l => l.items.some(i => i.s === cols[0]));
      [0, 1].forEach(side => {
        const inSide = i => (side === 0 ? i.x < SPLIT : i.x >= SPLIT);
        const heads = header.items.filter(inSide).filter(i => cols.includes(i.s));
        const centers = heads.map(h => h.x + h.w / 2);
        const firstX = heads[0].x - 12;
        let done = false;
        lines.slice(lines.indexOf(header) + 1, to).forEach(l => {
          const items = l.items.filter(inSide);
          if (!items.length) return;
          if (done) {
            const t = items.map(i => i.s).join(" ");
            if (!/Scorekeeping\. Stats/.test(t) && t.length > 2) teams[side][kind === "bat" ? "notes" : "pnotes"] += " " + t;
            return;
          }
          const label = clean(items.filter(i => i.x < firstX).map(i => i.s).join(" "));
          const values = {};
          items.filter(i => i.x >= firstX).forEach(i => {
            const c = i.x + i.w / 2;
            let best = 0;
            centers.forEach((x, k) => { if (Math.abs(x - c) < Math.abs(centers[best] - c)) best = k; });
            values[heads[best].s] = i.s;
          });
          if (!label || Object.keys(values).length < cols.length) return;
          if (label === "Totals") { teams[side][kind + "Totals"] = values; done = true; return; }
          const name = parseName(label);
          let p = teams[side].players.find(q => q.num && q.num === name.num && norm(q.name.initial) === norm(name.initial));
          if (!p) teams[side].players.push(p = { name, num: name.num });
          p[kind] = values;
        });
      });
    }
    section(bat, pit, BAT, "bat");
    section(pit, lines.length, PIT, "pit");

    teams.forEach((team, side) => {
      const where = "Team " + team.name;
      const notes = parseNotes(team.notes), pnotes = parseNotes(team.pnotes);
      // Footnotes spell out names that the tables cut off.
      const find = (entry, kind) => {
        const full = parseName(entry.name);
        const hits = team.players.filter(p => p[kind] && sameName(p.name, full));
        if (hits.length !== 1) { problems.push(`${where}: couldn't tell who "${entry.name}" is in the notes. Add that stat by hand.`); return null; }
        if (hits[0].name.cut) hits[0].fullName = full;
        return hits[0];
      };
      team.players.forEach(p => { if (p.bat) Object.assign(p.bat, { "2B": 0, "3B": 0, HR: 0, TB: 0 }); if (p.pit) Object.assign(p.pit, { W: 0, S: 0 }); });
      ["2B", "3B", "HR", "TB"].forEach(k => (notes[k] || []).forEach(e => { const p = find(e, "bat"); if (p) p.bat[k] = e.n; }));
      (notes.HBP || []).forEach(e => { const full = parseName(e.name); team.players.filter(p => sameName(p.name, full) && p.name.cut).forEach(p => p.fullName = full); });
      [["W", "W"], ["SV", "S"], ["S", "S"], ["L", null]].forEach(([label, col]) => (pnotes[label] || []).forEach(e => { const p = find(e, "pit"); if (p && col) p.pit[col] = 1; }));
      team.hasDecision = !!(pnotes.W || pnotes.L);
      (pnotes["P-S"] || []).forEach(e => { const full = parseName(e.name.replace(/ \d+-\d+$/, "")); team.players.filter(p => p.pit && sameName(p.name, full) && p.name.cut).forEach(p => p.fullName = full); });

      // Cross-checks against the report's own totals.
      const sum = (kind, col) => team.players.reduce((t, p) => t + (p[kind] ? (col === "IP" ? outs(p[kind].IP) : Number(p[kind][col])) : 0), 0);
      [["bat", "batting", ["AB", "R", "H", "RBI"]], ["pit", "pitching", ["IP", "H", "R", "BB", "SO"]]].forEach(([kind, word, cols]) => {
        const totals = team[kind + "Totals"];
        if (!totals) { problems.push(`${where}: no ${word} totals found, so ${word} could not be checked.`); return; }
        cols.forEach(c => {
          const want = c === "IP" ? outs(totals.IP) : Number(totals[c]);
          if (sum(kind, c) !== want) problems.push(`${where} ${word}: the players' ${c} don't add up to the report's total${c === "IP" ? "" : ` (${sum(kind, c)} vs ${want})`}.`);
        });
      });
      team.players.filter(p => p.bat).forEach(p => {
        const b = p.bat, tb = Number(b.H) + b["2B"] + 2 * b["3B"] + 3 * b.HR;
        if (b.TB !== tb) problems.push(`${where}: check 2B/3B/HR for ${(p.fullName || p.name).text} (total bases don't match).`);
      });
      if (team.batTotals && Number(team.batTotals.R) !== team.score) problems.push(`${where}: batting runs don't match the final score of ${team.score}.`);
      const other = teams[1 - side];
      ["H", "R"].forEach(c => {
        const allowed = team.players.reduce((t, p) => t + (p.pit ? Number(p.pit[c]) : 0), 0);
        if (other.batTotals && allowed !== Number(other.batTotals[c])) problems.push(`${where} pitchers allowed ${allowed} ${c}, but Team ${other.name} batting shows ${other.batTotals[c]}.`);
      });
    });
    if (teams[0].score !== teams[1].score && !teams.some(t => t.hasDecision)) problems.push("No winning or losing pitcher is listed. Add the W by hand if there was one.");
    return { key: `${date} ${teams[0].name} vs ${teams[1].name}`, date, teams, problems };
  }

  function match(player, team, roster) {
    const n = player.fullName || player.name;
    const test = exact => roster.filter(r => norm(r.first[0]) === norm(n.initial) &&
      (exact ? norm(r.last) === norm(n.last) : n.cut ? norm(r.last).startsWith(norm(n.last)) : noSuffix(r.last) === noSuffix(n.last)));
    let hits = test(true);
    if (!hits.length) hits = test(false);
    const onTeam = hits.filter(r => teamKey(r.team) === teamKey(team));
    if (onTeam.length === 1) return { id: onTeam[0].id };
    if (hits.length === 1) return { id: hits[0].id, note: `${n.text} matched to ${hits[0].first} ${hits[0].last}, who is listed on ${hits[0].team || "no team"}, not ${team}. Check it.` };
    return { id: null, note: `${team}: no single match for "${n.text}${n.cut ? "…" : ""}" (#${player.num || "?"}). Pick PLAYER_ID in Game_Entry.` };
  }

  const cellText = c => { const v = c.value; if (v == null) return ""; if (typeof v === "object") return clean(v.result != null ? v.result : v.richText ? v.richText.map(t => t.text).join("") : ""); return clean(v); };

  // Adds games to an ExcelJS workbook. A game already in it is replaced, never doubled.
  function addGames(book, games) {
    const list = book.getWorksheet("Player_List"), entry = book.getWorksheet("Game_Entry"), scores = book.getWorksheet("Scores");
    if (!list || !entry || !scores) throw new Error("That workbook is missing Player_List, Game_Entry or Scores.");
    const roster = [];
    list.eachRow((row, n) => {
      const r = { id: cellText(row.getCell(1)), first: cellText(row.getCell(2)), last: cellText(row.getCell(3)), team: cellText(row.getCell(4)) };
      if (n > 1 && r.id && r.first && r.last) roster.push({ ...r, id: Number(r.id) });
    });
    const inputs = [1, 6, 7, 8, 9, 10, 11, 12, 14, 15, 16, 17, 18, 19, 20, 23, 24];
    entry.getCell("W1").value = "NAME ON REPORT";
    entry.getCell("X1").value = "GAME";
    entry.getColumn(23).width = 24;
    entry.getColumn(24).width = 40;
    const report = [];
    book.calcProperties.fullCalcOnLoad = true;
    games.forEach(game => {
      const notes = [...game.problems];
      for (let n = 2; n <= entry.rowCount; n++)
        if (cellText(entry.getCell(n, 24)) === game.key) inputs.forEach(c => entry.getCell(n, c).value = null);
      let row = 2;
      const nextRow = () => { while (inputs.some(c => cellText(entry.getCell(row, c)) !== "")) row++; return row; };
      let count = 0;
      game.teams.forEach(team => team.players.forEach(p => {
        const m = match(p, team.name, roster);
        const n = nextRow(), put = (c, v) => entry.getCell(n, c).value = v;
        if (m.note) notes.push(`Row ${n}: ${m.note}`);
        // Yellow = Nick needs to look at this row.
        entry.getCell(n, 1).style = { ...entry.getCell(n, 1).style, fill: m.note ? { type: "pattern", pattern: "solid", fgColor: { argb: "FFFFFF00" } } : { type: "pattern", pattern: "none" } };
        if (m.id != null) put(1, m.id);
        else put(1, null);
        [2, 3, 4].forEach((c, i) => {
          const cell = entry.getCell(n, c);
          if (!cell.value) cell.value = { formula: `IFERROR(VLOOKUP($A${n},Player_List!$A:$D,${i + 2},FALSE),"")` };
        });
        put(5, 2027);
        if (p.bat) ["AB", "H", "R", "RBI", "2B", "3B", "HR"].forEach((k, i) => put(6 + i, Number(p.bat[k])));
        if (p.pit) [p.pit.IP, p.pit.SO, p.pit.W, p.pit.S, p.pit.BB, p.pit.R, p.pit.H].forEach((v, i) => put(14 + i, Number(v)));
        const name = p.fullName || p.name;
        put(23, `${name.text}${name.cut ? "…" : ""} (${team.name})`);
        put(24, game.key);
        count++;
      }));
      let s = 2;
      while (cellText(scores.getCell(s, 1)) !== "" && cellText(scores.getCell(s, 6)) !== game.key) s++;
      const [a, b] = game.teams;
      [a.name, a.score, b.name, b.score].forEach((v, i) => scores.getCell(s, i + 1).value = v);
      scores.getCell(s, 6).value = game.key;
      report.push({ key: game.key, score: `${a.name} ${a.score}, ${b.name} ${b.score}`, players: count, notes });
    });
    return report;
  }

  const api = { readLines, parseGame, addGames };
  if (typeof module !== "undefined") module.exports = api;
  else root.BoxScore = api;
})(this);
