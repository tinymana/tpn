#!/bin/sh
# Repacks tpn-control.zip after changing control.py, page.html or the art. install.ps1 downloads that zip.
cd "$(dirname "$0")" && rm -f tpn-control.zip && cp ../schedule.json schedule.json && python3 - <<'P'
import zipfile, os
with zipfile.ZipFile('tpn-control.zip','w',zipfile.ZIP_DEFLATED) as z:
    for f in ['control.py','page.html','tpn.ico','tpn_switcher.lua','themes.py','themes.json','scores.py','schedule.py','youtube.py','up-next.html','guide.html','schedule.json']+sorted('art/'+x for x in os.listdir('art')): z.write(f,f)
    print(len(z.namelist()),'files')
P
rm -f schedule.json
