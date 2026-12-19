"""Local CLI termination only. No project, account, login or RPC commands."""
from importlib.metadata import version
from pathlib import Path
import os
import subprocess
import tempfile
from common import ROOT, finish

def probe():
    rows=[]
    with tempfile.TemporaryDirectory(prefix="fg3-cli-") as home:
        env={k:v for k,v in os.environ.items() if k.upper() in
             ("PATH","SYSTEMROOT","WINDIR","TEMP","TMP","PATHEXT","COMSPEC","SYSTEMDRIVE")}
        for key in ("HOME","USERPROFILE","APPDATA","LOCALAPPDATA","XDG_CONFIG_HOME","CLOUDSDK_CONFIG"):
            env[key]=home
        env.update(HTTP_PROXY="http://127.0.0.1:1",HTTPS_PROXY="http://127.0.0.1:1",
                   CI="true",FIREBASE_CLI_DISABLE_USAGE="1",NO_UPDATE_NOTIFIER="1",npm_config_offline="true")
        def run(cmd,merged=False):
            return subprocess.run(cmd,env=env,cwd=home,stdin=subprocess.DEVNULL,
                stderr=subprocess.STDOUT if merged else subprocess.PIPE,stdout=subprocess.PIPE,timeout=40)
        node=run(["node","-p","process.version+' uv/'+process.versions.uv"]).stdout.decode().strip()
        npm=run(["npm.cmd","--version"]).stdout.decode().strip()
        for i in range(8):
            p=run(["node",str(ROOT/"node_modules/firebase-tools/lib/bin/firebase.js"),"--version"],i%2)
            output=p.stdout+(p.stderr or b"")
            rows.append(dict(merged=bool(i%2),exit=p.returncode,expected_version=b"15.40.0" in output,
                assertion=b"assertion" in output.lower(),uv_error=b"uv_close" in output.lower()))
    return dict(node=node,npm=npm,firebase_version_trials=rows,
                sdk={k:version(k) for k in ("google-auth","google-cloud-firestore","firebase-admin","cryptography")})

if __name__=="__main__":
    finish("diagnostics",probe())
