import csv
import io
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus
import requests
from bs4 import BeautifulSoup
from curl_cffi import requests as cffi_requests

ODDS_API_SPORTS = {
    # --- Αγγλία (Β' - Ε' Κατηγορία) ---
    "Championship": "soccer_efl_champ",
    "League One": "soccer_england_league1",
    "League Two": "soccer_england_league2",
    "National League": "soccer_england_national_league",
    # --- Β' Κατηγορίες Top 4 Ευρώπης ---
    "2. Bundesliga": "soccer_germany_bundesliga2",
    "Serie B": "soccer_italy_serie_b",
    "La Liga 2": "soccer_spain_segunda_division",
    "Ligue 2": "soccer_france_ligue_two",
    # --- Επιπλέον Ευρωπαϊκά & Διεθνή ---
    "Austrian Bundesliga": "soccer_austria_bundesliga",
    "Swiss Super League": "soccer_switzerland_superleague",
    "Turkish Super Lig": "soccer_turkey_super_league",
    "Brasileirão": "soccer_brazil_campeonato",
}

# --- OddsPapi (6η-7η Κατηγορία Αγγλίας) ---
ODDSPAPI_TARGET_LEAGUES = {
    "National League North": ["national league north"],
    "National League South": ["national league south"],
    "Northern Premier": ["northern premier"],
    "Southern League Premier": ["southern football league", "southern league premier"],
    "Isthmian Premier": ["isthmian football league", "isthmian premier"],
}

FOOTBALL_DATA_LEAGUES = {
    "Championship": ("main", "E1"),
    "League One": ("main", "E2"),
    "League Two": ("main", "E3"),
    "National League": ("main", "EC"),
    "2. Bundesliga": ("main", "D2"),
    "Serie B": ("main", "I2"),
    "La Liga 2": ("main", "SP2"),
    "Ligue 2": ("main", "F2"),
    "Turkish Super Lig": ("main", "T1"),
    "Austrian Bundesliga": ("new", "AUT"),
    "Swiss Super League": ("new", "SWZ"),
    "Brasileirão": ("new", "BRA"),
}

# --- FootballWebPages (Αποτελέσματα τρέχουσας σεζόν για 6η-7η Κατηγορία Αγγλίας) ---
FWP_NON_LEAGUE = {
    "National League North": ["national-league-north"],
    "National League South": ["national-league-south"],
    "Isthmian Premier": ["isthmian-football-league-premier-division"],
    "Northern Premier": ["northern-premier-league-premier-division"],
    "Southern League Premier": [
        "southern-football-league-premier-central",
        "southern-football-league-premier-south",
    ],
}

SPORTSGAMBLER_INJURY_URLS = {
    "Championship": "https://www.sportsgambler.com/injuries/football/england-championship/",
    "2. Bundesliga": "https://www.sportsgambler.com/injuries/football/germany-2-bundesliga/",
    "Serie B": "https://www.sportsgambler.com/injuries/football/italy-serie-b/",
    "La Liga 2": "https://www.sportsgambler.com/injuries/football/spain-segunda-division/",
    "Ligue 2": "https://www.sportsgambler.com/injuries/football/france-ligue-2/",
    "Turkish Super Lig": "https://www.sportsgambler.com/injuries/football/turkey-super-lig/",
}

RSS_FEEDS = [
    ("BBC Sport", "https://feeds.bbci.co.uk/sport/football/rss.xml"),
    ("Sky Sports", "https://www.skysports.com/rss/12040"),
]

GREEK_MONTHS = {
    1: "Ιανουάριο", 2: "Φεβρουάριο", 3: "Μάρτιο", 4: "Απρίλιο",
    5: "Μάιο", 6: "Ιούνιο", 7: "Ιούλιο", 8: "Αύγουστο",
    9: "Σεπτέμβριο", 10: "Οκτώβριο", 11: "Νοέμβριο", 12: "Δεκέμβριο",
}

LEAGUE_DEFAULT_COORDS = {
    "Championship": (52.49, -1.89),
    "League One": (52.49, -1.89),
    "League Two": (52.49, -1.89),
    "National League": (52.49, -1.89),
    "National League North": (53.48, -2.24),
    "National League South": (51.51, -0.13),
    "Northern Premier": (53.48, -2.24),
    "Southern League Premier": (51.51, -0.13),
    "Isthmian Premier": (51.51, -0.13),
    "2. Bundesliga": (51.16, 10.45),
    "Serie B": (44.49, 11.34),
    "La Liga 2": (40.42, -3.70),
    "Ligue 2": (47.32, 5.04),
    "Austrian Bundesliga": (48.21, 16.37),
    "Swiss Super League": (47.37, 8.54),
    "Turkish Super Lig": (41.01, 28.98),
    "Brasileirão": (-23.55, -46.63),
}

