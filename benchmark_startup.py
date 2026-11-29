from pathlib import Path
import json, subprocess, time, sys, os
root=Path.cwd();out=root/'startup-verification';out.mkdir(exist_ok=True)
executable=Path(sys.argv[1]) if len(sys.argv)>1 else root/'qt-dist/ClearSweep.StartupBench.exe'
prefix=sys.argv[2] if len(sys.argv)>2 else 'singlefile'
results=[]
for i in range(3):
    report=out/f'{prefix}-launch-{i+1}.json'
    clock=time.perf_counter()
    environment=dict(os.environ,CLEARSWEEP_APPEARANCE_FILE=str(out/'appearance.json'))
    process=subprocess.run([str(executable),'--appearance-file',str(out/'appearance.json'),'--startup-report',str(report),'--launch-clock',str(clock),'--exit-after-startup']+(['--check-tls'] if '--check-tls' in sys.argv else []),capture_output=True,timeout=60,env=environment)
    if process.returncode or not report.exists():
        print(process.returncode,process.stdout,process.stderr);raise SystemExit('Packaged startup failed')
    data=json.loads(report.read_text());data['processExitMs']=round((time.perf_counter()-clock)*1000,1)
    assert 'inventoryReadyMs' in data,data
    results.append(data)
print(json.dumps(results,indent=2))
(out/f'{prefix}-summary.json').write_text(json.dumps(results,indent=2))
