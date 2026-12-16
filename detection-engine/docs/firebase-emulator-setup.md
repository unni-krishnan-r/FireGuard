# D3-T11 | Local Firebase setup and Windows compatibility

16 December 2026 · Tested on Windows x64 with CPython 3.13.14, Node 24.13.0 and npm 11.6.2. All paths below start at the repository root. No system Java change, account, project provisioning, billing, Firebase login, firewall exception or production credential is needed.

## Installed components

| Component | Verified version or location |
|---|---|
| Firebase CLI, including Auth emulator | firebase-tools 15.40.0 in node_modules. Its npm engines include Node 24. |
| Modular JavaScript client | firebase 13.5.1 |
| Microsoft OpenJDK | 25.0.5.1+2 LTS under detection-engine/generated/firebase, matched Microsoft ZIP checksum |
| Firestore Standard emulator | cloud-firestore-emulator-v1.22.0.jar in the project cache, SHA-256 `9b6498b7f62714d67f48f59b3818883cd682dbcd46b9f59511de81c97bb5166c` |
| Existing .venv | firebase-admin 7.8.0, google-cloud-firestore 2.34.3, google-api-core 2.46.2, google-auth 2.63.7, grpcio and grpcio-status 1.83.1, protobuf 6.33.6 |

The [CLI runtime check](https://github.com/firebase/firebase-tools/blob/master/src/emulator/commandUtils.ts) targets JDK 25 with a minimum of 21 for the reviewed release. The [Admin SDK](https://firebase.google.com/docs/admin/setup) supports Python 3.10+. Keep Unity's JDK and system PATH unchanged.

## Windows Code Integrity investigation

The unsigned native component is `grpc/_cython/cygrpc.cp313-win_amd64.pyd`. Windows Code Integrity recorded [enforced event 3077](https://learn.microsoft.com/en-us/windows/security/application-security/application-control/app-control-for-business/operations/event-id-explanations) alongside 3033. The recorded flat hashes match the native members of the official Windows wheels. The same filename occurs across releases.

| grpcio | Native SHA-256 | Result on this host |
|---|---|---|
| 1.86.1 | `d67e4ad44be31f959a00738b2c059c7705a5a238ddd0aeea573b6f08a2ba383d` | Blocked twice. Firestore import failed before any RPC. |
| 1.82.3 | `601167098a4f32ed623a7a13e11ebeb68f64e059eb0508abdf237bb03683c604` | Blocked. |
| 1.78.0 | Intermediate compatibility trial | Loaded and passed emulator checks. Google warned of a future 1.83.0 minimum. Superseded. |
| 1.83.1 | `f2bdb008cafa3d3c9203b633283113cc084698afe9c7fa06c0d1fd7f5ee3eed7` | Loaded under unchanged policy. Final Python and emulator checks passed. |

pip installed [grpcio 1.83.1 from PyPI](https://pypi.org/project/grpcio/1.83.1/). Metadata requires Python >=3.10 and the non-yanked cp313-cp313-win_amd64 wheel targets this interpreter and architecture. A fresh in-memory download from files.pythonhosted.org matched PyPI's SHA-256 `2e57af456385491a76e13c4aada8c8f43a8e47051e06ea97a9dbe2a49654e6db`. All 61 installed files under grpc/ matched the wheel. Get-AuthenticodeSignature reports **NotSigned** and the PyPI file has no published provenance attestation. These checks establish byte equality with the distribution. They do not certify publisher identity, explain why Windows permitted that release or promise acceptance on another machine.

**Recommendation.** Retain the verified pair at 1.83.1 in this demo environment. Recheck imports, hash, upstream advisories and emulator tests on any change. If policy blocks it again, preserve the report and pause Firebase integration for controller review. Do not unblock files, add exclusions, change policy, open firewall access or install an unofficial binary.

The [Admin Firestore factory](https://firebase.google.com/docs/reference/admin/python/firebase_admin.firestore) exposes app and database ID. Its [high-level Python client requires gRPC](https://docs.cloud.google.com/python/docs/reference/firestore/latest/google.cloud.firestore_v1.client.Client). The installed lower-level Google package includes REST transport code but imports gRPC during package initialization. There is no drop-in REST flag for this adapter. The [official Firestore REST API](https://firebase.google.com/docs/firestore/use-rest-api) and [emulator REST endpoint](https://firebase.google.com/docs/emulator-suite/connect_firestore) offer an alternative if separately authorized. That would require explicit create preconditions, byte equality checks, deadlines and error mapping. No REST replacement or provider change was made. The Auth import worked even during the block. Local detection has no required import of the Firebase adapter.

## Installation record and reproduction

Use separate PowerShell sessions for these blocks. The first guessed checksum suffix returned HTML. Verification stopped before extraction. The following corrected procedure uses [Microsoft's published link](https://learn.microsoft.com/en-us/java/openjdk/download). Verified ZIP SHA-256 `0c5f4cbd780990d48727d7b65a7be042936548938b286587748f1c71415cf8ee`.

~~~powershell
$ErrorActionPreference='Stop'
$dir="detection-engine\generated\firebase"
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$url='https://aka.ms/download-jdk/microsoft-jdk-25.0.5.1-1-windows-x64.zip'
curl.exe -fsSL --retry 2 "$url.sha256sum.txt" -o "$dir\jdk.sha256"
if($LASTEXITCODE){exit $LASTEXITCODE}
curl.exe -fsSL --retry 2 $url -o "$dir\jdk.zip"
if($LASTEXITCODE){exit $LASTEXITCODE}
$hash=(Get-FileHash "$dir\jdk.zip").Hash
if($hash -ne ((Get-Content -Raw "$dir\jdk.sha256") -split '\s+')[0]){throw 'JDK hash mismatch'}
$hash
tar.exe -xf "$dir\jdk.zip" -C $dir
if($LASTEXITCODE){exit $LASTEXITCODE}
$java=(Get-ChildItem "$dir\jdk*\bin\java.exe").FullName
& $java -version
~~~

Exact npm install commands. The dependency inputs for review are package.json and package-lock.json. Use npm.cmd ci in a fresh checkout with the lockfile.

~~~powershell
npm.cmd install --save-dev --save-exact firebase-tools@15.40.0 --registry=https://registry.npmjs.org --no-audit --no-fund
if($LASTEXITCODE){exit $LASTEXITCODE}
npm.cmd install --save-exact firebase@13.5.1 --registry=https://registry.npmjs.org --no-audit --no-fund
if($LASTEXITCODE){exit $LASTEXITCODE}
npm.cmd ls --depth=0
~~~

The initial Python installation used the first command below. For the compatibility trials the second command was run with both package versions set successively to 1.82.3, 1.78.0 and finally 1.83.1. Do not repeat failed trials. To reproduce the final environment in a fresh compatible project venv, install the reviewed requirements.lock directly, which includes the original test and research pins.

~~~powershell
Set-Location detection-engine
.\.venv\Scripts\python.exe -m pip install --index-url https://pypi.org/simple --only-binary=:all: firebase-admin==7.8.0
.\.venv\Scripts\python.exe -m pip install --index-url https://pypi.org/simple --only-binary=:all: grpcio==1.83.1 grpcio-status==1.83.1
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -B -c "from firebase_admin import auth, firestore; import grpc; print(grpc.__version__)"
.\.venv\Scripts\python.exe -m pip freeze --all --exclude fireguard-detection-engine | Set-Content -Encoding ascii requirements.lock
~~~

Fresh environment alternative from the root

~~~powershell
.\detection-engine\.venv\Scripts\python.exe -m pip install --index-url https://pypi.org/simple -r detection-engine\requirements.lock
.\detection-engine\.venv\Scripts\python.exe -m pip check
~~~

Download the official Firestore emulator. Auth is part of the CLI.

~~~powershell
$env:FIREBASE_EMULATORS_PATH="$pwd\detection-engine\generated\firebase\emulators"
$env:CI="true"
$env:FIREBASE_CLI_DISABLE_USAGE="1"
$env:NO_UPDATE_NOTIFIER="1"
$env:NO_PROXY="localhost,127.0.0.1"
$env:no_grpc_proxy="localhost,127.0.0.1"
.\node_modules\.bin\firebase.cmd --version
.\node_modules\.bin\firebase.cmd setup:emulators:firestore
exit $LASTEXITCODE
~~~

## Isolated start, test and stop

~~~powershell
.\detection-engine\.venv\Scripts\python.exe -B detection-engine\tools\check_firebase.py
~~~

[The runner](../tools/check_firebase.py) uses the project CLI's emulators:exec with [firebase.json](../../firebase.json), project demo-fireguard-local and only firestore,auth. It checks fixed configuration, forces the child JVM to prefer IPv4, inspects OS TCP listeners for the emulator PIDs before and after tests and checks the configured ports are free between phases and after shutdown. No public or private inbound permission is needed. Leave Windows Firewall enabled. If an access dialog appears, cancel it. Investigate failed local checks without opening access.

Firestore 8080, Auth 9099, hub 4400, logging 4500 and the emulator's built-in websocket 9150 all used 127.0.0.1. Additional observed dynamic TCP listeners were also loopback. UI disabled. Do not expose the emulator, its exported data or its debug logs. The local services are for trusted disposable testing only.
