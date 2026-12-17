#!/bin/sh
# Repacks tpn-control.zip after changing control.py, page.html or the art. install.ps1 downloads that zip.
cd "$(dirname "$0")" && rm -f tpn-control.zip && python3 - <<'P'
import zipfile, os
with zipfile.ZipFile('tpn-control.zip','w',zipfile.ZIP_DEFLATED) as z:
    for f in ['control.py','page.html','tpn.ico','make_songs.py','songs.json','tpn_switcher.lua']+sorted('art/'+x for x in os.listdir('art')): z.write(f,f)
    print(len(z.namelist()),'files')
P
