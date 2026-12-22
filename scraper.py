import json
import os
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus
import requests
from bs4 import BeautifulSoup
from curl_cffi import requests as cffi_requests

TOP_5_LEAGUES = {
    # --- Top 5 Ευρωπαϊκά Πρωταθλήματα ---
    "premier league": "Premier League",
    "england premier league": "Premier League",
    "eng pr": "Premier League",
    "eng 1": "Premier League",
    "la liga": "La Liga",
    "spain primera": "La Liga",
    "spain la liga": "La Liga",
    "spa 1": "La Liga",
    "serie a": "Serie A",
    "italy serie a": "Serie A",
    "ita 1": "Serie A",
    "bundesliga": "Bundesliga",
    "germany bundesliga": "Bundesliga",
    "ger 1": "Bundesliga",
    "ligue 1": "Ligue 1",
    "france ligue 1": "Ligue 1",
    "fra 1": "Ligue 1",
    # --- Ελληνικό Πρωτάθλημα ---
    "super league greece": "Super League Ελλάδα",
    "greece super league": "Super League Ελλάδα",
    "greek super league": "Super League Ελλάδα",
    "super league 1": "Super League Ελλάδα",
    "greece super league 1": "Super League Ελλάδα",
    "gre 1": "Super League Ελλάδα",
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
        resp = cffi_requests.get(url, impersonate="chrome124", timeout=25)
        print(f"[DEBUG] {url} -> Status: {resp.status_code}, Chars: {len(resp.text)}")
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


# --- The Odds API: Αποδόσεις + Επερχόμενα Ματς Εβδομάδας ---
def fetch_odds_and_upcoming(leagues_needed, need_fallback: bool):
    api_key = os.environ.get("ODDS_API_KEY", "").strip()
    odds_index = {}
    fallback_picks = []

    if not api_key:
        print("[INFO] No ODDS_API_KEY set. Skipping live odds & weekly fallback.")
        return odds_index, fallback_picks

    # Αν τα sites έδωσαν λίγα ή 0 ματς, ψάχνουμε τις βασικές λίγκες για τα ματς των επόμενων 7 ημερών
    target_leagues = set(leagues_needed)
    if need_fallback:
        target_leagues.update([
            "Premier League", "La Liga", "Serie A",
            "Bundesliga", "Ligue 1", "Super League Ελλάδα"
        ])

    now_utc = datetime.now(timezone.utc)
    cutoff_utc = now_utc + timedelta(days=7)

    for league in target_leagues:
        sport_key = ODDS_API_SPORTS.get(league)
        if not sport_key:
            continue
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

                match_date = commence_dt.strftime("%Y-%m-%d")
                kickoff = commence_dt.strftime("%H:%M")
                home_team = game["home_team"]
                away_team = game["away_team"]
                key = f"{normalize_team(home_team)}__{normalize_team(away_team)}"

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

                odds_index[key] = {
                    "match_date": match_date,
                    "kickoff_time": kickoff,
                    "bookmakers": bk_map,
                }

                # Δημιουργία αυτόματης πρόβλεψης εβδομάδας αν χρειάζεται fallback
                if need_fallback:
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

                    fallback_picks.append({
                        "match_date": match_date,
                        "kickoff_time": kickoff,
                        "league": league,
                        "home_team": home_team,
                        "away_team": away_team,
                        "market": m_name,
                        "pick": p_code,
                        "source": "Odds Model",
                    })
        except Exception as e:
            print(f"[WARN] Odds API error for {league}: {e}")

    print(f"[INFO] Odds API Weekly Fallback: {len(fallback_picks)} upcoming picks")
    return odds_index, fallback_picks


def merge_and_build_json(raw_items):
    need_fallback = len(raw_items) < 5
    leagues_present = {item["league"] for item in raw_items}
    odds_index, fallback_picks = fetch_odds_and_upcoming(leagues_present, need_fallback)

    all_items = raw_items + fallback_picks
    grouped = {}

    for item in all_items:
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
