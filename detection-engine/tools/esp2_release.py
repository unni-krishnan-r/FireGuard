"""H5.3-I. Private, local-only ESP2 initial enrollment artifacts. No serial I/O."""
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import uuid

from detection_engine.binding import Binding
from detection_engine.delivery import encode
import generation_recovery as rec
import prepare_fg3 as fg
import prepare_initial as initial
from section1_capture import _Protected
from section1_reservation import decode_nvs, require, save_record

FW = Path(__file__).resolve().parents[2]/"firmware"
ROOM = "B1-F1-R101"
BOARD = ("ESP2", "ESP-M")
APPS = ("InitialEnroll", "Room1", "MainUnit")
SIZE, APP, END = 0x400000, 0x10000, 0x150000
NVS = slice(0x9000, 0xe000)
LOCAL_ONLY = b'''#if __has_include("FirebaseConfig.h") || defined(FIREGUARD_BOOT_TRIAL)
#error "Local USB only"
#endif
'''


def sha(data):
    return hashlib.sha256(data).hexdigest()


def protect(path, data):
    save_record(rec.regular(path), encode(data).encode())


def layout(data):
    return sha(data[:NVS.start]+data[NVS.stop:APP])


def eligible(board, data):
    require(len(data) == SIZE and layout(data) == rec.LAYOUT)
    # No other bootable slot. Never repair a layout or clean up previous use.
    require(data[END:END+32] == b"\xff"*32)
    if board == "ESP2":
        namespaces, _ = decode_nvs(data[NVS])
        require(b"fireguard3" not in namespaces.values() and b"fireguard3" not in data[NVS])


def save_backup(folder, board, mac, data):
    require(board in BOARD and len(data) == SIZE)
    fg._mac(mac)
    header = encode(dict(board=board, station=mac, size=SIZE, digest=sha(data))).encode()
    save_record(rec.regular(folder/(board+".dpapi")), header+b"\n"+data)


def backup(folder, board):
    require(board in BOARD)
    path = rec.regular(rec.regular(folder)/(board+".dpapi"))
    header, data = _Protected(path).read_bytes().split(b"\n", 1)
    info = json.loads(header, object_pairs_hook=fg._unique)
    mac = info["station"]
    fg._mac(mac)
    require(len(data) == SIZE and info == dict(board=board, station=mac, size=SIZE, digest=sha(data)))
    return mac, data


def plan_for(local, station, gateway):
    binding = replace(local, nodes=((ROOM, "ESP2"),), demo_id=str(uuid.uuid4()),
                      acquisition_id=str(uuid.uuid4()))
    return dict(binding=binding.public(), gateway=dict(mac=gateway, registry={ROOM:station}),
                stations=[dict(room=ROOM, alias="ESP2", mac=station, gateway_mac=gateway)])


def inputs(folder):
    return dict(plan=folder/"plan.json", bundle=folder/"bundle", enrollment=folder/"master.dpapi",
                trusted_minimum="0", approved_floor="0")


def stage(folder, plan, key):
    """Only for independently documented new hardware approved for zero."""
    binding = Binding.parse(encode(plan["binding"]))
    require(binding.environment == "operational" and not binding.destination
            and binding.nodes == ((ROOM, "ESP2"),))
    headers = fg._headers(plan, binding)
    document = dict(acquisition_id=binding.acquisition_id, nodes={"ESP2":key.hex()})
    fg._stage(folder, {"plan.json":encode(plan)})
    protect(folder/"master.dpapi", document)
    fg._stage(folder/"bundle", {**headers, "binding.json":encode(binding.public())})
    protect(folder/"bundle/enrollment.json.dpapi", document)
    _, header, verified = initial._verified(**inputs(folder))
    require(secrets.compare_digest(key, verified))
    fg._stage(folder/"pin", {"EnrollmentPin.h":header})
    for name in APPS:
        src = (FW/name/(name+".ino")).read_text(encoding="utf8")
        files = {name+".ino":LOCAL_ONLY.decode()+src}
        if name != "MainUnit":
            files["EnrollmentPin.h"] = header
        if name != "InitialEnroll":
            files["LocalConfig.h"] = headers[f"firmware/{name}/LocalConfig.h"]
        fg._stage(folder/name, files)


