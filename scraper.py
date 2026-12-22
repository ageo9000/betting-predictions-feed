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

TEAM_KEYWORDS = {
    # --- Top 5 ---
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
    "atletico madrid": ["atletico", "atletico madrid", "atl. madrid"],
    "bayern munich": ["bayern", "bayern munich"],
    "borussia dortmund": ["dortmund", "borussia dortmund"],
    # --- Ελλάδα ---
    "olympiacos piraeus": ["olympiacos", "olympiakos"],
    "aek athens": ["aek", "aek athens"],
    "paok salonika": ["paok"],
    "panathinaikos": ["panathinaikos"],
    "aris thessaloniki": ["aris"],
    "asteras tripolis": ["asteras"],
    "ofi crete": ["ofi"],
    "atromitos": ["atromitos"],
    # --- Βέλγιο, Ολλανδία, Πορτογαλία, Σκωτία, Νορβηγία, Δανία ---
    "club brugge": ["club brugge", "brugge"],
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
    "fc copenhagen": ["copenhagen", "kobenhavn"],
    "fc midtjylland": ["midtjylland"],
    # --- Σουηδία ---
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

    # Ανάγνωση από προβλεπόμενο σκορ (π.χ. 2-1, 2:0, 1-1) που έχουν Vitibet & BetClan
    score_m = re.search(r"\b([0-5])\s*[-:]\s*([0-5])\b", low)
    if score_m:
        h_goals, a_goals = int(score_m.group(1)), int(score_m.group(2))
        if h_goals > a_goals:
            return "Τελικό Αποτέλεσμα", "1"
        elif a_goals > h_goals:
            return "Τελικό Αποτέλεσμα", "2"
        else:
            return "Τελικό Αποτέλεσμα", "X"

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
        blocks = []
        for el in soup.select(selectors):
            txt = " ".join(el.get_text(" ", strip=True).split())
            if 15 <= len(txt) <= 450:
                blocks.append(txt)
        return blocks
    except Exception as e:
        print(f"[WARN] Failed to fetch {url}: {e}")
        return []


def fetch_upcoming_games_from_odds_api():
    api_key = os.environ.get("ODDS_API_KEY", "").strip()
    games = []
    if not api_key:
        print("[WARN] No ODDS_API_KEY set! Cannot fetch upcoming schedule.")
        return games

    now_utc = datetime.now(timezone.utc)
    cutoff_utc = now_utc + timedelta(days=7)

    for league, sport_key in ODDS_API_SPORTS.items():
        url = (
            f"https://api.the-odds-api.com/v4/sports/{sport_key}/odds/"
            f"?apiKey={api_key}&regions=eu,uk&markets=h2h,totals&oddsFormat=decimal"
        )
        try:
            r = requests.get(url, timeout=15)
            print(f"[DEBUG] Odds API {league} -> Status: {r.status_code}")
            if r.status_code != 200:
                continue

            for game in r.json():
                commence_str = game.get("commence_time", "")
                if not commence_str:
                    continue
                commence_dt = datetime.fromisoformat(commence_str.replace("Z", "+00:00"))
                if commence_dt > cutoff_utc:
                    continue

                home_team = game["home_team"]
                away_team = game["away_team"]
                match_date = commence_dt.strftime("%Y-%m-%d")
                kickoff = commence_dt.strftime("%H:%M")

                bk_map = {}
                all_prices = {"1": [], "X": [], "2": [], "Over 2.5": [], "Under 2.5": []}

                for bk in game.get("bookmakers", []):
                    bk_key = bk["key"].lower()
                    target = None
                    if "stoiximan" in bk_key or "betano" in bk_key:
                        target = "stoiximan"
                    elif "novibet" in bk_key:
                        target = "novibet"
                    elif "bet365" in bk_key:
                        target = "bet365"

                    if target:
                        bk_map[target] = {}

                    for m in bk.get("markets", []):
                        for out in m.get("outcomes", []):
                            name = out["name"].lower()
                            price = out["price"]
                            pick_code = None
                            if m["key"] == "h2h":
                                if name == home_team.lower():
                                    pick_code = "1"
                                elif name == away_team.lower():
                                    pick_code = "2"
                                elif "draw" in name:
                                    pick_code = "X"
                            elif m["key"] == "totals" and out.get("point") == 2.5:
                                if "over" in name:
                                    pick_code = "Over 2.5"
                                elif "under" in name:
                                    pick_code = "Under 2.5"

                            if pick_code:
                                all_prices[pick_code].append(price)
                                if target:
                                    bk_map[target][pick_code] = price

                avg_1 = sum(all_prices["1"]) / len(all_prices["1"]) if all_prices["1"] else 9.9
                avg_2 = sum(all_prices["2"]) / len(all_prices["2"]) if all_prices["2"] else 9.9
                avg_o25 = sum(all_prices["Over 2.5"]) / len(all_prices["Over 2.5"]) if all_prices["Over 2.5"] else 9.9

                if avg_1 <= 1.85:
                    m_name, p_code = "Τελικό Αποτέλεσμα", "1"
                elif avg_2 <= 1.85:
                    m_name, p_code = "Τελικό Αποτέλεσμα", "2"
                elif avg_o25 <= 1.85:
                    m_name, p_code = "Over/Under 2.5", "Over 2.5"
                else:
                    m_name, p_code = ("Τελικό Αποτέλεσμα", "1") if avg_1 <= avg_2 else ("Τελικό Αποτέλεσμα", "2")

                games.append({
                    "match_date": match_date,
                    "kickoff_time": kickoff,
                    "league": league,
                    "home_team": home_team,
                    "away_team": away_team,
                    "bookmakers_odds": bk_map,
                    "odds_model_pick": (m_name, p_code),
                })
        except Exception as e:
            print(f"[WARN] Odds API error for {league}: {e}")

    print(f"[INFO] Total upcoming games from Odds API (next 7 days): {len(games)}")
    return games


def match_sites_against_games(games):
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
            fetch_blocks(
                "https://www.betclan.com/todays-football-predictions/",
                "tr, .match-row, .prediction-item, div[class*='match']"
            )
            + fetch_blocks(
                "https://www.betclan.com/tomorrows-football-predictions/",
                "tr, .match-row, .prediction-item, div[class*='match']"
            )
        ),
    }

    site_hits = {name: 0 for name in site_blocks}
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
                        site_hits[site_name] += 1
                        break

        om_market, om_pick = g["odds_model_pick"]
        picks_map.setdefault((om_market, om_pick), []).append("Odds Model")

        best_pair, best_sources = max(picks_map.items(), key=lambda kv: len(kv[1]))
        market, pick = best_pair
        sources = list(dict.fromkeys(best_sources))
        sources_count = len(sources)

        if sources_count >= 3:
            confidence = "Υψηλή"
        elif sources_count == 2:
            confidence = "Μεσαία"
        else:
            confidence = "Value"

        bk_odds = g["bookmakers_odds"]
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
            "market": market,
            "pick": pick,
            "sources": sources,
            "confidence": confidence,
            "short_analysis": (
                f"Επιλογή από {sources_count} πηγή/ές ({', '.join(sources)}) "
                f"για την αγορά {market}."
            ),
            "bookmakers": {
                "stoiximan": {
                    "odds": bk_odds.get("stoiximan", {}).get(pick),
                    "url": f"https://www.stoiximan.gr/search/?q={q_team}",
                },
                "novibet": {
                    "odds": bk_odds.get("novibet", {}).get(pick),
                    "url": f"https://www.novibet.gr/stoixima?search={q_team}",
                },
                "bet365": {
                    "odds": bk_odds.get("bet365", {}).get(pick),
                    "url": "https://www.bet365.gr/",
                },
            },
        })

    for s_name, count in site_hits.items():
        print(f"[INFO] {s_name} matched games: {count}")

    final_predictions.sort(key=lambda x: (-len(x["sources"]), x["match_date"], x["kickoff_time"]))
    return final_predictions


def main():
    games = fetch_upcoming_games_from_odds_api()
    predictions = match_sites_against_games(games)

    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "predictions": predictions,
    }
    with open("predictions.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"[DONE] Saved {len(predictions)} predictions to predictions.json")


if __name__ == "__main__":
    main()