TEAM_CITY_COORDS = {
    "leeds": (53.80, -1.55),
    "sheffield": (53.38, -1.47),
    "sunderland": (54.91, -1.38),
    "middlesbrough": (54.57, -1.23),
    "birmingham": (52.49, -1.89),
    "bristol": (51.45, -2.59),
    "cardiff": (51.48, -3.18),
    "swansea": (51.62, -3.94),
    "norwich": (52.63, 1.30),
    "watford": (51.65, -0.39),
    "millwall": (51.49, -0.05),
    "qpr": (51.51, -0.23),
    "hamburg": (53.55, 9.99),
    "schalke": (51.55, 7.07),
    "koln": (50.94, 6.96),
    "hertha": (52.52, 13.40),
    "palermo": (38.12, 13.36),
    "bari": (41.12, 16.87),
    "sampdoria": (44.41, 8.93),
    "galatasaray": (41.01, 28.98),
    "fenerbahce": (41.01, 28.98),
    "besiktas": (41.01, 28.98),
    "salzburg": (47.81, 13.05),
    "rapid": (48.21, 16.37),
    "basel": (47.56, 7.59),
    "zurich": (47.37, 8.54),
    "flamengo": (-22.91, -43.17),
    "palmeiras": (-23.55, -46.63),
}

