# Ignition 8.1 Project Library script -- name this script "tft"
# Called every 5 minutes by a Gateway Timer Event:  tft.update()
#
# Tags it uses (create these under [default]TFT/ first):
#   Inputs  (memory, String): ApiKey, GameName, TagLine
#   Cache   (memory, String): Puuid          (leave blank; script fills it in)
#   Outputs (memory):         Tier, Rank (String), LP, Wins, Losses (Integer),
#                             AvgPlacement, Top4Rate (Float),
#                             Matches, LPHistory (Dataset), LastError (String), LastUpdate (DateTime)

import urllib

BASE = "[default]TFT/"
REGION = "https://americas.api.riotgames.com"   # account + match data (NA uses "americas")
PLATFORM = "https://na1.api.riotgames.com"      # ranked data is per-server (NA = na1)
HEADERS = ["MatchId", "Played", "Placement", "Result", "Level", "TopTraits"]
KEEP = 20

logger = system.util.getLogger("TFT")
client = system.net.httpClient(timeout=10000)


def _read(names):
    return [qv.value for qv in system.tag.readBlocking([BASE + n for n in names])]


def _write(values):
    # values: dict of {tagName: value}
    names = list(values.keys())
    system.tag.writeBlocking([BASE + n for n in names], [values[n] for n in names])


def _get(url, key):
    resp = client.get(url, headers={"X-Riot-Token": key})
    if resp.statusCode != 200:
        raise Exception("HTTP %d from %s" % (resp.statusCode, url.split("?")[0]))
    return resp.json


# ---------- Trait display names (Data Dragon) ----------
# Match data uses internal IDs like "TFT13_Sniper". Riot's Data Dragon publishes a
# tft-trait.json file that maps each ID to the name you see in game.
# It's downloaded once and kept in memory (a module-level cache) -- reference data
# like this doesn't change between games, so there's no reason to fetch it every update.
DDRAGON = "https://ddragon.leagueoflegends.com"
_trait_names = {}


def _load_trait_names():
    global _trait_names
    if _trait_names:
        return _trait_names
    try:
        version = client.get(DDRAGON + "/api/versions.json").json[0]   # newest patch first
        data = client.get(DDRAGON + "/cdn/%s/data/en_US/tft-trait.json" % version).json["data"]
        names = {}
        for key, t in data.items():
            names[key] = t.get("name", key)
            if "id" in t:
                names[t["id"]] = t.get("name", key)
        _trait_names = names
        logger.info("Loaded %d TFT trait names (patch %s)" % (len(names), version))
    except Exception as ex:
        logger.warn("Could not load trait names, using fallback: %s" % ex)
    return _trait_names


def _trait_display(trait_id):
    names = _load_trait_names()
    # fallback if Data Dragon is missing a trait: "TFT13_Sniper" -> "Sniper"
    return names.get(trait_id, trait_id.split("_")[-1])


def _row_from_match(match, puuid):
    info = match["info"]
    me = [p for p in info["participants"] if p["puuid"] == puuid][0]
    # active traits, highest tier first, shown with their in-game names
    traits = sorted([t for t in me["traits"] if t.get("tier_current", 0) > 0],
                    key=lambda t: t["tier_current"], reverse=True)
    top = ", ".join([_trait_display(t["name"]) for t in traits[:3]])
    # In TFT, top 4 counts as a win (you gain LP); 5th-8th is a loss
    result = "Win" if me["placement"] <= 4 else "Loss"
    return [match["metadata"]["match_id"],
            system.date.fromMillis(info["game_datetime"]),
            me["placement"], result, me["level"], top]


