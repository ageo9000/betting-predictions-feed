import csv
import io
import json
import os
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus
import requests
from bs4 import BeautifulSoup
from curl_cffi import requests as cffi_requests

ODDS_API_SPORTS = {
    # --- Top 5 Ευρωπαϊκά ---
    "Premier League": "soccer_epl",
    "La Liga": "soccer_spain_la_liga",
    "Serie A": "soccer_italy_serie_a",
    "Bundesliga": "soccer_germany_bundesliga",
    "Ligue 1": "soccer_france_ligue_one",
    # --- Ελλάδα & Ευρώπη ---
    "Super League Ελλάδα": "soccer_greece_super_league",
    "Champions League": "soccer_uefa_champs_league",
    "Europa League": "soccer_uefa_europa_league",
    "Conference League": "soccer_uefa_europa_conference_league",
    # --- 7 Επιπλέον Ευρωπαϊκά Πρωταθλήματα ---
    "Belgian Pro League": "soccer_belgium_first_div",
    "Eredivisie": "soccer_netherlands_eredivisie",
    "Primeira Liga": "soccer_portugal_primeira_liga",
    "Scottish Premiership": "soccer_spl",
    "Eliteserien": "soccer_norway_eliteserien",
    "Superliga Δανίας": "soccer_denmark_superliga",
    "Allsvenskan": "soccer_sweden_allsvenskan",
}

FOOTBALL_DATA_LEAGUES = {
    "Premier League": ("main", "E0"),
    "La Liga": ("main", "SP1"),
    "Serie A": ("main", "I1"),
    "Bundesliga": ("main", "D1"),
    "Ligue 1": ("main", "F1"),
    "Super League Ελλάδα": ("main", "G1"),
    "Belgian Pro League": ("main", "B1"),
    "Eredivisie": ("main", "N1"),
    "Primeira Liga": ("main", "P1"),
    "Scottish Premiership": ("main", "SC0"),
    "Eliteserien": ("new", "NOR"),
    "Superliga Δανίας": ("new", "DNK"),
    "Allsvenskan": ("new", "SWE"),
}

TEAM_KEYWORDS = {
    "manchester united": ["man utd", "man united", "manchester utd", "manchester united"],
    "manchester city": ["man city", "manchester city"],
    "tottenham hotspur": ["tottenham", "spurs"],
    "wolverhampton wanderers": ["wolves", "wolverhampton"],
    "nottingham forest": ["nottm forest", "nottingham forest", "forest"],
    "newcastle united": ["newcastle"],
    "west ham united": ["west ham"],
    "brighton and hove albion": ["brighton"],
    "paris saint germain": ["psg", "paris sg", "paris saint-germain", "paris saint germain"],
    "inter milan": ["inter", "inter milan", "internazionale"],
    "ac milan": ["ac milan", "milan"],
    "atletico madrid": ["atletico", "atletico madrid", "atl. madrid", "ath madrid"],
    "athletic bilbao": ["ath bilbao", "athletic bilbao", "athletic club"],
    "bayern munich": ["bayern", "bayern munich"],
    "borussia dortmund": ["dortmund", "borussia dortmund"],
    "olympiacos piraeus": ["olympiacos", "olympiakos"],
    "aek athens": ["aek", "aek athens"],
    "paok salonika": ["paok"],
    "panathinaikos": ["panathinaikos"],
    "aris thessaloniki": ["aris"],
    "asteras tripolis": ["asteras"],
    "ofi crete": ["ofi"],
    "atromitos": ["atromitos"],
    "club brugge": ["club brugge"],
    "cercle brugge": ["cercle brugge"],
    "union saint gilloise": ["union sg", "st gilloise", "union saint gilloise"],
    "rsc anderlecht": ["anderlecht"],
    "psv eindhoven": ["psv", "psv eindhoven"],
    "feyenoord rotterdam": ["feyenoord"],
    "az alkmaar": ["az alkmaar", "alkmaar"],
    "sporting cp": ["sporting", "sporting cp", "sporting lisbon"],
    "sl benfica": ["benfica"],
    "fc porto": ["porto"],
    "sc braga": ["braga"],
    "glasgow rangers": ["rangers"],
    "celtic glasgow": ["celtic"],
    "bodo glimt": ["bodo glimt", "bodo/glimt", "glimt"],
    "fc copenhagen": ["copenhagen", "kobenhavn", "fc copenhagen"],
    "fc midtjylland": ["midtjylland"],
    "malmo ff": ["malmo", "malmo ff", "malmö"],
    "aik stockholm": ["aik", "aik solna", "aik stockholm"],
    "djurgardens if": ["djurgarden", "djurgardens", "djurgården"],
    "hammarby if": ["hammarby"],
    "ifk goteborg": ["goteborg", "ifk goteborg", "göteborg"],
    "bk hacken": ["hacken", "bk hacken", "häcken"],
}


