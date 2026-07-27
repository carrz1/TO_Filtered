"use strict";

var state = { rows: [], systems: {}, skipped: [], sortKey: "Time", sortAsc: true };

var COLUMNS = [
    { key: "Time", label: "Time", numeric: false },
    { key: "Track", label: "Track", numeric: false },
    { key: "Horse", label: "Horse", numeric: false },
    { key: "Trainer", label: "Trainer", numeric: false },
    { key: "Owner", label: "Owner", numeric: false },
    { key: "Confidence", label: "M", numeric: false },
    { key: "System", label: "System", numeric: false },
    { key: "RequiredBSP", label: "Req. BSP", numeric: false }
];

function el(id) {
    return document.getElementById(id);
}

function setStatus(message, busy) {
    var status = el("status");
    status.textContent = message;
    status.className = busy ? "status busy" : "status";
}

function run() {
    var button = el("runButton");
    button.disabled = true;
    setStatus("Fetching racecards, rebuilding history and applying systems. This takes a little while.", true);

    fetch("/api/selections")
        .then(function (response) {
            if (!response.ok) { throw new Error("Server returned " + response.status); }
            return response.json();
        })
        .then(function (data) {
            if (data.error) { throw new Error(data.error); }
            state.rows = data.selections;
            state.systems = data.systems;
            state.skipped = data.skipped;
            render(data.meta);
            button.disabled = false;
        })
        .catch(function (error) {
            setStatus("Failed: " + error.message, false);
            button.disabled = false;
        });
}

function render(meta) {
    renderMeta(meta);
    renderTable();
    renderSkipped();
    el("downloadRow").style.display = state.rows.length ? "block" : "none";
}

function renderMeta(meta) {
    var parts = [];
    parts.push(state.rows.length + " selection(s)");
    parts.push("from " + meta.connections + " connection(s)");
    parts.push(meta.systems_run + " system(s) run");
    setStatus(parts.join("  -  "), false);

    var notes = [];
    if (meta.history_current_to) {
        notes.push("History current to " + meta.history_current_to + ".");
    }
    if (meta.stale_runners > 0) {
        notes.push(meta.stale_runners + " runner(s) have run since that date, so their last-time-out figures are drawn from an earlier race.");
    }
    notes.push("Betfair SP cannot be known before the off, so the Req. BSP column states each system's required band for you to apply at the off. It is not tested here.");
    el("notes").innerHTML = notes.map(function (n) { return "<div>" + escapeHtml(n) + "</div>"; }).join("");
}

function renderTable() {
    var table = el("results");
    if (!state.rows.length) {
        table.innerHTML = "";
        return;
    }

    var head = "<thead><tr>" + COLUMNS.map(function (column) {
        var arrow = state.sortKey === column.key ? (state.sortAsc ? " &#9650;" : " &#9660;") : "";
        return "<th data-key=\"" + column.key + "\">" + escapeHtml(column.label) + arrow + "</th>";
    }).join("") + "<th>Filters</th></tr></thead>";

    var sorted = state.rows.slice().sort(function (a, b) {
        var left = String(a[state.sortKey] || "");
        var right = String(b[state.sortKey] || "");
        var result = left.localeCompare(right);
        return state.sortAsc ? result : -result;
    });

    var body = sorted.map(function (row, index) {
        var cells = COLUMNS.map(function (column) {
            var value = row[column.key] || "";
            if (column.key === "Confidence") {
                var css = value === "HIGH" ? "badge high" : "badge review";
                var text = value === "HIGH" ? "OK" : "V";
                return "<td><span class=\"" + css + "\" title=\"" + escapeHtml(value) + "\">" + text + "</span></td>";
            }
            if (column.key === "Horse") {
                var flags = "";
                if (row.Stale) { flags += " <span class=\"flag\" title=\"This horse has run since the database was last updated, so its last-time-out figures come from an earlier race\">stale</span>"; }
                if (row.HeadgearUncertain) { flags += " <span class=\"flag\" title=\"Part of this horse headgear code could not be read - verify by eye\">headgear?</span>"; }
                return "<td>" + escapeHtml(value) + flags + "</td>";
            }
            return "<td title=\"" + escapeHtml(value) + "\">" + escapeHtml(value) + "</td>";
        }).join("");
        var toggle = "<td><button class=\"link\" data-system=\"" + escapeHtml(row.System) + "\" data-row=\"" + index + "\">show</button></td>";
        return "<tr>" + cells + toggle + "</tr>" +
               "<tr class=\"detail\" id=\"detail-" + index + "\"><td colspan=\"" + (COLUMNS.length + 1) + "\">" + describeSystem(row.System) + "</td></tr>";
    }).join("");

    table.innerHTML = head + "<tbody>" + body + "</tbody>";

    Array.prototype.forEach.call(table.querySelectorAll("th[data-key]"), function (header) {
        header.addEventListener("click", function () {
            var key = header.getAttribute("data-key");
            state.sortAsc = state.sortKey === key ? !state.sortAsc : true;
            state.sortKey = key;
            renderTable();
        });
    });

    Array.prototype.forEach.call(table.querySelectorAll("button[data-row]"), function (button) {
        button.addEventListener("click", function () {
            var row = el("detail-" + button.getAttribute("data-row"));
            var open = row.style.display === "table-row";
            row.style.display = open ? "none" : "table-row";
            button.textContent = open ? "show" : "hide";
        });
    });
}

function describeSystem(name) {
    var system = state.systems[name];
    if (!system) { return "<em>No detail available.</em>"; }

    var rows = system.filters.map(function (filter) {
        return "<tr><th>" + escapeHtml(filter.label) + "</th><td>" + escapeHtml(filter.value) + "</td></tr>";
    }).join("");

    var caveats = "";
    if (system.caveats.length) {
        caveats = "<div class=\"caveat\">Not tested: " + system.caveats.map(escapeHtml).join("; ") + "</div>";
    }

    return "<div class=\"detailBox\"><div class=\"detailTitle\">" + escapeHtml(name) + "</div>" +
           "<table class=\"filters\">" + rows + "</table>" + caveats + "</div>";
}

function renderSkipped() {
    if (!state.skipped.length) {
        el("skipped").innerHTML = "";
        return;
    }
    var items = state.skipped.map(function (entry) {
        return "<li>" + escapeHtml(entry.System) + " <span class=\"muted\">(" + escapeHtml(entry.Reason) + ")</span></li>";
    }).join("");
    el("skipped").innerHTML = "<div class=\"skippedBox\"><div class=\"detailTitle\">Skipped as out of season</div><ul>" + items + "</ul></div>";
}

function escapeHtml(value) {
    return String(value === null || value === undefined ? "" : value)
        .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
}

document.addEventListener("DOMContentLoaded", function () {
    el("runButton").addEventListener("click", run);
});
