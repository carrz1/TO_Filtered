"""Flask server for TO_Filtered.

Routes and the page template only. All JavaScript is served from app.js via its
own route and never embedded in a Python string, so quoting in one language can
never corrupt the other.

Usage:
    python app.py
    open http://localhost:5001
"""

import logging

from flask import Flask, Response, jsonify, send_file

import pipeline
from config import OUTPUT_DIR, PROJECT_ROOT

app = Flask(__name__)
log = logging.getLogger(__name__)

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Filtered Connections</title>
<style>
  body { font-family: "Segoe UI", Arial, sans-serif; margin: 0; padding: 24px;
         background: #f5f6f8; color: #1d2129; }
  h1 { font-size: 20px; margin: 0 0 4px 0; }
  .sub { color: #6b7280; font-size: 13px; margin-bottom: 18px; }
  button.primary { background: #1f6feb; color: #fff; border: 0; border-radius: 6px;
                   padding: 10px 18px; font-size: 14px; cursor: pointer; }
  button.primary:disabled { background: #9db8e6; cursor: default; }
  .status { margin: 14px 0 6px 0; font-size: 14px; }
  .status.busy { color: #9a6700; }
  #notes { font-size: 12px; color: #6b7280; margin-bottom: 14px; line-height: 1.6; }
  table { border-collapse: collapse; width: 100%; background: #fff;
          box-shadow: 0 1px 2px rgba(0,0,0,.08); font-size: 13px; }
  th, td { text-align: left; padding: 7px 10px; border-bottom: 1px solid #eceef1;
           white-space: nowrap; max-width: 260px; overflow: hidden; text-overflow: ellipsis; }
  thead th { background: #eef1f5; cursor: pointer; user-select: none; font-size: 12px; }
  tbody tr:hover { background: #fafbfc; }
  tr.detail { display: none; }
  tr.detail td { white-space: normal; background: #fbfcfd; }
  .badge { display: inline-block; border-radius: 4px; padding: 1px 7px;
           font-size: 11px; font-weight: 600; color: #fff; }
  .badge.high { background: #1a7f37; }
  .badge.review { background: #bc4c00; }
  .flag { display: inline-block; background: #fff4d6; color: #7a5b00; border-radius: 3px;
          padding: 0 5px; font-size: 10px; margin-left: 5px; }
  button.link { background: none; border: 0; color: #1f6feb; cursor: pointer;
                font-size: 12px; padding: 0; }
  .detailBox { padding: 8px 2px 12px 2px; }
  .detailTitle { font-weight: 600; margin-bottom: 6px; }
  .detailGrid { display: flex; gap: 36px; align-items: flex-start; flex-wrap: wrap; }
  table.filters { width: auto; box-shadow: none; background: transparent; flex: 0 0 auto; }
  table.filters th { background: transparent; width: 210px; color: #6b7280;
                     font-weight: 500; cursor: default; }
  table.filters th, table.filters td { border-bottom: 1px solid #f1f3f5; white-space: normal; }
  .caveat { margin-top: 8px; color: #9a6700; font-size: 12px; }
  .statsPanel { flex: 1 1 320px; min-width: 280px; }
  .statsTiles { display: flex; gap: 20px; flex-wrap: wrap; margin-bottom: 16px; }
  .statTile { min-width: 88px; }
  .statValue { font-size: 16px; font-weight: 600; color: #1d2129; }
  .statLabel { font-size: 11px; color: #6b7280; margin-top: 2px; }
  .yearChart { max-width: 480px; }
  .chartTitle { font-size: 12px; font-weight: 600; color: #6b7280; margin-bottom: 8px; }
  .yearRow { display: flex; align-items: center; gap: 8px; height: 16px; margin-bottom: 3px; }
  .yearLabel { width: 38px; font-size: 11px; color: #6b7280; text-align: right; flex: 0 0 auto; }
  .barArea { position: relative; flex: 1 1 auto; height: 12px; }
  .zeroLine { position: absolute; left: 50%; top: 0; bottom: 0; width: 1px; background: #d0d5dd; }
  .bar { position: absolute; top: 1px; bottom: 1px; border-radius: 2px; }
  .barValue { width: 72px; font-size: 11px; color: #4b5563; text-align: right; flex: 0 0 auto; }
  .skippedBox { margin-top: 20px; font-size: 12px; color: #4b5563; }
  .skippedBox ul { margin: 4px 0 0 18px; padding: 0; }
  .muted { color: #9ca3af; }
  #downloadRow { display: none; margin-top: 16px; }
  a.download { font-size: 13px; color: #1f6feb; }
</style>
</head>
<body>
  <h1>Filtered Connections</h1>
  <div class="sub">Today's trainer-owner connections, with the saved Subset 2 systems applied. A blank System means the connection didn't qualify for any saved system.</div>
  <button class="primary" id="runButton">Run Today</button>
  <div class="status" id="status">Ready.</div>
  <div id="notes"></div>
  <table id="results"></table>
  <div id="downloadRow"><a class="download" href="/download">Download CSV</a></div>
  <div id="skipped"></div>
  <script src="/js"></script>
</body>
</html>
"""


@app.route("/")
def index():
    return Response(PAGE, mimetype="text/html")


@app.route("/js")
def javascript():
    return send_file(PROJECT_ROOT / "app.js", mimetype="application/javascript")


@app.route("/api/selections")
def selections():
    try:
        return jsonify(pipeline.run())
    except Exception as exc:
        log.error("Selection run failed: %s", exc, exc_info=True)
        return jsonify({"error": str(exc)}), 500


@app.route("/download")
def download():
    import pandas as pd
    path = OUTPUT_DIR / "{}_selections.csv".format(pd.Timestamp.today().date())
    if not path.exists():
        return Response("No selections file for today. Run the page first.", status=404)
    return send_file(path, as_attachment=True)


if __name__ == "__main__":
    pipeline.configure_logging()
    app.run(host="127.0.0.1", port=5001, debug=False)