def normalize_text(text: str) -> str:
    clean = re.sub(r"[^a-z0-9\s]", " ", text.lower())
    return re.sub(r"\s+", " ", clean).strip()


def get_team_search_terms(team_name: str):
    norm = normalize_text(team_name)
    for canonical, aliases in TEAM_KEYWORDS.items():
        if norm == canonical or norm in aliases:
            return aliases
    words = [
        w for w in norm.split()
        if w not in {"fc", "cf", "ac", "sc", "afc", "rc", "cd", "ud", "sv", "vfb", "fsv", "if", "bk", "ff"}
    ]
    terms = [norm]
    if words:
        short = " ".join(words)
        if short not in terms:
            terms.append(short)
        longest = max(words, key=len)
        if len(longest) >= 5 and longest not in terms:
            terms.append(longest)
    return terms


def team_matches(csv_team: str, search_terms) -> bool:
    norm_csv = normalize_text(csv_team)
    return any(t == norm_csv or t in norm_csv or norm_csv in t for t in search_terms if len(t) >= 3)


def parse_csv_date(raw_date: str):
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw_date.strip(), fmt)
        except ValueError:
            continue
    return None


def safe_int(val):
    if val is None:
        return None
    s = str(val).strip()
    return int(s) if s.isdigit() else None


def get_recent_seasons():
    now = datetime.now(timezone.utc)
    start_year = now.year if now.month >= 7 else now.year - 1
    return [f"{str(y)[-2:]}{str(y + 1)[-2:]}" for y in range(start_year, start_year - 4, -1)]


def compute_odds_model_pick(market_avg):
    avg_1 = market_avg.get("1", 9.9)
    avg_2 = market_avg.get("2", 9.9)
    avg_o25 = market_avg.get("Over 2.5", 9.9)
    if avg_1 <= 1.85:
        return "Τελικό Αποτέλεσμα", "1"
    if avg_2 <= 1.85:
        return "Τελικό Αποτέλεσμα", "2"
    if avg_o25 <= 1.85:
        return "Over/Under 2.5", "Over 2.5"
    return ("Τελικό Αποτέλεσμα", "1") if avg_1 <= avg_2 else ("Τελικό Αποτέλεσμα", "2")


def load_existing_payload(path="predictions.json"):
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"[WARN] Could not read existing {path}: {e}")
        return None


def should_refresh_odds(existing_payload, now_utc):
    if not existing_payload or not existing_payload.get("predictions"):
        return True
    last_str = existing_payload.get("odds_updated_at")
    if not last_str:
        return True
    try:
        last_dt = datetime.fromisoformat(last_str.replace("Z", "+00:00"))
        # Ανανεώνουμε αποδόσεις αν πέρασαν τουλάχιστον 44 ώρες (~κάθε 2η μέρα)
        return (now_utc - last_dt) >= timedelta(hours=44)
    except Exception:
        return True


