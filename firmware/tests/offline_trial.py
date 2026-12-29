"""Compile non-deployable restart trial sketches using the Windows Arduino cache only."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
CACHE = Path(os.environ["LOCALAPPDATA"]) / "Arduino15"
CLI = CACHE.parent/"Programs/Arduino IDE/resources/app/lib/backend/resources/arduino-cli.exe"
OUT = ROOT/"firmware/build"
CORE = "3.3.0"


def extract(archive, target, checksum, only=None):
    with archive.open("rb") as src:
        if hashlib.file_digest(src, "sha256").hexdigest() != checksum.split(":")[-1].lower():
            raise ValueError("cached checksum mismatch: "+archive.name)
    print("Extracting", archive.name, flush=True)
    with zipfile.ZipFile(archive) as z:
        for entry in z.infolist():
            relative = Path(*Path(entry.filename).parts[1:])
            if entry.is_dir() or not relative.parts or (only and relative.parts[0] != only):
                continue
            dest = target/relative
            if not dest.resolve().is_relative_to(target.resolve()):
                raise ValueError("archive path")
            dest = Path("\\\\?\\" + str(dest))
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(entry) as src, dest.open("xb") as output:
                shutil.copyfileobj(src, output)


def prepare():
    OUT.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(dir=OUT, prefix="trial-"))
    print("Isolated workspace", work, flush=True)
    data = work/"data"
    data.mkdir()
    for name in ("package_index.json", "package_esp32_index.json", "library_index.json"):
        shutil.copyfile(CACHE/name, data/name)
    shutil.copytree(CACHE/"packages/builtin", data/"packages/builtin")
    package, = [p for p in json.loads((data/"package_esp32_index.json").read_bytes())["packages"]
                if p["name"] == "esp32"]
    core, = [p for p in package["platforms"] if p["version"] == CORE]
    base = data/"packages/esp32"
    files = CACHE/"staging/packages"
    extract(files/core["archiveFileName"], base/"hardware/esp32"/CORE, core["checksum"])
    for dep in core["toolsDependencies"]:
        name, version = dep["name"], dep["version"]
        if name not in ("esp-x32", "esptool_py", "esp32-arduino-libs"):
            continue
        tool, = [t for t in package["tools"] if (t["name"],t["version"]) == (name,version)]
        choices = [s for s in tool["systems"] if (files/s["archiveFileName"]).is_file()
                   and ("mingw" in s["host"] or "windows" in s["host"] or name=="esp32-arduino-libs")]
        entry = choices[0]
        extract(files/entry["archiveFileName"], base/"tools"/name/version, entry["checksum"],
                "esp32" if name=="esp32-arduino-libs" else None)
    libraries = json.loads((data/"library_index.json").read_bytes())["libraries"]
    for filename in ("DHT_sensor_library-1.4.7.zip","Adafruit_Unified_Sensor-1.1.15.zip"):
        lib = next(l for l in libraries if l["archiveFileName"]==filename)
        extract(CACHE/"staging/libraries"/filename,work/"user/libraries"/filename.split("-")[0],lib["checksum"])
    cfg = {"directories":{"data":str(data),"user":str(work/"user"),"downloads":str(work/"downloads")},
           "updater":{"enable_notification":False},"build_cache":{"path":str(work/"cache")}}
    (work/"offline.yaml").write_text(json.dumps(cfg))
    return work


def build(work, name, *, witnessed=True, headers=None):
    run = Path(tempfile.mkdtemp(dir=work, prefix="fixture-"))
    sketch = run/name
    sketch.mkdir()
    shutil.copyfile(ROOT/"firmware"/name/(name+".ino"), sketch/(name+".ino"))
    if name == "Room1":
        (sketch/"LocalConfig.h").write_text('constexpr Binding gatewayPeer{{2,0,0,0,0,1},"B41-F1-R1"};\n')
        (sketch/"EnrollmentPin.h").write_text(
            'constexpr fg3::Pin enrollmentPin{{2,0,0,0,0,2},{{2,0,0,0,0,1},"B41-F1-R1"},{1,~uint64_t(1)},{}};\n')
        (sketch/"BootContext.h").write_text('constexpr uint8_t bootContext[16]={1,2,3,4};\n')
    else:
        shutil.copyfile(ROOT/"firmware/MainUnit/FirebaseRelay.h", sketch/"FirebaseRelay.h")
        (sketch/"LocalConfig.h").write_text('constexpr Binding registry[]={{{2,0,0,0,0,2},"B41-F1-R1"}};\n')
        # Keep the radio path linked, with an invalid TLS root and reserved .invalid endpoint.
        dummy = dict(room="B41-F1-R1",database="trial.invalid")
        (sketch/"FirebaseConfig.h").write_text('namespace cloud {\n'+''.join(
            f'constexpr char {k}[]="{dummy.get(k,"offline-trial")}";\n' for k in
            ("apiKey","database","email","password","ssid","wifiPassword","acquisition","room","roots"))+'}\n')
    if headers:
        for header in (("LocalConfig.h","EnrollmentPin.h","BootContext.h") if name=="Room1"
                       else ("LocalConfig.h","FirebaseConfig.h")):
            if header == "BootContext.h" and not witnessed:
                continue
            shutil.copyfile(headers/name/header,sketch/header)
    build_dir = run/"build"
    libraries = []
    if name == "Room1":
        # Apply the early pulse timeout only to the staged DHT copy.
        lib = run/"DHT_sensor_library"
        shutil.copytree(work/"user/libraries/DHT_sensor_library",lib)
        source = lib/"DHT.cpp"
        code = source.read_text()
        for index,level in [("i","LOW"),("i + 1","HIGH")]:
            line = f"cycles[{index}] = expectPulse({level});"
            if code.count(line)!=1:
                raise ValueError("unexpected DHT source")
            code = code.replace(line,line+f"\n      if (cycles[{index}] == TIMEOUT) {{ _lastresult = false; return false; }}")
        source.write_text(code)
        libraries = ["--library",str(lib)]
    print("Build",run,flush=True)
    subprocess.run([str(CLI),"compile","--config-file",str(work/"offline.yaml"),"--jobs","4",
                    "--fqbn","esp32:esp32:esp32:FlashSize=4M,PartitionScheme=default,DebugLevel=none,EraseFlash=none",
                    "--library",str(ROOT/"firmware/libraries/FireGuardCommon"),
                    *libraries,"--build-property","compiler.cpp.extra_flags="+("-DFIREGUARD_BOOT_TRIAL=1" if witnessed else ""),
                    "--build-property","compiler.c.elf.extra_flags=-Wl,--wrap=nvs_flash_init",
                    "--build-path",str(build_dir),str(sketch)],check=True)
    elf = build_dir/(name+".ino.elf")
    data = Path(json.loads((work/"offline.yaml").read_bytes())["directories"]["data"])
    objdump = next((data/"packages/esp32/tools/esp-x32").rglob("xtensa-esp32-elf-objdump.exe"))
    assembly = subprocess.check_output([str(objdump),"-d",str(elf)],text=True)
    calls = [s for s in assembly.splitlines() if "call" in s and "<__wrap_nvs_flash_init>" in s]
    if len(calls)<2:
        raise ValueError("NVS wrapper not established")
    print(name, "NVS guard calls",len(calls), "private" if headers else "fixture only",flush=True)
    return build_dir/(name+".ino.bin")


if __name__ == "__main__":
    work = Path(sys.argv[1]).resolve() if len(sys.argv)>1 else prepare()
    if work.parent != OUT or not work.name.startswith("trial-"):
        raise ValueError("isolated workspace required")
    for sketch in sys.argv[2:]:
        if sketch not in ("MainUnit","Room1"):
            raise ValueError("unknown sketch")
        build(work,sketch)
