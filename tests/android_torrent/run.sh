# The real Underpass and Grabbit on an emulator, against a test server and seeder on this machine.
set -uo pipefail
HERE=$PWD/tests/android_torrent
OUT=$PWD/out
mkdir -p "$OUT"
export PATH="$ANDROID_HOME/platform-tools:$PATH"
failed=0
check() { if eval "$2"; then echo "PASS  $1" | tee -a "$OUT/result.txt"; else echo "FAIL  $1" | tee -a "$OUT/result.txt"; failed=1; fi; }
ui() { python3 -I "$HERE/ui.py" "$@"; }
shot() { timeout 30 adb exec-out screencap -p >"$OUT/$1.png"; echo "--- $1: $(ui dump)"; }
sent() { tail -n 1 "$OUT/seed.log" | sed 's/.*sent=\([0-9]*\).*/\1/'; }

sudo ip addr add 203.0.113.5/32 dev lo
sudo ip addr add 203.0.113.80/32 dev lo
sudo apt-get install -y -q python3-libtorrent >/dev/null || { sudo apt-get update -q >/dev/null && sudo apt-get install -y -q python3-libtorrent >/dev/null; }
/usr/bin/python3 -c "import libtorrent" || exit 1
GOBIN=$PWD/bin CGO_ENABLED=0 go install -tags with_utls github.com/sagernet/sing-box/cmd/sing-box@v1.14.11
./bin/sing-box run -c "$HERE/server.json" >"$OUT/server.log" 2>&1 &
sudo python3 -I "$HERE/server.py" >"$OUT/probe.log" 2>&1 &
sudo tcpdump -i lo -n -U -w "$OUT/seeder-side.pcap" host 203.0.113.5 >/dev/null 2>&1 &
/usr/bin/python3 -I "$HERE/seed.py" >"$OUT/seed.log" 2>&1 &

export ANDROID_AVD_HOME=$PWD/avd
mkdir -p "$ANDROID_AVD_HOME"
echo no | "$(find "$ANDROID_HOME/cmdline-tools" -name avdmanager | sort -V | tail -n 1)" create avd -n t -k "system-images;android-33;default;x86_64" -d pixel_4 --force >/dev/null
"$ANDROID_HOME/emulator/emulator" -avd t -no-window -no-audio -no-boot-anim -no-snapshot -gpu swiftshader_indirect \
  -memory 4096 -partition-size 6000 >"$OUT/emulator.log" 2>&1 &
timeout 300 adb wait-for-device || { echo "the emulator did not start"; cat "$OUT/emulator.log"; exit 1; }
timeout 600 sh -c 'until [ "$(adb shell getprop sys.boot_completed | tr -d "\r")" = 1 ]; do sleep 3; done'
adb root && sleep 3 && adb wait-for-device
adb shell 'settings put global hide_error_dialogs 1; settings put system screen_off_timeout 1800000; svc power stayon true; wm dismiss-keyguard'
adb install -g u.apk && adb install -g g.apk || exit 1
adb shell appops set space.vortexmc.underpass ACTIVATE_VPN allow
adb shell "am start -W -n space.vortexmc.underpass/.MainActivity --es testlink 'vless://11111111-2222-3333-4444-555555555555@10.0.2.2:18443?security=none#Test'" >/dev/null
sleep 3

# Every packet that leaves the phone for the seeder outside the tunnel shows up on a real interface.
IFACES=$(adb shell 'ls /sys/class/net' | tr -d '\r' | grep -E '^(eth|wlan|radio)[0-9]*$' | tr '\n' ' ')
echo "interfaces: $IFACES"
for i in $IFACES; do adb shell "nohup tcpdump -i $i -n -U -w /data/local/tmp/$i.pcap host 203.0.113.5 >/dev/null 2>&1 &"; done
sleep 3
packets() { local n=0; for i in $IFACES; do n=$((n + $(adb shell "tcpdump -n -r /data/local/tmp/$i.pcap 2>/dev/null | wc -l" | tr -d '\r'))); done; echo $n; }
adb shell 'echo x | toybox nc -w 5 203.0.113.5 6881' >/dev/null 2>&1
sleep 3
control=$(packets)
check "the capture sees traffic that goes outside the tunnel (control: $control packets)" '[ "$control" -gt 0 ]'

