#!/bin/zsh
# One command to rebuild everything for the hand-in:
#   1. regenerate the dummy dataset (data/*.csv + data.js) and the pilot network (data/pilot/)
#   2. train the phase 2 models (model.js + new data columns); needs .venv with scikit-learn
#   3. bundle the offline single-file dashboard and syntax-check its script
#   4. screenshot every page (light + dark) into screenshots/ and check each page renders without script errors
#   5. print the one-page notes to PDF and package the hand-in zip in dist/
set -e
cd "${0:A:h}"
CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

PY=.venv/bin/python
[[ -x $PY ]] || { python3 -m venv .venv && $PY -m pip install -q -r requirements.txt; }
echo "1/5 data";       $PY generate_data.py && $PY generate_data.py --pilot | tail -1
[[ -f external/referrals/Referrals_data.dta ]] && $PY validate_referrals.py | grep -E "^default" | sed "s/^/   real data: /"
[[ -f data/robustness.json ]] || echo "   (no data/robustness.json: run $PY robustness.py for the 20-draw check, ~5 min)"
echo "2/5 models";     $PY train_models.py | tee model_report.txt | grep -E "^(chosen|cost|test|segments|action test|model saves)"
echo "3/5 bundle";     $PY build_standalone.py
python3 -c "
s=open('dashboard.html').read(); i=s.index('<script>\n(()'); open('.app.check.js','w').write(s[i+8:s.rindex('</script>')])"
node --check .app.check.js && rm .app.check.js && echo "   script OK"

echo "4/5 screenshots + render check"
mkdir -p screenshots
FILE="file://$PWD/Dealer_Receivables_Watch.html?nowelcome"
PAGES=(overview drivers flags exposure segments dealers dealer model actions guide)
for page in $PAGES; do
  for theme in light dark; do
    flag=(); [[ $theme == dark ]] && flag=(--force-dark-mode --blink-settings=preferredColorScheme=0) || flag=(--blink-settings=preferredColorScheme=1)
    "$CHROME" --headless=new --disable-gpu --hide-scrollbars --window-size=1360,2000 $flag \
      --screenshot="screenshots/${page}-${theme}.png" "$FILE#$page" >/dev/null 2>&1
  done
done
# every page must render and log no script errors
fail=0
for page in $PAGES; do
  log=$("$CHROME" --headless=new --disable-gpu --enable-logging=stderr --v=0 --dump-dom "$FILE#$page" 2>&1 >/tmp/drw_dom.html)
  if ! grep -q 'class="page"' /tmp/drw_dom.html || echo "$log" | grep -qi "Uncaught"; then echo "   FAIL $page"; echo "$log" | grep -i uncaught | head -3; fail=1; else echo "   ok   $page"; fi
done
[[ $fail == 0 ]] || { echo "render check failed"; exit 1; }
# the guided tour must reach every step, keep its caption on screen and close cleanly
python3 - <<'PY'
h=open("Dealer_Receivables_Watch.html",encoding="utf-8").read()
probe="""<script>addEventListener("load",()=>setTimeout(()=>{let bad=[];drwTour.start();for(let k=0;k<drwTour.steps;k++){const r=document.getElementById("tour").getBoundingClientRect();if(drwTour.step()!==k||r.top<0||r.bottom>innerHeight)bad.push(k+1);drwTour.next();}document.title=(bad.length||drwTour.step()!==-1)?"TOURFAIL "+bad.join(","):"TOUROK";},400));</script>"""
open("/tmp/drw_tour.html","w",encoding="utf-8").write(h.replace("</body>",probe+"</body>"))
PY
tour=$("$CHROME" --headless=new --disable-gpu --window-size=1360,900 --virtual-time-budget=4000 --dump-dom "file:///tmp/drw_tour.html" 2>/dev/null | grep -o 'TOUR[A-Z]*[ 0-9,]*' | head -1)
[[ $tour == TOUROK ]] && echo "   ok   tour (13 steps)" || { echo "   FAIL tour: $tour"; exit 1; }
ls screenshots
echo "5/5 notes + package"
for n in "note:Note_UC09_Dealer_Receivables" "model_note:Model_Note_UC09" "action_note:Action_Note_UC09"; do
  src=${n%%:*}; pdf=${n##*:}
  "$CHROME" --headless=new --disable-gpu --no-pdf-header-footer --print-to-pdf="$PWD/note/$pdf.pdf" "file://$PWD/note/$src.html" >/dev/null 2>&1
  pages=$(python3 -c "import re;print(len(re.findall(rb'/Type\\s*/Page[^s]',open('note/$pdf.pdf','rb').read())))")
  [[ $pages == 1 ]] && echo "   $pdf: 1 page" || { echo "   $pdf runs to $pages pages: shorten note/$src.html"; exit 1; }
done
rm -rf dist && mkdir -p dist/UC09_Dealer_Receivables/{data,screenshots,source}
P=dist/UC09_Dealer_Receivables
cp Dealer_Receivables_Watch.html note/Note_UC09_Dealer_Receivables.pdf note/Model_Note_UC09.pdf note/Action_Note_UC09.pdf $P/ && cp note/handin_README.md $P/README.md
cp data/*.csv data/README.md $P/data/ && mkdir -p $P/data/pilot && cp data/pilot/*.csv $P/data/pilot/ && cp screenshots/*.png $P/screenshots/
cp generate_data.py train_models.py validate_referrals.py robustness.py model_report.txt requirements.txt $P/source/ && cp data/*.json $P/data/
(cd dist && zip -qr UC09_Dealer_Receivables.zip UC09_Dealer_Receivables) && echo "   dist/UC09_Dealer_Receivables.zip ($(du -h dist/UC09_Dealer_Receivables.zip | cut -f1))"
echo "done → open Dealer_Receivables_Watch.html"
# focused phase 2 hand-in: exactly what the brief asks for, extras clearly separated
H=dist/UC09_Phase2_Ada_Acar; rm -rf $H $H.zip; mkdir -p $H/data/pilot $H/extras
cp Dealer_Receivables_Watch.html note/Model_Note_UC09.pdf generate_data.py train_models.py robustness.py validate_referrals.py requirements.txt model_report.txt $H/
cp note/phase2_handin_README.md $H/README.md && cp data/*.csv data/*.json data/README.md $H/data/ && cp data/pilot/*.csv $H/data/pilot/
cp note/Action_Note_UC09.pdf note/Note_UC09_Dealer_Receivables.pdf $H/extras/
(cd dist && zip -qr UC09_Phase2_Ada_Acar.zip UC09_Phase2_Ada_Acar) && echo "   $H.zip ($(du -h $H.zip | cut -f1)): send this one"
