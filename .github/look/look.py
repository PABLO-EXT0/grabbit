import re, subprocess, sys, time
from pathlib import Path

APP = "com.grabbit.android"
OUT = Path("look")
server = subprocess.Popen([sys.executable, str(Path(__file__).with_name("server.py"))])

def adb(*a, **k): return subprocess.run(["adb", *a], capture_output=True, timeout=120, **k).stdout
def sh(line): return adb("shell", line).decode(errors="replace")
W, H = (int(n) for n in re.findall(r"(\d+)x(\d+)", sh("wm size"))[-1])
def tap(x, y): sh(f"input tap {int(x)} {int(y)}")
def shot(name, wait=2.0):
    time.sleep(wait)
    (OUT / f"{name}.png").write_bytes(adb("exec-out", "screencap -p"))
    print("shot", name, flush=True)
def place(i): tap(W * (i + .5) / 5, H * .955)   # Browser, Waiting, Now, Library, More
def seed(what):
    sh(f"am start -W -n {APP}/.SeedActivity --es set {what}")
    time.sleep(2)
def frames(name, seconds=8):
    sh(f"dumpsys gfxinfo {APP} reset"); time.sleep(seconds)
    (OUT / f"{name}.txt").write_text(sh(f"dumpsys gfxinfo {APP} framestats"))
def start(): sh(f"am start -W -n {APP}/.MainActivity"); time.sleep(3)

apk = "android/app/build/outputs/apk/debug/app-debug.apk"
print(adb("install", "-g", apk).decode())
print(sh(f"cmd package compile -m speed -f {APP}"))
sh("settings put system screen_off_timeout 1800000")
sh("settings put secure show_ime_with_hard_keyboard 0")
sh("cmd overlay enable-exclusive --category com.android.internal.systemui.navbar.gestural")
time.sleep(2)
sh("logcat -c")
start(); shot("day-0-empty", 4)
for mood in ("day", "night"):
    sh(f"cmd uimode night {'yes' if mood == 'night' else 'no'}")
    time.sleep(2)
    seed("one"); start(); shot(f"{mood}-1-one", 5)
    seed("three"); start(); shot(f"{mood}-2-three", 6)
    if mood == "day": frames("frames-three")
    place(1); shot(f"{mood}-3-waiting")
    place(0); shot(f"{mood}-4-browser", 5)
    place(3); shot(f"{mood}-5-library")
    place(4); shot(f"{mood}-6-more")
    place(2); shot(f"{mood}-7-now")
    tap(W * .92, H * .062); shot(f"{mood}-8-settings")
    sh("input keyevent BACK"); time.sleep(1)
    seed("many"); start(); shot(f"{mood}-9-many", 6)
    if mood == "day": frames("frames-many")
    place(1); shot(f"{mood}-10-waiting-many")
    place(2); time.sleep(1)
    sh(f"input swipe {W//2} {int(H*.75)} {W//2} {int(H*.4)} 400"); shot(f"{mood}-11-scrolled")
sh("cmd uimode night no"); time.sleep(1)
# cut: swipe across the stream just above the first file
seed("three"); start(); time.sleep(4)
sh(f"input swipe {int(W*.12)} {int(H*.455)} {int(W*.97)} {int(H*.455)} 250"); shot("cut-0", .3); shot("cut-1", 3)
# the banks: push the left stone in
sh(f"input swipe {int(W*.49)} {int(H*.31)} {int(W*.58)} {int(H*.31)} 700"); shot("squeezed", 5)
tap(W * .8, H * .5); shot("closer", 3); sh("input keyevent BACK"); time.sleep(1)
tap(W * .3, H * .062); time.sleep(1); shot("typing", 2)
sh("input text http://10.0.2.2:8000/film.mp4?size=90000000"); time.sleep(1); sh("input keyevent ENTER"); shot("add", 4)
sh("input keyevent BACK"); sh("input keyevent BACK"); time.sleep(1)
sh("settings put system accelerometer_rotation 0"); sh("settings put system user_rotation 1"); shot("landscape", 5)
sh("settings put system user_rotation 0"); time.sleep(3)
sh("wm size 720x1280"); sh("wm density 320"); shot("small", 5); sh("wm size reset"); sh("wm density reset")
sh("settings put global animator_duration_scale 0"); sh(f"am force-stop {APP}"); start(); shot("still", 5); frames("frames-still", 5)
sh("input keyevent HOME"); time.sleep(1); frames("frames-hidden", 5)
(OUT / "logcat.txt").write_text("\n".join(l for l in sh("logcat -d -v brief").splitlines() if re.search(r"AndroidRuntime|FATAL|Grabbit|grabbit", l))[-60000:])
server.kill()