def load_cached_games(existing_payload, now_utc):
    today_str = now_utc.strftime("%Y-%m-%d")
    cached_games = []
    for p in existing_payload.get("predictions", []):
        if p.get("match_date", "") < today_str:
            continue
        all_odds = p.get("all_odds") or {}
        betsson_odds = all_odds.get("betsson") or {}
        market_avg = all_odds.get("market_avg") or {}
        # Fallback αν το προηγούμενο JSON δεν είχε ακόμα το πεδίο all_odds
        if not betsson_odds and p.get("bookmakers", {}).get("betsson", {}).get("odds") is not None:
            betsson_odds = {p["pick"]: p["bookmakers"]["betsson"]["odds"]}
        if not market_avg and p.get("bookmakers", {}).get("market_avg", {}).get("odds") is not None:
            market_avg = {p["pick"]: p["bookmakers"]["market_avg"]["odds"]}

        cached_games.append({
            "match_date": p["match_date"],
            "kickoff_time": p["kickoff_time"],
            "league": p["league"],
            "home_team": p["home_team"],
            "away_team": p["away_team"],
            "betsson_odds": betsson_odds,
            "market_avg_odds": market_avg,
            "odds_model_pick": compute_odds_model_pick(market_avg) if market_avg else (p["market"], p["pick"]),
        })
    return cached_games


def get_active_sport_keys(api_key: str):
    """Δωρεάν endpoint (0 credits): επιστρέφει μόνο τις ενεργές λίγκες."""
    url = f"https://api.the-odds-api.com/v4/sports/?apiKey={api_key}"
    try:
        r = requests.get(url, timeout=15)
        if r.status_code == 200:
            active = {s["key"] for s in r.json() if s.get("active")}
            print(f"[INFO] Active sports check (0 credits): {len(active)} total active sports")
            return active
    except Exception as e:
        print(f"[WARN] Active sports check failed, falling back to all configured leagues: {e}")
    return set(ODDS_API_SPORTS.values())


def fetch_upcoming_games_from_odds_api():
    api_key = os.environ.get("ODDS_API_KEY", "").strip()
    games = []
    if not api_key:
        print("[WARN] No ODDS_API_KEY set!")
        return games

    active_keys = get_active_sport_keys(api_key)
    now_utc = datetime.now(timezone.utc)
    cutoff_utc = now_utc + timedelta(days=7)

    for league, sport_key in ODDS_API_SPORTS.items():
        if sport_key not in active_keys:
            print(f"[SKIP] {league} ({sport_key}) is currently inactive (0 credits spent)")
            continue

        url = (
            f"https://api.the-odds-api.com/v4/sports/{sport_key}/odds/"
            f"?apiKey={api_key}&regions=eu&markets=h2h,totals&oddsFormat=decimal"
        )
        try:
            r = requests.get(url, timeout=15)
            remaining = r.headers.get("x-requests-remaining", "?")
            print(f"[DEBUG] Odds API {league} -> Status: {r.status_code} (Remaining credits: {remaining})")
            if r.status_code != 200:
                continue
            for game in r.json():
                commence_str = game.get("commence_time", "")
                if not commence_str:
                    continue
                commence_dt = datetime.fromisoformat(commence_str.replace("Z", "+00:00"))
                if commence_dt > cutoff_utc:
                    continue

                home_team, away_team = game["home_team"], game["away_team"]
                betsson_odds = {}
                all_prices = {"1": [], "X": [], "2": [], "Over 2.5": [], "Under 2.5": []}

                for bk in game.get("bookmakers", []):
                    is_betsson = "betsson" in bk["key"].lower()
                    for m in bk.get("markets", []):
                        for out in m.get("outcomes", []):
                            name, price = out["name"].lower(), out["price"]
                            pick_code = None
                            if m["key"] == "h2h":
                                if name == home_team.lower():
                                    pick_code = "1"
                                elif name == away_team.lower():
                                    pick_code = "2"
                                elif "draw" in name:
                                    pick_code = "X"
                            elif m["key"] == "totals" and out.get("point") == 2.5:
                                pick_code = "Over 2.5" if "over" in name else ("Under 2.5" if "under" in name else None)
                            if pick_code:
                                all_prices[pick_code].append(price)
                                if is_betsson:
                                    betsson_odds[pick_code] = price

                market_avg = {k: round(sum(v) / len(v), 2) for k, v in all_prices.items() if v}

                games.append({
                    "match_date": commence_dt.strftime("%Y-%m-%d"),
                    "kickoff_time": commence_dt.strftime("%H:%M"),
                    "league": league,
                    "home_team": home_team,
                    "away_team": away_team,
                    "betsson_odds": betsson_odds,
                    "market_avg_odds": market_avg,
                    "odds_model_pick": compute_odds_model_pick(market_avg),
                })
        except Exception as e:
            print(f"[WARN] Odds API error for {league}: {e}")

    print(f"[INFO] Total upcoming games from Odds API: {len(games)}")
    return games


