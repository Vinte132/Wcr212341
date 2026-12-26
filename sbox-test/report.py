"""Show each test's result on the run's summary page. Exit 1 if there were no results or any failed."""
import glob, os, sys
import xml.etree.ElementTree as ET

NS = {"t": "http://microsoft.com/schemas/VisualStudio/TeamTest/2010"}
rows = []
for path in glob.glob(sys.argv[1] + "/**/*.trx", recursive=True):
    for r in ET.parse(path).getroot().iterfind(".//t:UnitTestResult", NS):
        text = r.findtext(".//t:Message", "", NS)
        rows.append((r.get("testName"), r.get("outcome"), r.get("duration", "")[6:12], " ".join(text.split())[:400]))
rows.sort()
good = bool(rows) and all(r[1] == "Passed" for r in rows)
lines = [f"{outcome}: {name} ({secs}s) {text}".strip() for name, outcome, secs, text in rows] or ["No test results were found"]
print("::%s title=s&box fake player tests::%s" % ("notice" if good else "error", "%0A".join(x.replace("%", "%25") for x in lines)))
if os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf8") as f:
        f.write("## Fake player tests\n\n" + "".join(f"- {x}\n" for x in lines))
sys.exit(0 if good else 1)
