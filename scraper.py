import json
import os
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus
import requests
from bs4 import BeautifulSoup

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

TOP_5_LEAGUES = {
    # --- Top 5 Ευρωπαϊκά Πρωταθλήματα ---
    "premier league": "Premier League",
    "england premier league": "Premier League",
    "la liga": "La Liga",
    "spain primera": "La Liga",
    "spain la liga": "La Liga",
    "serie a": "Serie A",
    "italy serie a": "Serie A",
    "bundesliga": "Bundesliga",
    "germany bundesliga": "Bundesliga",
    "ligue 1": "Ligue 1",
    "france ligue 1": "Ligue 1",
    # --- Ελληνικό Πρωτάθλημα ---
    "super league greece": "Super League Ελλάδα",
    "greece super league": "Super League Ελλάδα",
    "greek super league": "Super League Ελλάδα",
    "super league 1": "Super League Ελλάδα",
    "greece super league 1": "Super League Ελλάδα",
    # --- Ευρωπαϊκές Διοργανώσεις ---
    "champions league": "Champions League",
    "uefa champions league": "Champions League",
    "ucl": "Champions League",
    "europa league": "Europa League",
    "uefa europa league": "Europa League",
    "uel": "Europa League",
    "conference league": "Conference League",
    "uefa conference league": "Conference League",
    "europa conference league": "Conference League",
    "uecl": "Conference League",
}

ODDS_API_SPORTS = {
    "Premier League": "soccer_epl",
    "La Liga": "soccer_spain_la_liga",
    "Serie A": "soccer_italy_serie_a",
    "Bundesliga": "soccer_germany_bundesliga",
    "Ligue 1": "soccer_france_ligue_one",
    "Super League Ελλάδα": "soccer_greece_super_league",
    "Champions League": "soccer_uefa_champs_league",
    "Europa League": "soccer_uefa_europa_league",
    "Conference League": "soccer_uefa_europa_conference_league",
}

TEAM_ALIASES = {
    "man utd": "manchester united",
    "man united": "manchester united",
    "man city": "manchester city",
    "spurs": "tottenham",
    "tottenham hotspur": "tottenham",
    "wolves": "wolverhampton",
    "nottm forest": "nottingham forest",
    "psg": "paris saint germain",
    "paris sg": "paris saint germain",
    "inter milan": "inter",
    "ac milan": "milan",
    "atletico": "atletico madrid",
    "bayern": "bayern munich",
    "dortmund": "borussia dortmund",
    # --- Ελληνικές Ομάδες ---
    "olympiacos piraeus": "olympiacos",
    "olympiakos": "olympiacos",
    "olympiakos piraeus": "olympiacos",
    "aek athens": "aek",
    "aek athens fc": "aek",
    "paok salonika": "paok",
    "paok thessaloniki": "paok",
    "panathinaikos athens": "panathinaikos",
    "aris thessaloniki": "aris",
    "asteras tripolis": "asteras aktor",
    "ofi crete": "ofi",
    "atromitos athens": "atromitos",
    "volos nps": "volos",
    "panserraikos serres": "panserraikos",
}


def normalize_team(name: str) -> str:
    clean = re.sub(r"[^a-z0-9\s]", "", name.lower()).strip()
    clean = re.sub(r"\s+", " ", clean)
    return TEAM_ALIASES.get(clean, clean)


def normalize_league(raw_league: str):
    low = raw_league.lower()
    for key, official in TOP_5_LEAGUES.items():
        if key in low:
            return official
    return None


def normalize_pick(raw_pick: str):
    p = raw_pick.strip().lower()
    if "over 2.5" in p or "o2.5" in p:
        return "Over/Under 2.5", "Over 2.5"
    if "under 2.5" in p or "u2.5" in p:
        return "Over/Under 2.5", "Under 2.5"
    if "btts" in p or "both teams to score" in p or p == "gg":
        return "Goal/Goal", "GG"
    if "draw" in p or p == "x":
        return "Τελικό Αποτέλεσμα", "X"
    if "home" in p or p == "1":
        return "Τελικό Αποτέλεσμα", "1"
    if "away" in p or p == "2":
        return "Τελικό Αποτέλεσμα", "2"
    return "Ειδικό Σημείο", raw_pick.strip()