def load_league_history(leagues_needed):
    history_by_league = {}
    seasons = get_recent_seasons()
    now = datetime.now(timezone.utc)
    season_start_dt = datetime(now.year if now.month >= 7 else now.year - 1, 7, 1)

    for league in leagues_needed:
        cfg = FOOTBALL_DATA_LEAGUES.get(league)
        if not cfg:
            continue
        kind, code = cfg
        matches = []

        if kind == "main":
            url_pairs = [(f"https://www.football-data.co.uk/mmz4281/{s}/{code}.csv", idx == 0) for idx, s in enumerate(seasons)]
        else:
            url_pairs = [(f"https://www.football-data.co.uk/new/{code}.csv", None)]

        for url, is_curr_flag in url_pairs:
            try:
                r = requests.get(url, timeout=15)
                if r.status_code != 200 or not r.text.strip():
                    continue
                text = r.content.decode("utf-8-sig", errors="ignore")
                reader = csv.DictReader(io.StringIO(text))
                for row in reader:
                    raw_date = row.get("Date") or ""
                    home = (row.get("HomeTeam") or row.get("Home") or "").strip()
                    away = (row.get("AwayTeam") or row.get("Away") or "").strip()
                    hg = safe_int(row.get("FTHG") or row.get("HG"))
                    ag = safe_int(row.get("FTAG") or row.get("AG"))
                    if not (raw_date and home and away and hg is not None and ag is not None):
                        continue
                    dt = parse_csv_date(raw_date)
                    if not dt:
                        continue
                    is_current = is_curr_flag if is_curr_flag is not None else (dt >= season_start_dt)
                    matches.append({
                        "dt": dt,
                        "date": dt.strftime("%Y-%m-%d"),
                        "home": home,
                        "away": away,
                        "hg": hg,
                        "ag": ag,
                        "hc": safe_int(row.get("HC")),
                        "ac": safe_int(row.get("AC")),
                        "hy": safe_int(row.get("HY")),
                        "ay": safe_int(row.get("AY")),
                        "is_current": is_current,
                    })
            except Exception as e:
                print(f"[WARN] CSV error for {url}: {e}")

        matches.sort(key=lambda m: m["dt"], reverse=True)
        history_by_league[league] = matches
        print(f"[INFO] History loaded for {league}: {len(matches)} matches")

    return history_by_league


def compute_standings(history_by_league):
    standings_by_league = {}
    for league, matches in history_by_league.items():
        table = {}
        for m in matches:
            if not m["is_current"]:
                continue
            for side in (m["home"], m["away"]):
                if side not in table:
                    table[side] = {"team": side, "played": 0, "won": 0, "drawn": 0, "lost": 0, "gf": 0, "ga": 0, "pts": 0}
            h, a = table[m["home"]], table[m["away"]]
            h["played"] += 1
            a["played"] += 1
            h["gf"] += m["hg"]
            h["ga"] += m["ag"]
            a["gf"] += m["ag"]
            a["ga"] += m["hg"]
            if m["hg"] > m["ag"]:
                h["won"] += 1
                h["pts"] += 3
                a["lost"] += 1
            elif m["ag"] > m["hg"]:
                a["won"] += 1
                a["pts"] += 3
                h["lost"] += 1
            else:
                h["drawn"] += 1
                a["drawn"] += 1
                h["pts"] += 1
                a["pts"] += 1

        if not table:
            continue
        rows = list(table.values())
        for r in rows:
            r["gd"] = r["gf"] - r["ga"]
        rows.sort(key=lambda r: (-r["pts"], -r["gd"], -r["gf"], r["team"]))
        for idx, r in enumerate(rows, start=1):
            r["rank"] = idx
        standings_by_league[league] = rows

    return standings_by_league