MAGNET=$(cat magnet.txt)
open_magnet() { adb shell "am start -W -a android.intent.action.VIEW -d '$MAGNET'" >/dev/null; }
# Without Underpass: the sheet says so, and nothing is sent.
open_magnet
check "a tapped magnet link opens Grabbit's sheet" 'ui has "Add torrent|Test show"'
sleep 8
shot 1-underpass-off
check "without Underpass nothing reaches the seeder" '[ "$(packets)" -eq "$control" ] && [ "$(sent)" -eq 0 ]'

vpn() { adb shell "am $1 -n space.vortexmc.underpass/.Vpn $2" >/dev/null; }
vpn start-foreground-service ""
sleep 15
adb shell 'ip addr; ip rule; ip route show table all' >"$OUT/net.txt" 2>&1
adb shell "nohup tcpdump -i tun0 -n -U -w /data/local/tmp/tun0.pcap host 203.0.113.5 >/dev/null 2>&1 &"
# The first try at a single peer can be lost, and the next one is a minute later.
check "the file list arrives through the tunnel" 'ui has "3 of 3 files.*" || ui has "3 of 3 files.*" || ui has "3 of 3 files.*"'
if [ $failed -ne 0 ]; then
  adb shell 'tcpdump -n -r /data/local/tmp/tun0.pcap 2>/dev/null | head -n 80' >"$OUT/tun0.txt"
  adb logcat -d -s LT | head -n 1500 >"$OUT/lt.txt"
  cat "$OUT/lt.txt" | cut -c1-220 | head -n 120
  sudo tcpdump -n -r "$OUT/seeder-side.pcap" 2>/dev/null | head -n 60
  adb shell 'tcpdump -n -r /data/local/tmp/tun0.pcap 2>/dev/null | head -n 30'
  adb logcat -d | grep -E "LT |VM  |AndroidRuntime|FATAL|DEBUG   :|underpass|Underpass|Vpn|grabbit" | grep -vE "stats|DHT|avc:|LOG " | tail -n 120 | tee "$OUT/logcat.txt" | cut -c1-240
  adb shell 'ps -A | grep -E "grabbit|underpass"; ip addr show tun0'
  shot fail
  exit 1
fi
shot 2-files
check "nothing went outside the tunnel so far" '[ "$(packets)" -eq "$control" ]'
ui tap "Download"
# The notice lasts three seconds, less than a look through uiautomator takes: pictures instead.
for i in 1 2 3 4; do adb exec-out screencap -p >"$OUT/notice-on-$i.png"; done
sleep 25
shot 3-downloading
first=$(sent)
check "it downloads through the tunnel ($first bytes)" '[ "$first" -gt 1000000 ]'
check "nothing outside the tunnel while downloading" '[ "$(packets)" -eq "$control" ]'

# The hard case: Underpass dies without saying anything.
adb shell am force-stop space.vortexmc.underpass
sleep 12
a=$(sent); sleep 20; b=$(sent)
shot 4-underpass-killed
check "nothing more arrives once Underpass is gone ($a, $b)" '[ $((b - a)) -lt 100000 ]'
check "no packet left outside the tunnel after the kill ($(packets))" '[ "$(packets)" -eq "$control" ]'
ui tap "See what waits"
check "the job says it waits for Underpass" 'ui has ".*Waiting for Underpass.*"'
shot 4b-waiting
adb shell input keyevent BACK

# And back.
adb shell "am start -W -n space.vortexmc.underpass/.MainActivity" >/dev/null
vpn start-foreground-service ""
sleep 5
adb shell "am start -W -n com.grabbit.android/.MainActivity" >/dev/null
sleep 25
c=$(sent)
shot 5-resumed
check "it goes on once Underpass is back ($b, $c)" '[ $((c - b)) -gt 500000 ]'