# ---------- LP history (for the lolchess-style chart) ----------
# Riot only tells us your LP *right now*, so we build the history ourselves:
# every time your rank changes, append a point to the LPHistory dataset tag.
#
# To graph across tiers, rank is turned into one number ("Score"):
#   each tier = 400 points (4 divisions x 100 LP), e.g. Gold II 50 LP = 3*400 + 2*100 + 50 = 1450
#   Master and above have no divisions, so they just stack LP on top of 2800.
TIERS = ["IRON", "BRONZE", "SILVER", "GOLD", "PLATINUM", "EMERALD", "DIAMOND", "MASTER"]
DIVISIONS = {"IV": 0, "III": 1, "II": 2, "I": 3}
LP_HEADERS = ["Time", "Score"]   # Chart plots every number column, so keep only these two
LP_KEEP = 300   # number of points kept on the chart


def _score(tier, rank, lp):
    if tier in ("MASTER", "GRANDMASTER", "CHALLENGER"):
        return 7 * 400 + lp
    return TIERS.index(tier) * 400 + DIVISIONS.get(rank, 0) * 100 + lp


def _record_lp(tier, rank, lp):
    hist = _read(["LPHistory"])[0]
    rows = []
    if hist is not None and hist.getRowCount() > 0 and hist.getColumnCount() == len(LP_HEADERS):
        rows = [list(r) for r in system.dataset.toPyDataSet(hist)]
    score = _score(tier, rank, lp)
    _write({"Score": score})   # a plain number tag the Tag Historian can record
    # only add a point when something changed -- otherwise every 5-minute poll adds a flat duplicate
    if not rows or rows[-1][1] != score:
        rows.append([system.date.now(), score])
        rows = rows[-LP_KEEP:]
        _write({"LPHistory": system.dataset.toDataSet(LP_HEADERS, rows)})


def update():
    key, name, tagline, puuid, old = _read(["ApiKey", "GameName", "TagLine", "Puuid", "Matches"])
    if not key or not name:
        _write({"LastError": "Set ApiKey and GameName"})
        return
    try:
        # 1. Riot ID -> puuid (only once; cached in a tag after that)
        if not puuid:
            acct = _get(REGION + "/riot/account/v1/accounts/by-riot-id/%s/%s"
                        % (urllib.quote(name), urllib.quote(tagline)), key)
            puuid = acct["puuid"]
            _write({"Puuid": puuid})

        # 2. Ranked info
        for e in _get(PLATFORM + "/tft/league/v1/by-puuid/" + puuid, key):
            if e["queueType"] == "RANKED_TFT":
                _write({"Tier": e["tier"], "Rank": e["rank"], "LP": e["leaguePoints"],
                        "Wins": e["wins"], "Losses": e["losses"]})
                _record_lp(e["tier"], e["rank"], e["leaguePoints"])

        # 3. Match history -- only download matches we don't already have
        rows = []
        # Only reuse cached rows if they have the same columns (they won't after a column change)
        if old is not None and old.getRowCount() > 0 and old.getColumnCount() == len(HEADERS):
            rows = [list(r) for r in system.dataset.toPyDataSet(old)]
        known = set([r[0] for r in rows])
        ids = _get(REGION + "/tft/match/v1/matches/by-puuid/%s/ids?count=%d" % (puuid, KEEP), key)
        for mid in ids:
            if mid not in known:
                rows.append(_row_from_match(_get(REGION + "/tft/match/v1/matches/" + mid, key), puuid))

        rows.sort(key=lambda r: r[1].getTime(), reverse=True)
        rows = rows[:KEEP]

        # 4. Stats
        places = [r[2] for r in rows]
        avg = float(sum(places)) / len(places) if places else 0.0
        top4 = 100.0 * len([p for p in places if p <= 4]) / len(places) if places else 0.0

        # Losing streak: count bottom-4 games in a row, starting from the newest
        streak = 0
        for r in rows:          # rows are newest-first
            if r[2] > 4:
                streak += 1
            else:
                break

        _write({"Matches": system.dataset.toDataSet(HEADERS, rows),
                "LossStreak": streak,
                "AvgPlacement": round(avg, 2), "Top4Rate": round(top4, 1),
                "LastError": "", "LastUpdate": system.date.now()})
    except Exception as ex:
        logger.warn("TFT update failed: %s" % ex)
        _write({"LastError": str(ex)})