def find_team_rank(league: str, team_name: str, standings_by_league):
    rows = standings_by_league.get(league, [])
    if not rows:
        return None
    terms = get_team_search_terms(team_name)
    for r in rows:
        if team_matches(r["team"], terms):
            return r["rank"]
    return None


def compute_team_form(league: str, team_name: str, history_by_league):
    matches = history_by_league.get(league, [])
    if not matches:
        return None
    terms = get_team_search_terms(team_name)
    last5 = []
    gf_total = ga_total = over25 = gg = 0
    corners_vals = []
    cards_vals = []

    for m in matches:
        is_home = team_matches(m["home"], terms)
        is_away = team_matches(m["away"], terms)
        if not (is_home or is_away):
            continue

        tg = m["hg"] if is_home else m["ag"]
        og = m["ag"] if is_home else m["hg"]

        if len(last5) < 5:
            last5.append("W" if tg > og else ("L" if tg < og else "D"))
            gf_total += tg
            ga_total += og
            if tg + og >= 3:
                over25 += 1
            if tg > 0 and og > 0:
                gg += 1

        if m["hc"] is not None and m["ac"] is not None and len(corners_vals) < 10:
            corners_vals.append(m["hc"] if is_home else m["ac"])
        if m["hy"] is not None and m["ay"] is not None and len(cards_vals) < 10:
            cards_vals.append(m["hy"] if is_home else m["ay"])

        if len(last5) >= 5 and len(corners_vals) >= 10 and len(cards_vals) >= 10:
            break

    if not last5:
        return None

    n = len(last5)
    return {
        "last5": last5,
        "avg_gf": round(gf_total / n, 2),
        "avg_ga": round(ga_total / n, 2),
        "over25_pct": round((over25 / n) * 100),
        "gg_pct": round((gg / n) * 100),
        "avg_corners": round(sum(corners_vals) / len(corners_vals), 1) if corners_vals else None,
        "avg_cards": round(sum(cards_vals) / len(cards_vals), 1) if cards_vals else None,
    }


def compute_h2h(league: str, home_team: str, away_team: str, history_by_league):
    league_matches = history_by_league.get(league, [])
    if not league_matches:
        return None
    home_terms = get_team_search_terms(home_team)
    away_terms = get_team_search_terms(away_team)
    h2h_list = []

    for m in league_matches:
        h_is_home = team_matches(m["home"], home_terms) and team_matches(m["away"], away_terms)
        h_is_away = team_matches(m["home"], away_terms) and team_matches(m["away"], home_terms)
        if not (h_is_home or h_is_away):
            continue
        h2h_list.append((m, h_is_home))
        if len(h2h_list) >= 5:
            break

    if not h2h_list:
        return None

    home_wins = draws = away_wins = over25_count = gg_count = 0
    last_matches = []
    for m, h_is_home in h2h_list:
        hg, ag = m["hg"], m["ag"]
        if hg + ag >= 3:
            over25_count += 1
        if hg > 0 and ag > 0:
            gg_count += 1
        if hg == ag:
            draws += 1
        elif (h_is_home and hg > ag) or (not h_is_home and ag > hg):
            home_wins += 1
        else:
            away_wins += 1
        last_matches.append({"date": m["date"], "home": m["home"], "away": m["away"], "score": f"{hg}-{ag}"})

    return {
        "total": len(h2h_list),
        "home_wins": home_wins,
        "draws": draws,
        "away_wins": away_wins,
        "over25_count": over25_count,
        "gg_count": gg_count,
        "last_matches": last_matches,
    }


