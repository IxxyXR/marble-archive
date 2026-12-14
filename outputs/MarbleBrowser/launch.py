import subprocess,sys,webbrowser,time,urllib.request
from pathlib import Path
url='http://127.0.0.1:8765/'
def running():
    try:
        with urllib.request.urlopen(url+'ready',timeout=2) as r:
            return r.read(64)==b'MarbleBrowser'
    except OSError:
        return False
if not running():
    folder=Path(__file__).resolve().parent
    with (folder/'server.log').open('ab') as log:
        process=subprocess.Popen([sys.executable,'-u',str(folder/'browser.py')],cwd=folder,
          creationflags=subprocess.CREATE_NO_WINDOW,stdout=log,stderr=log,stdin=subprocess.DEVNULL)
    print('Loading the local archive...')
    for _ in range(90):
        time.sleep(1)
        if running():break
        if process.poll() is not None:break
    if not running():sys.exit('Could not start the gallery. Check E: and server.log.')
webbrowser.open(url)
