// PlayFab CloudScript example for authoritative first-to-1B event lock.
// Paste into PlayFab CloudScript and publish.
// Function names match main.py defaults:
// - CookieClaimFirstBillion
// - CookieFirstBillionAdmin

var EVENT_STATE_KEY = "FirstBillionStateV1";
var DEFAULT_TARGET = 1000000000;

function _safeInt(value, fallback) {
    var n = parseInt(value, 10);
    if (isNaN(n)) {
        return fallback;
    }
    return n;
}

function _getTitleDataState() {
    var response = server.GetTitleData({ Keys: [EVENT_STATE_KEY] }) || {};
    var payload = response.Data && response.Data[EVENT_STATE_KEY];
    if (!payload) {
        return {
            achieved: false,
            player_id: "",
            display_name: "",
            score: 0,
            updated_ts: 0
        };
    }
    try {
        var parsed = JSON.parse(payload);
        if (parsed && typeof parsed === "object") {
            return {
                achieved: !!parsed.achieved,
                player_id: String(parsed.player_id || ""),
                display_name: String(parsed.display_name || ""),
                score: Math.max(0, _safeInt(parsed.score, 0)),
                updated_ts: Math.max(0, _safeInt(parsed.updated_ts, 0))
            };
        }
    } catch (e) {}
    return {
        achieved: false,
        player_id: "",
        display_name: "",
        score: 0,
        updated_ts: 0
    };
}

function _saveTitleDataState(state) {
    server.SetTitleData({
        Key: EVENT_STATE_KEY,
        Value: JSON.stringify(state)
    });
}

function _getPlayerDisplayName(playFabId) {
    if (!playFabId) {
        return "";
    }
    var account = server.GetUserAccountInfo({ PlayFabId: playFabId }) || {};
    var info = account.UserInfo || {};
    var titleInfo = info.TitleInfo || {};
    var display = String(titleInfo.DisplayName || "");
    return display;
}

function _getPlayerScore(playFabId, statName) {
    var stats = server.GetPlayerStatistics({
        PlayFabId: playFabId,
        StatisticNames: [statName]
    });
    var list = (stats && stats.Statistics) ? stats.Statistics : [];
    for (var i = 0; i < list.length; i++) {
        var item = list[i];
        if (String(item.StatisticName || "") === statName) {
            return _safeInt(item.Value, 0);
        }
    }
    return 0;
}

handlers.CookieClaimFirstBillion = function (args, context) {
    var target = Math.max(1, _safeInt(args && args.target, DEFAULT_TARGET));
    var statName = String((args && args.score_stat_name) || "HighScore");
    var state = _getTitleDataState();

    // Permanent lock: once set, do not change winner.
    if (state.achieved && state.player_id) {
        return { state: state, authoritative: true, locked: true };
    }

    // Claim is based on the caller's real server-side stat only.
    var claimantId = currentPlayerId;
    var claimantScore = _getPlayerScore(claimantId, statName);
    if (claimantScore < target) {
        return { state: state, authoritative: true, locked: false };
    }

    var claimantName = _getPlayerDisplayName(claimantId);
    var nowTs = Math.floor(Date.now() / 1000);
    var nextState = {
        achieved: true,
        player_id: String(claimantId || ""),
        display_name: String(claimantName || "Unknown"),
        score: Math.max(target, claimantScore),
        updated_ts: nowTs
    };
    _saveTitleDataState(nextState);

    return { state: nextState, authoritative: true, locked: true };
};

handlers.CookieFirstBillionAdmin = function (args, context) {
    var action = String((args && args.action) || "").toLowerCase();
    var target = Math.max(1, _safeInt(args && args.target, DEFAULT_TARGET));

    // Optional shared token gate (recommended)
    // Store the expected token in title data key: CookieAdminToken
    var tokenData = server.GetTitleData({ Keys: ["CookieAdminToken"] }) || {};
    var expectedToken = tokenData.Data ? String(tokenData.Data.CookieAdminToken || "") : "";
    if (expectedToken) {
        var providedToken = String((args && args.admin_token) || "");
        if (!providedToken || providedToken !== expectedToken) {
            throw "Unauthorized: invalid admin token.";
        }
    }

    if (action === "reset") {
        var emptyState = {
            achieved: false,
            player_id: "",
            display_name: "",
            score: 0,
            updated_ts: 0
        };
        _saveTitleDataState(emptyState);
        return { state: emptyState, authoritative: true, action: "reset" };
    }

    if (action === "set_winner") {
        var winnerId = String((args && args.winner_player_id) || "");
        if (!winnerId) {
            throw "Missing winner_player_id.";
        }
        var statName = String((args && args.score_stat_name) || "HighScore");
        var providedScore = _safeInt(args && args.winner_score, -1);
        var score = providedScore >= 0 ? providedScore : _getPlayerScore(winnerId, statName);
        var winnerName = String((args && args.winner_display_name) || "") || _getPlayerDisplayName(winnerId);

        var forcedState = {
            achieved: true,
            player_id: winnerId,
            display_name: winnerName || "Unknown",
            score: Math.max(target, score),
            updated_ts: Math.floor(Date.now() / 1000)
        };
        _saveTitleDataState(forcedState);
        return { state: forcedState, authoritative: true, action: "set_winner" };
    }

    throw "Unsupported action. Use 'reset' or 'set_winner'.";
};