def extract_pick_from_block(block_text: str, home_terms, away_terms):
    low = block_text.lower()
    if "over 2.5" in low or "o2.5" in low or "over 2,5" in low:
        return "Over/Under 2.5", "Over 2.5"
    if "under 2.5" in low or "u2.5" in low or "under 2,5" in low:
        return "Over/Under 2.5", "Under 2.5"
    if "btts" in low or "both teams to score" in low or " gg " in f" {low} ":
        return "Goal/Goal", "GG"
    for t in home_terms:
        if f"{t} to win" in low or f"{t} win" in low:
            return "Τελικό Αποτέλεσμα", "1"
    for t in away_terms:
        if f"{t} to win" in low or f"{t} win" in low:
            return "Τελικό Αποτέλεσμα", "2"
    if "draw" in low or " x " in f" {low} ":
        return "Τελικό Αποτέλεσμα", "X"
    score_m = re.search(r"\b([0-5])\s*[-:]\s*([0-5])\b", low)
    if score_m:
        h_g, a_g = int(score_m.group(1)), int(score_m.group(2))
        return "Τελικό Αποτέλεσμα", ("1" if h_g > a_g else ("2" if a_g > h_g else "X"))
    m = re.search(r"\b(1|2|x)\b\s*$", low.strip())
    if m:
        return "Τελικό Αποτέλεσμα", m.group(1).upper()
    return None, None


def fetch_blocks(url: str, selectors: str):
    try:
        resp = cffi_requests.get(url, impersonate="chrome124", timeout=25)
        print(f"[DEBUG] {url} -> Status: {resp.status_code}, Chars: {len(resp.text)}")
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        return [
            " ".join(el.get_text(" ", strip=True).split())
            for el in soup.select(selectors)
            if 15 <= len(" ".join(el.get_text(" ", strip=True).split())) <= 450
        ]
    except Exception as e:
        print(f"[WARN] Failed to fetch {url}: {e}")
        return []