def compile_apps(folder):
    cli = Path(os.environ["LOCALAPPDATA"])/"Programs/Arduino IDE/resources/app/lib/backend/resources/arduino-cli.exe"
    cache = FW/"build/trial-p0wvx0ac"
    opts = json.loads((cache/"offline.yaml").read_bytes())
    require(opts["updater"]["enable_notification"] is False)
    opts["build_cache"] = {"path":str(folder/"cache")}
    with (folder/"offline.yaml").open("x") as f:
        json.dump(opts, f)
    bin_dir = cache/"data/packages/esp32/tools/esp-x32/2411/bin"
    fqbn = "esp32:esp32:esp32:FlashSize=4M,PartitionScheme=default,DebugLevel=none,EraseFlash=none"
    result = {}
    for name in APPS:
        print("Compiling", name, flush=True)
        build = folder/("build-"+name)
        subprocess.run([cli, "compile", "--config-file", folder/"offline.yaml", "--fqbn", fqbn,
                        "--library", FW/"libraries/FireGuardCommon", "--libraries", cache/"user/libraries",
                        "--warnings", "all", "--jobs", "4", "--build-property",
                        "compiler.c.elf.extra_flags=-Wl,--wrap=nvs_flash_init",
                        "--build-path", build, folder/name], check=True, capture_output=True, timeout=900)
        elf = build/(name+".ino.elf")
        def dump(*args):
            return subprocess.run([bin_dir/"xtensa-esp32-elf-objdump.exe", *args, elf],
                                  check=True, capture_output=True, timeout=60).stdout
        init = dump("-d", "--disassemble=initArduino")
        require(init.count(b"<__wrap_nvs_flash_init>") == 2 and b"<nvs_flash_init>" not in init)
        symbols = dump("-Ct")
        require(b" nvs_flash_init" in symbols and b"__wrap_nvs_flash_init" in symbols)
        if name == "MainUnit":
            require(b"relay::" not in symbols and b"cloud::" not in symbols)
        merged = (build/(name+".ino.merged.bin")).read_bytes()
        image = (build/(name+".ino.bin")).read_bytes()
        require(layout(merged) == rec.LAYOUT and merged[APP:APP+len(image)] == image)
        validate_image(name, image)
        result[name] = sha(image)
    return result


def validate_image(name, image):
    require(name in APPS and image[:1] == b"\xe9" and 0 < len(image) <= END-APP)
    require((b"FG3 WAIT" in image) == (name == "InitialEnroll"))
    require(not any(token in image for token in (b"FG3 REKEY", b"firebaseio.com", b"firebasedatabase.app",
                                                 b"securetoken.googleapis.com", b"identitytoolkit.googleapis.com")))
    if name == "MainUnit":
        require(b"[RX] ready=" in image and b"DATA3," in image)


def profile(folder, local, station, gateway, retired):
    args = inputs(folder)
    plan = json.loads(fg._input(args["plan"]).read_bytes(), object_pairs_hook=fg._unique)
    binding = Binding.parse(encode(plan["binding"]))
    expected = plan_for(local, station, gateway)
    for field in ("demo_id", "acquisition_id"):
        require(plan["binding"][field] not in (local.demo_id, local.acquisition_id))
        expected["binding"][field] = plan["binding"][field]
    require(plan == expected)
    environment, pin, key = initial._verified(**args)
    require(environment == "operational" and key not in retired)
    require(fg._input(folder/"pin/EnrollmentPin.h").read_text() == pin)
    return binding, key


def images(folder):
    result = {}
    for name in APPS:
        build = rec.regular(folder/("build-"+name))
        image = fg._input(build/(name+".ino.bin")).read_bytes()
        validate_image(name, image)
        result[name] = image
    return result