TEAM_KEYWORDS = {
    "queens park rangers": ["qpr", "queens park rangers"],
    "west bromwich albion": ["west brom", "west bromwich"],
    "sheffield united": ["sheffield utd", "sheffield united"],
    "sheffield wednesday": ["sheffield wed", "sheffield wednesday"],
    "blackburn rovers": ["blackburn"],
    "preston north end": ["preston"],
    "coventry city": ["coventry"],
    "stoke city": ["stoke"],
    "hull city": ["hull"],
    "derby county": ["derby"],
    "oxford united": ["oxford"],
    "plymouth argyle": ["plymouth"],
    "luton town": ["luton"],
    "birmingham city": ["birmingham"],
    "bolton wanderers": ["bolton"],
    "charlton athletic": ["charlton"],
    "huddersfield town": ["huddersfield"],
    "peterborough united": ["peterborough"],
    "rotherham united": ["rotherham"],
    "wigan athletic": ["wigan"],
    "wycombe wanderers": ["wycombe"],
    "notts county": ["notts county"],
    "mk dons": ["mk dons", "milton keynes dons"],
    "afc wimbledon": ["wimbledon", "afc wimbledon"],
    "forest green rovers": ["forest green"],
    "oldham athletic": ["oldham"],
    "southend united": ["southend"],
    "york city": ["york", "york city"],
    "rochdale": ["rochdale"],
    "hartlepool united": ["hartlepool"],
    "barnet": ["barnet"],
    "hamburger sv": ["hamburg", "hsv", "hamburger sv"],
    "fc schalke 04": ["schalke", "schalke 04"],
    "fc koln": ["koln", "fc koln", "cologne", "köln"],
    "hertha berlin": ["hertha", "hertha bsc", "hertha berlin"],
    "fortuna dusseldorf": ["dusseldorf", "fortuna dusseldorf", "düsseldorf"],
    "hannover 96": ["hannover"],
    "1 fc nurnberg": ["nurnberg", "nuremberg", "nürnberg"],
    "fc kaiserslautern": ["kaiserslautern"],
    "red bull salzburg": ["salzburg", "rb salzburg"],
    "sturm graz": ["sturm graz"],
    "rapid vienna": ["rapid wien", "rapid vienna"],
    "bsc young boys": ["young boys"],
    "fc basel": ["basel"],
    "fc zurich": ["zurich", "zürich"],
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
        if w not in {"fc", "cf", "ac", "sc", "afc", "rc", "cd", "ud", "sv", "vfb", "fsv", "if", "bk", "ff", "sk", "fk"}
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


def get_recent_seasons(num_seasons=20):
    now = datetime.now(timezone.utc)
    start_year = now.year if now.month >= 7 else now.year - 1
    return [f"{str(y)[-2:]}{str(y + 1)[-2:]}" for y in range(start_year, start_year - num_seasons, -1)]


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


def load_existing_payload(path="predictions_vB.json"):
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
    url = f"https://api.the-odds-api.com/v4/sports/?apiKey={api_key}"
    try:
        r = requests.get(url, timeout=15)
        if r.status_code == 200:
            active = {s["key"] for s in r.json() if s.get("active")}
            print(f"[INFO] Active sports check (0 credits): {len(active)} total active sports")
            return active
    except Exception as e:
        print(f"[WARN] Active sports check failed: {e}")
    return set(ODDS_API_SPORTS.values())


def fetch_upcoming_games_from_odds_api():
    api_key = (os.environ.get("ODDS_API_KEY_VB") or os.environ.get("ODDS_API_KEY") or "").strip()
    games = []
    if not api_key:
        print("[WARN] No ODDS_API_KEY_VB set!")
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

    print(f"[INFO] Total upcoming games from Odds API (vB): {len(games)}")
    return games


def fetch_upcoming_games_from_oddspapi():
    """Τραβάει 6η-7η κατηγορία Αγγλίας από OddsPapi v4 (ακόμα και χωρίς ανοιχτές αποδόσεις)."""
    api_key = (os.environ.get("ODDSPAPI_KEY") or "").strip()
    games = []
    if not api_key:
        print("[INFO] No ODDSPAPI_KEY set — skipping OddsPapi lower English leagues.")
        return games

    now_utc = datetime.now(timezone.utc)
    cutoff_utc = now_utc + timedelta(days=7)
    odds_cutoff_utc = now_utc + timedelta(hours=48)
    from_str = now_utc.strftime("%Y-%m-%d")
    to_str = cutoff_utc.strftime("%Y-%m-%d")

    try:
        t_url = f"https://api.oddspapi.io/v4/tournaments?sportId=10&apiKey={api_key}"
        tr = requests.get(t_url, timeout=20)
        print(f"[DEBUG] OddsPapi tournaments -> Status: {tr.status_code}")
        if tr.status_code != 200:
            return games

        tournaments = tr.json() if isinstance(tr.json(), list) else tr.json().get("data", [])
        t_id_to_name = {}
        for t in tournaments:
            t_name = normalize_text(str(t.get("tournamentName") or t.get("name") or ""))
            t_id = t.get("tournamentId") or t.get("id")
            if not t_id or not t_name:
                continue
            for display_name, patterns in ODDSPAPI_TARGET_LEAGUES.items():
                if any(p in t_name for p in patterns):
                    t_id_to_name[str(t_id)] = display_name
                    break

        print(f"[INFO] OddsPapi matched tournaments: {len(t_id_to_name)}")
        if not t_id_to_name:
            return games

        # Χωρίς hasOdds=true ώστε να φέρνει ΟΛΟΥΣ τους επερχόμενους αγώνες
        time.sleep(0.6)
        f_url = (
            f"https://api.oddspapi.io/v4/fixtures"
            f"?sportId=10&from={from_str}&to={to_str}&statusId=0&apiKey={api_key}"
        )
        fr = requests.get(f_url, timeout=25)
        print(f"[DEBUG] OddsPapi fixtures -> Status: {fr.status_code}")
        if fr.status_code != 200:
            print(f"[WARN] OddsPapi fixtures body: {fr.text[:200]}")
            return games

        fixtures = fr.json() if isinstance(fr.json(), list) else fr.json().get("data", [])
        matched_fixtures = [fx for fx in fixtures if str(fx.get("tournamentId")) in t_id_to_name]
        print(f"[INFO] OddsPapi matched fixtures in target leagues: {len(matched_fixtures)}")

        odds_calls = 0
        MAX_ODDS_CALLS = 12

        for fx in matched_fixtures:
            start_raw = fx.get("startTime") or ""
            if not start_raw:
                continue
            try:
                commence_dt = datetime.fromisoformat(str(start_raw).replace("Z", "+00:00"))
            except Exception:
                continue
            if commence_dt < now_utc or commence_dt > cutoff_utc:
                continue

            home_team = (fx.get("participant1Name") or "").strip()
            away_team = (fx.get("participant2Name") or "").strip()
            if not (home_team and away_team):
                continue

            league_name = t_id_to_name.get(str(fx.get("tournamentId")), "Non-League England")
            all_prices = {"1": [], "X": [], "2": [], "Over 2.5": [], "Under 2.5": []}
            betsson_odds = {}

            # Τραβάμε αποδόσεις ΜΟΝΟ αν έχει ανοίξει αποδόσεις (hasOdds) και είναι εντός 48h
            fixture_id = fx.get("fixtureId")
            has_odds = fx.get("hasOdds", True)
            if fixture_id and has_odds and commence_dt <= odds_cutoff_utc and odds_calls < MAX_ODDS_CALLS:
                time.sleep(0.35)
                o_url = f"https://api.oddspapi.io/v4/odds?fixtureId={fixture_id}&oddsFormat=decimal&apiKey={api_key}"
                try:
                    or_resp = requests.get(o_url, timeout=15)
                    odds_calls += 1
                    if or_resp.status_code == 200:
                        bk_odds = or_resp.json().get("bookmakerOdds") or {}
                        for bk_name, bk_data in bk_odds.items():
                            is_betsson = "betsson" in bk_name.lower()
                            markets = bk_data.get("markets", {}) if isinstance(bk_data, dict) else {}
                            for m_data in (markets.values() if isinstance(markets, dict) else []):
                                outcomes = m_data.get("outcomes", {}) if isinstance(m_data, dict) else {}
                                for out in (outcomes.values() if isinstance(outcomes, dict) else []):
                                    players = out.get("players", {}) if isinstance(out, dict) else {}
                                    for p_val in (players.values() if isinstance(players, dict) else [out]):
                                        price = p_val.get("price") if isinstance(p_val, dict) else None
                                        label = str(p_val.get("playerName") or out.get("outcomeName") or "").lower()
                                        if not isinstance(price, (int, float)) or price <= 1.0:
                                            continue
                                        pick_code = None
                                        if label in ("1", "home", home_team.lower()):
                                            pick_code = "1"
                                        elif label in ("2", "away", away_team.lower()):
                                            pick_code = "2"
                                        elif label in ("x", "draw"):
                                            pick_code = "X"
                                        elif "over 2.5" in label:
                                            pick_code = "Over 2.5"
                                        elif "under 2.5" in label:
                                            pick_code = "Under 2.5"
                                        if pick_code:
                                            all_prices[pick_code].append(float(price))
                                            if is_betsson:
                                                betsson_odds[pick_code] = round(float(price), 2)
                except Exception as oe:
                    print(f"[WARN] OddsPapi odds error for {fixture_id}: {oe}")

            market_avg = {k: round(sum(v) / len(v), 2) for k, v in all_prices.items() if v}
            games.append({
                "match_date": commence_dt.strftime("%Y-%m-%d"),
                "kickoff_time": commence_dt.strftime("%H:%M"),
                "league": league_name,
                "home_team": home_team,
                "away_team": away_team,
                "betsson_odds": betsson_odds,
                "market_avg_odds": market_avg,
                "odds_model_pick": compute_odds_model_pick(market_avg) if market_avg else ("Τελικό Αποτέλεσμα", "1"),
            })
    except Exception as e:
        print(f"[WARN] OddsPapi error: {e}")

    print(f"[INFO] Total upcoming games from OddsPapi: {len(games)}")
    return games


def merge_games_dedup(primary_games, secondary_games):
    seen = {
        (g["match_date"], normalize_text(g["home_team"]), normalize_text(g["away_team"]))
        for g in primary_games
    }
    merged = list(primary_games)
    for g in secondary_games:
        key = (g["match_date"], normalize_text(g["home_team"]), normalize_text(g["away_team"]))
        if key not in seen:
            seen.add(key)
            merged.append(g)
    return merged


# --- 1. SPORTSGAMBLER ΤΡΑΥΜΑΤΙΣΜΟΙ & ΤΙΜΩΡΗΜΕΝΟΙ ---
def load_injuries(leagues_needed):
    injuries_by_league = {}
    for league in leagues_needed:
        url = SPORTSGAMBLER_INJURY_URLS.get(league)
        if not url:
            continue
        try:
            resp = cffi_requests.get(url, impersonate="chrome124", timeout=20)
            print(f"[DEBUG] SportsGambler {league} -> Status: {resp.status_code}, Chars: {len(resp.text)}")
            if resp.status_code != 200:
                continue
            soup = BeautifulSoup(resp.text, "lxml")
            league_inj = {}
            for block in soup.select(".injuries-block, .team-injuries, .inj-container, div[class*='injur']"):
                h = block.find(["h2", "h3", "h4", "strong"])
                if not h:
                    continue
                t_name = h.get_text(" ", strip=True)
                players = []
                for row in block.select("tr, li, .inj-row"):
                    cells = [c.get_text(" ", strip=True) for c in row.select("td, span")]
                    p_name = next((c for c in cells if 3 <= len(c) <= 40), "")
                    if p_name and "player" not in p_name.lower() and "injury" not in p_name.lower():
                        players.append(p_name)
                if t_name and players:
                    league_inj[t_name] = list(dict.fromkeys(players))[:8]
            injuries_by_league[league] = league_inj
            print(f"[INFO] Injuries loaded for {league}: {len(league_inj)} teams")
        except Exception as e:
            print(f"[WARN] Injuries error for {league}: {e}")
    return injuries_by_league


def find_team_injuries(league: str, team_name: str, injuries_by_league):
    league_inj = injuries_by_league.get(league)
    if not league_inj:
        return []
    terms = get_team_search_terms(team_name)
    for t_name, players in league_inj.items():
        if team_matches(t_name, terms):
            return players
    return []


# --- 2. RSS ΕΙΔΗΣΕΙΣ ΑΓΩΝΑ ---
def load_rss_news():
    articles = []
    for source_name, url in RSS_FEEDS:
        try:
            r = requests.get(url, timeout=15)
            if r.status_code != 200:
                continue
            root = ET.fromstring(r.content)
            for item in root.findall(".//item")[:40]:
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                if title and link:
                    articles.append({
                        "title": title,
                        "norm_title": normalize_text(title),
                        "url": link,
                        "source": source_name,
                    })
        except Exception as e:
            print(f"[WARN] RSS error for {source_name}: {e}")
    print(f"[INFO] RSS news loaded: {len(articles)} headlines")
    return articles


def find_match_news(home_team: str, away_team: str, articles):
    h_terms = [t for t in get_team_search_terms(home_team) if len(t) >= 4]
    a_terms = [t for t in get_team_search_terms(away_team) if len(t) >= 4]
    matched = []
    for art in articles:
        nt = art["norm_title"]
        if any(t in nt for t in h_terms) or any(t in nt for t in a_terms):
            matched.append({"title": art["title"], "url": art["url"], "source": art["source"]})
            if len(matched) >= 2:
                break
    return matched


# --- 3. ΚΑΙΡΟΣ ΑΓΩΝΑ (OPEN-METEO API — ΔΩΡΕΑΝ, ΧΩΡΙΣ KEY) ---
def weather_code_to_greek(code):
    if code is None:
        return None, None
    if code == 0:
        return "☀️", "Αίθριος"
    if code in (1, 2, 3):
        return "⛅", "Νεφελώδης"
    if code in (45, 48):
        return "🌫️", "Ομίχλη"
    if code in (51, 53, 55, 61, 63, 65, 80, 81, 82):
        return "🌧️", "Βροχή"
    if code in (71, 73, 75, 77, 85, 86):
        return "❄️", "Χιόνι"
    if code in (95, 96, 99):
        return "⛈️", "Καταιγίδα"
    return "🌤️", "Μεταβλητός"


def get_match_coords(league: str, home_team: str):
    norm_h = normalize_text(home_team)
    for key, coords in TEAM_CITY_COORDS.items():
        if key in norm_h:
            return coords
    return LEAGUE_DEFAULT_COORDS.get(league, (52.49, -1.89))


def fetch_weather_cache(games):
    weather_cache = {}
    unique_coords = {get_match_coords(g["league"], g["home_team"]) for g in games}
    for lat, lon in unique_coords:
        url = (
            f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
            f"&daily=temperature_2m_max,precipitation_probability_max,windspeed_10m_max,weathercode"
            f"&timezone=UTC&forecast_days=8"
        )
        try:
            r = requests.get(url, timeout=10)
            if r.status_code != 200:
                continue
            daily = r.json().get("daily", {})
            dates = daily.get("time", [])
            temps = daily.get("temperature_2m_max", [])
            rains = daily.get("precipitation_probability_max", [])
            winds = daily.get("windspeed_10m_max", [])
            codes = daily.get("weathercode", [])
            by_date = {}
            for i, d in enumerate(dates):
                icon, desc = weather_code_to_greek(codes[i] if i < len(codes) else None)
                by_date[d] = {
                    "icon": icon,
                    "desc": desc,
                    "temp_c": round(temps[i]) if i < len(temps) and temps[i] is not None else None,
                    "rain_pct": rains[i] if i < len(rains) else None,
                    "wind_kmh": round(winds[i]) if i < len(winds) and winds[i] is not None else None,
                }
            weather_cache[(lat, lon)] = by_date
        except Exception as e:
            print(f"[WARN] Weather API error for ({lat},{lon}): {e}")
    print(f"[INFO] Weather forecast loaded for {len(weather_cache)} locations")
    return weather_cache


# --- 4. ΙΣΤΟΡΙΚΟ 20ΕΤΙΑΣ (FOOTBALL-DATA.CO.UK + FOOTBALLWEBPAGES NON-LEAGUE) ---
def get_season_month_slugs():
    """Επιστρέφει τους μήνες της τρέχουσας σεζόν από Αύγουστο μέχρι τον τρέχοντα μήνα."""
    all_months = [
        (8, "august"), (9, "september"), (10, "october"), (11, "november"),
        (12, "december"), (1, "january"), (2, "february"), (3, "march"),
        (4, "april"), (5, "may"),
    ]
    cur_m = datetime.now(timezone.utc).month
    slugs = []
    for m_num, m_name in all_months:
        slugs.append(m_name)
        if m_num == cur_m:
            break
    return slugs


def fetch_fwp_league_matches(league_slugs):
    """Τραβάει αποτελέσματα τρέχουσας σεζόν από footballwebpages.co.uk για Non-League Αγγλίας."""
    matches = []
    seen = set()
    months = get_season_month_slugs()

    for slug in league_slugs:
        slug_count = 0
        for mon in months:
            url = f"https://www.footballwebpages.co.uk/{slug}/fixtures-results/{mon}"
            try:
                resp = cffi_requests.get(url, impersonate="chrome124", timeout=20)
                if resp.status_code != 200:
                    print(f"[DEBUG] FWP {slug}/{mon} -> Status: {resp.status_code}")
                    continue
                soup = BeautifulSoup(resp.text, "lxml")
                for tr in soup.select("tr"):
                    tds = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
                    if len(tds) < 5 or tds[1].upper() != "FT":
                        continue

                    dt = parse_csv_date(tds[0])
                    if not dt:
                        continue

                    home = away = ""
                    hg = ag = None
                    if len(tds) >= 6 and tds[3].isdigit() and tds[4].isdigit():
                        home, hg, ag, away = tds[2], int(tds[3]), int(tds[4]), tds[5]
                    elif re.fullmatch(r"\d+\s*-\s*\d+", tds[3]):
                        hg_s, ag_s = re.split(r"\s*-\s*", tds[3])
                        home, hg, ag, away = tds[2], int(hg_s), int(ag_s), tds[4]
                    else:
                        continue

                    key = (dt.strftime("%Y-%m-%d"), home, away)
                    if key in seen:
                        continue
                    seen.add(key)
                    slug_count += 1

                    matches.append({
                        "dt": dt,
                        "date": dt.strftime("%Y-%m-%d"),
                        "home": home,
                        "away": away,
                        "hg": hg,
                        "ag": ag,
                        "hthg": None,
                        "htag": None,
                        "hc": None,
                        "ac": None,
                        "hy": None,
                        "ay": None,
                        "is_current": True,
                    })
            except Exception as e:
                print(f"[WARN] FWP error for {slug}/{mon}: {e}")
        print(f"[DEBUG] FWP {slug} -> {slug_count} matches")

    matches.sort(key=lambda m: m["dt"], reverse=True)
    return matches


def load_league_history(leagues_needed):
    history_by_league = {}
    seasons = get_recent_seasons(20)
    now = datetime.now(timezone.utc)
    season_start_dt = datetime(now.year if now.month >= 7 else now.year - 1, 7, 1)
    os.makedirs("csv_cache", exist_ok=True)

    for league in leagues_needed:
        cfg = FOOTBALL_DATA_LEAGUES.get(league)
        if not cfg:
            fwp_slugs = FWP_NON_LEAGUE.get(league)
            if fwp_slugs:
                fwp_matches = fetch_fwp_league_matches(fwp_slugs)
                if fwp_matches:
                    history_by_league[league] = fwp_matches
                    print(f"[INFO] FWP history loaded for {league}: {len(fwp_matches)} matches")
            continue

        kind, code = cfg
        matches = []

        if kind == "main":
            url_pairs = [
                (f"https://www.football-data.co.uk/mmz4281/{s}/{code}.csv", idx == 0, f"{s}_{code}.csv")
                for idx, s in enumerate(seasons)
            ]
        else:
            url_pairs = [(f"https://www.football-data.co.uk/new/{code}.csv", None, None)]

        for url, is_curr_flag, cache_name in url_pairs:
            try:
                text = None
                cache_path = os.path.join("csv_cache", cache_name) if (cache_name and is_curr_flag is False) else None

                if cache_path and os.path.exists(cache_path):
                    with open(cache_path, "r", encoding="utf-8", errors="ignore") as cf:
                        text = cf.read()
                else:
                    r = requests.get(url, timeout=15)
                    if r.status_code != 200 or not r.text.strip():
                        continue
                    text = r.content.decode("utf-8-sig", errors="ignore")
                    if cache_path:
                        with open(cache_path, "w", encoding="utf-8") as cf:
                            cf.write(text)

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
                        "hthg": safe_int(row.get("HTHG")),
                        "htag": safe_int(row.get("HTAG")),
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


def compute_h2h(league: str, home_team: str, away_team: str, match_date: str, history_by_league):
    league_matches = history_by_league.get(league, [])
    if not league_matches:
        return None
    home_terms = get_team_search_terms(home_team)
    away_terms = get_team_search_terms(away_team)
    target_month = int(match_date.split("-")[1])
    h2h_list = []

    for m in league_matches:
        h_is_home = team_matches(m["home"], home_terms) and team_matches(m["away"], away_terms)
        h_is_away = team_matches(m["home"], away_terms) and team_matches(m["away"], home_terms)
        if not (h_is_home or h_is_away):
            continue
        h2h_list.append((m, h_is_home))

    if not h2h_list:
        return None

    home_wins = draws = away_wins = over25_count = gg_count = 0
    ht_over05_count = ht_total = 0
    sm_wins = sm_draws = sm_losses = 0
    sm_over25 = sm_ht_over05 = sm_ht_total = 0
    last_matches = []

    for m, h_is_home in h2h_list:
        hg, ag = m["hg"], m["ag"]
        if hg + ag >= 3:
            over25_count += 1
        if hg > 0 and ag > 0:
            gg_count += 1
        if m.get("hthg") is not None and m.get("htag") is not None:
            ht_total += 1
            if m["hthg"] + m["htag"] >= 1:
                ht_over05_count += 1

        if hg == ag:
            draws += 1
        elif (h_is_home and hg > ag) or (not h_is_home and ag > hg):
            home_wins += 1
        else:
            away_wins += 1

        # Ίδιος μήνας & ίδιος γηπεδούχος (20ετία)
        if h_is_home and m["dt"].month == target_month:
            if hg > ag:
                sm_wins += 1
            elif hg == ag:
                sm_draws += 1
            else:
                sm_losses += 1
            if hg + ag >= 3:
                sm_over25 += 1
            if m.get("hthg") is not None and m.get("htag") is not None:
                sm_ht_total += 1
                if m["hthg"] + m["htag"] >= 1:
                    sm_ht_over05 += 1

        last_matches.append({"date": m["date"], "home": m["home"], "away": m["away"], "score": f"{hg}-{ag}"})

    total = len(h2h_list)
    dc_options = [("1X", home_wins + draws), ("X2", away_wins + draws), ("12", home_wins + away_wins)]
    best_dc, best_dc_hits = max(dc_options, key=lambda x: x[1])
    ht_over05_rec = ("ΝΑΙ" if (ht_over05_count / ht_total) >= 0.6 else "ΟΧΙ") if ht_total > 0 else None
    over25_rec = "ΝΑΙ" if (over25_count / total) >= 0.6 else "ΟΧΙ"

    sm_total = sm_wins + sm_draws + sm_losses
    same_month_home = {
        "month_name": GREEK_MONTHS.get(target_month, ""),
        "total": sm_total,
        "wins": sm_wins,
        "draws": sm_draws,
        "losses": sm_losses,
        "over25_count": sm_over25,
        "ht_over05_count": sm_ht_over05,
        "ht_total": sm_ht_total,
    } if sm_total > 0 else None

    return {
        "total": total,
        "home_wins": home_wins,
        "draws": draws,
        "away_wins": away_wins,
        "over25_count": over25_count,
        "gg_count": gg_count,
        "ht_over05_count": ht_over05_count,
        "ht_total": ht_total,
        "same_month_home": same_month_home,
        "suggestions": {
            "double_chance": best_dc,
            "double_chance_hits": f"{best_dc_hits}/{total}",
            "ht_over05": ht_over05_rec,
            "over25": over25_rec,
        },
        "last_matches": last_matches[:10],
    }


def extract_pick_from_block(block_text: str, home_terms, away_terms):
    low = block_text.lower()
    if any(k in low for k in ("over 2.5", "o2.5", "over 2,5", "ov 2.5", "+2.5")):
        return "Over/Under 2.5", "Over 2.5"
    if any(k in low for k in ("under 2.5", "u2.5", "under 2,5", "un 2.5", "-2.5")):
        return "Over/Under 2.5", "Under 2.5"
    if any(k in low for k in ("btts", "both teams to score", " gg ", "bts")):
        return "Goal/Goal", "GG"
    if "home win" in low or "home to win" in low:
        return "Τελικό Αποτέλεσμα", "1"
    if "away win" in low or "away to win" in low:
        return "Τελικό Αποτέλεσμα", "2"
    for t in home_terms:
        if f"{t} to win" in low or f"{t} win" in low:
            return "Τελικό Αποτέλεσμα", "1"
    for t in away_terms:
        if f"{t} to win" in low or f"{t} win" in low:
            return "Τελικό Αποτέλεσμα", "2"
    if "draw" in low:
        return "Τελικό Αποτέλεσμα", "X"
    score_m = re.search(r"\b([0-5])\s*[-:]\s*([0-5])\b", low)
    if score_m:
        h_g, a_g = int(score_m.group(1)), int(score_m.group(2))
        return "Τελικό Αποτέλεσμα", ("1" if h_g > a_g else ("2" if a_g > h_g else "X"))
    if re.search(r"\b(1x|10)\b", low):
        return "Τελικό Αποτέλεσμα", "1"
    if re.search(r"\b(x2|02)\b", low):
        return "Τελικό Αποτέλεσμα", "2"
    tail = low[len(low) // 2:]
    m = re.search(r"(?:^|\s)(1|2|x)(?:\s|$)", tail)
    if m:
        return "Τελικό Αποτέλεσμα", m.group(1).upper()
    return None, None


def fetch_blocks(url: str, selectors: str = "tr, li, article, a, div"):
    try:
        resp = cffi_requests.get(url, impersonate="chrome124", timeout=25)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        blocks = []
        seen = set()
        for el in soup.select(selectors):
            txt = " ".join(el.get_text(" ", strip=True).split())
            if 15 <= len(txt) <= 500 and txt not in seen:
                seen.add(txt)
                blocks.append(txt)
        print(f"[DEBUG] {url} -> Status: {resp.status_code}, Blocks: {len(blocks)}")
        return blocks
    except Exception as e:
        print(f"[WARN] Failed to fetch {url}: {e}")
        return []


def match_sites_against_games(games, history_by_league, standings_by_league, injuries_by_league, rss_articles, weather_cache):
    site_blocks = {
        "FreeSuperTips": fetch_blocks("https://www.freesupertips.com/free-football-betting-tips/"),
        "Statarea": fetch_blocks("https://www.statarea.com/predictions"),
        "Vitibet": fetch_blocks("https://www.vitibet.com/index.php?clanek=quicktips&sekce=fotbal&lang=en"),
        "Zulubet": fetch_blocks("https://www.zulubet.com/"),
        "BetClan": (
            fetch_blocks("https://www.betclan.com/todays-football-predictions/")
            + fetch_blocks("https://www.betclan.com/tomorrows-football-predictions/")
        ),
    }

    site_hit_counts = {name: 0 for name in site_blocks}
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
                        site_hit_counts[site_name] += 1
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

        home_inj = find_team_injuries(g["league"], g["home_team"], injuries_by_league)
        away_inj = find_team_injuries(g["league"], g["away_team"], injuries_by_league)
        coords = get_match_coords(g["league"], g["home_team"])
        match_weather = weather_cache.get(coords, {}).get(g["match_date"])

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
            "h2h": compute_h2h(g["league"], g["home_team"], g["away_team"], g["match_date"], history_by_league),
            "form": {"home": home_form, "away": away_form} if (home_form or away_form) else None,
            "stats": {
                "avg_total_corners": match_corners,
                "avg_total_cards": match_cards,
                "home_avg_corners": home_form["avg_corners"] if home_form else None,
                "away_avg_corners": away_form["avg_corners"] if away_form else None,
                "home_avg_cards": home_form["avg_cards"] if home_form else None,
                "away_avg_cards": away_form["avg_cards"] if away_form else None,
            },
            "xg": None,
            "injuries": {"home": home_inj, "away": away_inj} if (home_inj or away_inj) else None,
            "weather": match_weather,
            "news": find_match_news(g["home_team"], g["away_team"], rss_articles),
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

    print(f"[INFO] Site matches (vB): {site_hit_counts}")
    final_predictions.sort(key=lambda x: (-len(x["sources"]), x["match_date"], x["kickoff_time"]))
    return final_predictions


def main():
    now_utc = datetime.now(timezone.utc)
    existing = load_existing_payload()

    if should_refresh_odds(existing, now_utc):
        print("[INFO] Refreshing fresh odds from The Odds API + OddsPapi (vB)...")
        primary_games = fetch_upcoming_games_from_odds_api()
        secondary_games = fetch_upcoming_games_from_oddspapi()
        games = merge_games_dedup(primary_games, secondary_games)
        odds_updated_at = now_utc.isoformat()
    else:
        games = load_cached_games(existing, now_utc)
        odds_updated_at = existing.get("odds_updated_at", now_utc.isoformat())
        print(f"[INFO] Using cached odds ({len(games)} upcoming games) — 0 Odds API credits spent today!")
        if not games:
            print("[INFO] Cache has 0 upcoming games, fetching fresh from APIs (vB)...")
            primary_games = fetch_upcoming_games_from_odds_api()
            secondary_games = fetch_upcoming_games_from_oddspapi()
            games = merge_games_dedup(primary_games, secondary_games)
            odds_updated_at = now_utc.isoformat()

    leagues_needed = {g["league"] for g in games}
    history_by_league = load_league_history(leagues_needed)
    standings_by_league = compute_standings(history_by_league)
    injuries_by_league = load_injuries(leagues_needed)
    rss_articles = load_rss_news()
    weather_cache = fetch_weather_cache(games)

    predictions = match_sites_against_games(
        games, history_by_league, standings_by_league,
        injuries_by_league, rss_articles, weather_cache
    )

    payload = {
        "updated_at": now_utc.isoformat(),
        "odds_updated_at": odds_updated_at,
        "standings": standings_by_league,
        "predictions": predictions,
    }
    with open("predictions_vB.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"[DONE] Saved {len(predictions)} predictions & {len(standings_by_league)} league standings (vB).")


if __name__ == "__main__":
    main()