def fetch_soup(url: str):
    try:
        resp = requests.get(url, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        return BeautifulSoup(resp.text, "lxml")
    except Exception as e:
        print(f"[WARN] Failed to fetch {url}: {e}")
        return None


# --- 1. FreeSuperTips ---
def scrape_freesupertips(today_str: str):
    results = []
    soup = fetch_soup("https://www.freesupertips.com/free-football-betting-tips/")
    if not soup:
        return results

    for card in soup.select("article, .match-card, .tip-card, a[href*='/predictions/']"):
        text = " ".join(card.get_text(" ", strip=True).split())
        league = normalize_league(text)
        if not league:
            continue
        match = re.search(r"([A-Za-z0-9\s\.\-&']+?)\s+(?:vs|v)\s+([A-Za-z0-9\s\.\-&']+)", text, re.I)
        if not match:
            continue
        home, away = match.group(1).strip()[-30:], match.group(2).strip()[:30]
        market, pick = normalize_pick(text)
        results.append({
            "match_date": today_str,
            "kickoff_time": "20:00",
            "league": league,
            "home_team": home,
            "away_team": away,
            "market": market,
            "pick": pick,
            "source": "FreeSuperTips",
        })
    print(f"[INFO] FreeSuperTips: {len(results)} picks")
    return results


# --- 2. WinDrawWin (Best Bets Tomorrow) ---
def scrape_windrawwin(tomorrow_str: str):
    results = []
    soup = fetch_soup("https://www.windrawwin.com/best-bets-tomorrow/")
    if not soup:
        return results

    current_league = None
    for el in soup.select("h2, h3, .wttr, .fixture-row, tr"):
        txt = " ".join(el.get_text(" ", strip=True).split())
        maybe_league = normalize_league(txt)
        if maybe_league and len(txt) < 60:
            current_league = maybe_league
            continue
        if not current_league:
            continue
        match = re.search(r"([A-Za-z\s\.\-]+?)\s+v\s+([A-Za-z\s\.\-]+)", txt)
        if match:
            home, away = match.group(1).strip(), match.group(2).strip()
            market, pick = normalize_pick(txt)
            results.append({
                "match_date": tomorrow_str,
                "kickoff_time": "20:00",
                "league": current_league,
                "home_team": home,
                "away_team": away,
                "market": market,
                "pick": pick,
                "source": "WinDrawWin",
            })
    print(f"[INFO] WinDrawWin: {len(results)} picks")
    return results


# --- 3. PredictZ ---
def scrape_predictz(today_str: str):
    results = []
    soup = fetch_soup("https://www.predictz.com/predictions/")
    if not soup:
        return results

    current_league = None
    for row in soup.select(".pttrnh, .pttr"):
        txt = " ".join(row.get_text(" ", strip=True).split())
        if "pttrnh" in row.get("class", []):
            current_league = normalize_league(txt)
            continue
        if not current_league:
            continue
        teams = row.select_one(".pttd.ptgame")
        pred = row.select_one(".pttd.ptprd")
        if teams and pred:
            parts = re.split(r"\s+v\s+|\s+vs\s+", teams.get_text(" ", strip=True), flags=re.I)
            if len(parts) == 2:
                market, pick = normalize_pick(pred.get_text(" ", strip=True))
                results.append({
                    "match_date": today_str,
                    "kickoff_time": "20:00",
                    "league": current_league,
                    "home_team": parts[0].strip(),
                    "away_team": parts[1].strip(),
                    "market": market,
                    "pick": pick,
                    "source": "PredictZ",
                })
    print(f"[INFO] PredictZ: {len(results)} picks")
    return results


# --- 4. Vitibet ---
def scrape_vitibet(today_str: str):
    results = []
    soup = fetch_soup("https://www.vitibet.com/index.php?clanek=quicktips&sekce=fotbal&lang=en")
    if not soup:
        return results

    for tr in soup.select("table tr"):
        cols = [c.get_text(" ", strip=True) for c in tr.select("td")]
        if len(cols) < 6:
            continue
        row_text = " ".join(cols)
        league = normalize_league(row_text)
        if not league:
            continue
        home, away = cols[1], cols[2]
        tip_raw = cols[-1]
        market, pick = normalize_pick(tip_raw)
        results.append({
            "match_date": today_str,
            "kickoff_time": "20:00",
            "league": league,
            "home_team": home,
            "away_team": away,
            "market": market,
            "pick": pick,
            "source": "Vitibet",
        })
    print(f"[INFO] Vitibet: {len(results)} picks")
    return results


# --- 5. BetClan ---
def scrape_betclan(today_str: str):
    results = []
    soup = fetch_soup("https://www.betclan.com/todays-football-predictions/")
    if not soup:
        return results

    for card in soup.select(".match-row, .prediction-item, tr"):
        txt = " ".join(card.get_text(" ", strip=True).split())
        league = normalize_league(txt)
        if not league:
            continue
        match = re.search(r"([A-Za-z\s\.\-]+?)\s+(?:vs|-)\s+([A-Za-z\s\.\-]+)", txt)
        if match:
            home, away = match.group(1).strip(), match.group(2).strip()
            market, pick = normalize_pick(txt)
            results.append({
                "match_date": today_str,
                "kickoff_time": "20:00",
                "league": league,
                "home_team": home,
                "away_team": away,
                "market": market,
                "pick": pick,
                "source": "BetClan",
            })
    print(f"[INFO] BetClan: {len(results)} picks")
    return results


# --- Αποδόσεις Bookmakers (Προαιρετικό δωρεάν The Odds API) ---
def fetch_bookmaker_odds(leagues_needed):
    api_key = os.environ.get("ODDS_API_KEY", "").strip()
    odds_index = {}
    if not api_key:
        print("[INFO] No ODDS_API_KEY set. Using direct bookmaker links without live odds.")
        return odds_index

    for league in leagues_needed:
        sport_key = ODDS_API_SPORTS.get(league)
        if not sport_key:
            continue
        url = (
            f"https://api.the-odds-api.com/v4/sports/{sport_key}/odds/"
            f"?apiKey={api_key}&regions=eu,uk&markets=h2h,totals&oddsFormat=decimal"
        )
        try:
            r = requests.get(url, timeout=15)
            if r.status_code != 200:
                continue
            for game in r.json():
                key = f"{normalize_team(game['home_team'])}__{normalize_team(game['away_team'])}"
                kickoff = game.get("commence_time", "")[11:16] or "20:00"
                bk_map = {}
                for bk in game.get("bookmakers", []):
                    bk_key = bk["key"].lower()
                    target = None
                    if "stoiximan" in bk_key or "betano" in bk_key:
                        target = "stoiximan"
                    elif "novibet" in bk_key:
                        target = "novibet"
                    elif "bet365" in bk_key:
                        target = "bet365"
                    if not target:
                        continue
                    bk_map[target] = {}
                    for m in bk.get("markets", []):
                        for out in m.get("outcomes", []):
                            name = out["name"].lower()
                            price = out["price"]
                            if m["key"] == "h2h":
                                if name == game["home_team"].lower():
                                    bk_map[target]["1"] = price
                                elif name == game["away_team"].lower():
                                    bk_map[target]["2"] = price
                                elif "draw" in name:
                                    bk_map[target]["X"] = price
                            elif m["key"] == "totals" and out.get("point") == 2.5:
                                if "over" in name:
                                    bk_map[target]["Over 2.5"] = price
                                elif "under" in name:
                                    bk_map[target]["Under 2.5"] = price
                odds_index[key] = {"kickoff_time": kickoff, "bookmakers": bk_map}
        except Exception as e:
            print(f"[WARN] Odds API error for {league}: {e}")
    return odds_index


def merge_and_build_json(raw_items):
    grouped = {}
    for item in raw_items:
        norm_home = normalize_team(item["home_team"])
        norm_away = normalize_team(item["away_team"])
        key = f"{item['match_date']}|{norm_home}|{norm_away}|{item['pick']}"

        if key not in grouped:
            grouped[key] = {
                "id": re.sub(r"[^a-z0-9\-]", "", f"{item['match_date']}-{norm_home}-{norm_away}-{item['pick']}".lower().replace(" ", "-")),
                "match_date": item["match_date"],
                "kickoff_time": item["kickoff_time"],
                "league": item["league"],
                "home_team": item["home_team"],
                "away_team": item["away_team"],
                "market": item["market"],
                "pick": item["pick"],
                "sources": [item["source"]],
            }
        else:
            if item["source"] not in grouped[key]["sources"]:
                grouped[key]["sources"].append(item["source"])

    leagues_present = {v["league"] for v in grouped.values()}
    odds_index = fetch_bookmaker_odds(leagues_present)

    final_predictions = []
    for entry in grouped.values():
        sources_count = len(entry["sources"])
        if sources_count >= 3:
            confidence = "Υψηλή"
        elif sources_count == 2:
            confidence = "Μεσαία"
        else:
            confidence = "Value"

        match_key = f"{normalize_team(entry['home_team'])}__{normalize_team(entry['away_team'])}"
        odds_data = odds_index.get(match_key, {})
        if odds_data.get("kickoff_time"):
            entry["kickoff_time"] = odds_data["kickoff_time"]

        bk_odds = odds_data.get("bookmakers", {})
        q_team = quote_plus(entry["home_team"])

        entry["confidence"] = confidence
        entry["short_analysis"] = (
            f"Επιλογή από {sources_count} πηγή/ές ({', '.join(entry['sources'])}) "
            f"για την αγορά {entry['market']}."
        )
        entry["bookmakers"] = {
            "stoiximan": {
                "odds": bk_odds.get("stoiximan", {}).get(entry["pick"]),
                "url": f"https://www.stoiximan.gr/search/?q={q_team}",
            },
            "novibet": {
                "odds": bk_odds.get("novibet", {}).get(entry["pick"]),
                "url": f"https://www.novibet.gr/stoixima?search={q_team}",
            },
            "bet365": {
                "odds": bk_odds.get("bet365", {}).get(entry["pick"]),
                "url": "https://www.bet365.gr/",
            },
        }
        final_predictions.append(entry)

    final_predictions.sort(key=lambda x: (-len(x["sources"]), x["match_date"], x["kickoff_time"]))

    return {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "predictions": final_predictions,
    }


def main():
    now_utc = datetime.now(timezone.utc)
    today_str = now_utc.strftime("%Y-%m-%d")
    tomorrow_str = (now_utc + timedelta(days=1)).strftime("%Y-%m-%d")

    raw = []
    raw.extend(scrape_freesupertips(today_str))
    raw.extend(scrape_windrawwin(tomorrow_str))
    raw.extend(scrape_predictz(today_str))
    raw.extend(scrape_vitibet(today_str))
    raw.extend(scrape_betclan(today_str))

    payload = merge_and_build_json(raw)
    with open("predictions.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"[DONE] Saved {len(payload['predictions'])} merged predictions to predictions.json")


if __name__ == "__main__":
    main()
