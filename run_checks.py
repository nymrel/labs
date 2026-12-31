"""Run isolated lane and engine tests with standard library only."""
import os, subprocess, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
env={**os.environ,"PYTHONPATH":os.pathsep.join([str(ROOT/"src"),str(ROOT)])}
commands=[("engine",ROOT,[sys.executable,"-B","-m","unittest","discover","-s","tests","-p","test_*.py","-v"])]
for name in ("sky","earth","materials","biodiversity","connections","history"):
    commands.append((name,ROOT/"lanes"/name,[sys.executable,"-B","-m","unittest","discover","-s",".","-p","test_*.py","-v"]))
result=0
for name,cwd,cmd in commands:
    print(f"--- {name} ---",flush=True)
    p=subprocess.run(cmd,cwd=cwd,env=env)
    if p.returncode: result=1
raise SystemExit(result)