def match_sites_against_games(games, history_by_league, standings_by_league):
    site_blocks = {
        "FreeSuperTips": fetch_blocks(
            "https://www.freesupertips.com/free-football-betting-tips/",
            "article, .match-card, .tip-card, li, div[class*='match'], div[class*='tip']"
        ),
        "Vitibet": fetch_blocks(
            "https://www.vitibet.com/index.php?clanek=quicktips&sekce=fotbal&lang=en",
            "table tr"
        ),
        "BetClan": (
            fetch_blocks("https://www.betclan.com/todays-football-predictions/", "tr, .match-row, .prediction-item, div[class*='match']")
            + fetch_blocks("https://www.betclan.com/tomorrows-football-predictions/", "tr, .match-row, .prediction-item, div[class*='match']")
        ),
    }

    final_predictions = []
    for g in games:
        home_terms = get_team_search_terms(g["home_team"])
        away_terms = get_team_search_terms(g["away_team"])
        picks_map = {}

        for site_name, blocks in site_blocks.items():
            for blk in blocks:
                low_blk = normalize_text(blk)
                if any(t in low_blk for t in home_terms) and any(t in low_blk for t in away_terms):
                    market, pick = extract_pick_from_block(blk, home_terms, away_terms)
                    if market and pick:
                        picks_map.setdefault((market, pick), []).append(site_name)
                        break

        om_market, om_pick = g["odds_model_pick"]
        picks_map.setdefault((om_market, om_pick), []).append("Odds Model")

        best_pair, best_sources = max(picks_map.items(), key=lambda kv: len(kv[1]))
        market, pick = best_pair
        sources = list(dict.fromkeys(best_sources))
        sources_count = len(sources)
        confidence = "Υψηλή" if sources_count >= 3 else ("Μεσαία" if sources_count == 2 else "Value")

        home_form = compute_team_form(g["league"], g["home_team"], history_by_league)
        away_form = compute_team_form(g["league"], g["away_team"], history_by_league)

        match_corners = None
        match_cards = None
        if home_form and away_form:
            if home_form["avg_corners"] is not None and away_form["avg_corners"] is not None:
                match_corners = round(home_form["avg_corners"] + away_form["avg_corners"], 1)
            if home_form["avg_cards"] is not None and away_form["avg_cards"] is not None:
                match_cards = round(home_form["avg_cards"] + away_form["avg_cards"], 1)

        q_team = quote_plus(g["home_team"])
        norm_home = normalize_text(g["home_team"]).replace(" ", "-")
        norm_away = normalize_text(g["away_team"]).replace(" ", "-")

        final_predictions.append({
            "id": re.sub(r"[^a-z0-9\-]", "", f"{g['match_date']}-{norm_home}-{norm_away}-{pick}".lower().replace(" ", "-")),
            "match_date": g["match_date"],
            "kickoff_time": g["kickoff_time"],
            "league": g["league"],
            "home_team": g["home_team"],
            "away_team": g["away_team"],
            "home_rank": find_team_rank(g["league"], g["home_team"], standings_by_league),
            "away_rank": find_team_rank(g["league"], g["away_team"], standings_by_league),
            "market": market,
            "pick": pick,
            "sources": sources,
            "confidence": confidence,
            "short_analysis": f"Επιλογή από {sources_count} πηγή/ές ({', '.join(sources)}) για την αγορά {market}.",
            "h2h": compute_h2h(g["league"], g["home_team"], g["away_team"], history_by_league),
            "form": {"home": home_form, "away": away_form} if (home_form or away_form) else None,
            "stats": {
                "avg_total_corners": match_corners,
                "avg_total_cards": match_cards,
                "home_avg_corners": home_form["avg_corners"] if home_form else None,
                "away_avg_corners": away_form["avg_corners"] if away_form else None,
                "home_avg_cards": home_form["avg_cards"] if home_form else None,
                "away_avg_cards": away_form["avg_cards"] if away_form else None,
            },
            "all_odds": {
                "betsson": g["betsson_odds"],
                "market_avg": g["market_avg_odds"],
            },
            "bookmakers": {
                "betsson": {
                    "odds": g["betsson_odds"].get(pick),
                    "url": "https://www.betsson.gr/el/stoixima/podosfairo",
                },
                "market_avg": {
                    "odds": g["market_avg_odds"].get(pick),
                    "url": None,
                },
                "stoiximan": {
                    "odds": None,
                    "url": f"https://www.stoiximan.gr/search/?q={q_team}",
                },
                "pamestoixima": {
                    "odds": None,
                    "url": "https://www.pamestoixima.gr/sports/football",
                },
            },
        })

    final_predictions.sort(key=lambda x: (-len(x["sources"]), x["match_date"], x["kickoff_time"]))
    return final_predictions


def main():
    now_utc = datetime.now(timezone.utc)
    existing = load_existing_payload()

    if should_refresh_odds(existing, now_utc):
        print("[INFO] Refreshing fresh odds from The Odds API...")
        games = fetch_upcoming_games_from_odds_api()
        odds_updated_at = now_utc.isoformat()
    else:
        games = load_cached_games(existing, now_utc)
        odds_updated_at = existing.get("odds_updated_at", now_utc.isoformat())
        print(f"[INFO] Using cached odds ({len(games)} upcoming games) — 0 Odds API credits spent today!")
        if not games:
            print("[INFO] Cache has 0 upcoming games, fetching fresh from The Odds API...")
            games = fetch_upcoming_games_from_odds_api()
            odds_updated_at = now_utc.isoformat()

    leagues_needed = {g["league"] for g in games}
    history_by_league = load_league_history(leagues_needed)
    standings_by_league = compute_standings(history_by_league)
    predictions = match_sites_against_games(games, history_by_league, standings_by_league)

    payload = {
        "updated_at": now_utc.isoformat(),
        "odds_updated_at": odds_updated_at,
        "standings": standings_by_league,
        "predictions": predictions,
    }
    with open("predictions.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"[DONE] Saved {len(predictions)} predictions & {len(standings_by_league)} league standings.")


if __name__ == "__main__":
    main()
