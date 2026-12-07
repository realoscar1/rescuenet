"""Start two local gateways and open their dashboards. No pip needed."""
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

root = Path(__file__).resolve().parent
processes=[]
try:
    for zone,port,peer_port in [('A',5000,5001),('B',5001,5000)]:
        processes.append(subprocess.Popen([sys.executable,'application/app.py','--zone',zone,'--port',str(port),'--peer',f'http://127.0.0.1:{peer_port}','--simulate','--preview'],cwd=root))
    time.sleep(1)
    if any(p.poll() is not None for p in processes):
        raise RuntimeError('Um gateway não arrancou. Confirma que as portas 5000 e 5001 estão livres.')
    print('Zona A: http://127.0.0.1:5000 | Zona B: http://127.0.0.1:5001',flush=True)
    webbrowser.open('http://127.0.0.1:5000')
    webbrowser.open('http://127.0.0.1:5001')
    while all(p.poll() is None for p in processes):
        time.sleep(1)
except KeyboardInterrupt:
    pass
finally:
    for p in processes:
        if p.poll() is None:
            p.terminate()
    for p in processes:
        p.wait()