# An ordinary disconnect.
vpn startservice "-a space.vortexmc.underpass.STOP"
sleep 12
a=$(sent); sleep 20; b=$(sent)
shot 6-disconnected
check "nothing more arrives after Disconnect ($a, $b)" '[ $((b - a)) -lt 100000 ]'
check "no packet left outside the tunnel after Disconnect" '[ "$(packets)" -eq "$control" ]'

vpn start-foreground-service ""
sleep 5
adb shell "am start -W -n com.grabbit.android/.MainActivity" >/dev/null
folder="/sdcard/Download/Grabbit"
for _ in $(seq 1 90); do
  [ "$(adb shell "find $folder -type f | wc -l" 2>/dev/null | tr -d '\r')" = 3 ] && break
  sleep 5
done
sleep 5
shot 7-done
adb shell "find $folder -type f" | tee "$OUT/files.txt"
for f in "episode 1.mp4" "episode 2.mp4" "notes.txt"; do
  want=$(md5sum "data/Test show/$f" | cut -d' ' -f1)
  got=$(adb shell "find $folder -name '$f' -exec md5sum {} +" | cut -d' ' -f1)
  check "$f arrived whole" '[ -n "$got" ] && [ "$want" = "$got" ]'
done
sleep 10
adb pull "$folder" "$OUT/got" >/dev/null 2>&1
python3 -I "$HERE/compare.py" "data/Test show" "$OUT/got" | tee "$OUT/compare.txt"
check "no seeding: the seeder has no peer left" 'tail -n 1 "$OUT/seed.log" | grep -q "peers=0"'
check "no packet ever left outside the tunnel" '[ "$(packets)" -eq "$control" ]'

check "Grabbit never crashed" '! adb logcat -d | grep -E "Fatal signal|FATAL EXCEPTION|>>> com.grabbit" '
# A real, freely licensed torrent (Sintel, Blender Foundation, CC BY) from strangers, through the same tunnel.
SINTEL='magnet:?xt=urn:btih:08ada5a7a6183aae1e09d831df6748d566095a10&dn=Sintel&tr=udp%3A%2F%2Ftracker.opentrackr.org%3A1337&tr=udp%3A%2F%2Fexplodie.org%3A6969&tr=udp%3A%2F%2Ftracker.torrent.eu.org%3A451'
adb shell "am start -W -a android.intent.action.VIEW -d '$SINTEL'" >/dev/null
if ui has "[0-9]+ of [0-9]+ files.*" || ui has "[0-9]+ of [0-9]+ files.*" || ui has "[0-9]+ of [0-9]+ files.*"; then
  shot 8-sintel
  ui tap "Download"
  for _ in $(seq 1 120); do
    [ -n "$(adb shell "find $folder -name Sintel.mp4" | tr -d '\r')" ] && break
    sleep 5
  done
  size=$(adb shell "find $folder -name Sintel.mp4 -exec stat -c %s {} +" | tr -d '\r')
  check "Sintel arrived, checked against its own checksums (${size:-nothing} bytes)" '[ "$size" = 129241752 ]'
else
  check "Sintel's file list arrived" false
fi
shot 9-sintel
check "no packet to the test seeder ever left outside the tunnel" '[ "$(packets)" -eq "$control" ]'

for i in $IFACES; do adb pull "/data/local/tmp/$i.pcap" "$OUT/" >/dev/null 2>&1; done
adb logcat -d -s VM | tee "$OUT/vm.txt"
adb logcat -d -s LT | tail -n 1500 >"$OUT/lt.txt"
adb logcat -d | grep -iE "grabbit|libtorrent|AndroidRuntime|underpass" | tail -n 1500 >"$OUT/logcat.txt"
cat "$OUT/result.txt"
exit $failed
