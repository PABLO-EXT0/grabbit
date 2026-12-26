set -euo pipefail
SDKMANAGER=$(find "$ANDROID_HOME/cmdline-tools" -name sdkmanager -type f | sort -V | tail -n 1)
yes | "$SDKMANAGER" --licenses >/dev/null 2>&1 || true
"$SDKMANAGER" "platforms;android-37.2" "platforms;android-37.0" "platforms;android-36" "build-tools;36.0.0" \
  "ndk;28.2.13676358" emulator platform-tools "system-images;android-33;default;x86_64" >/dev/null
keytool -genkeypair -keystore test.jks -storepass android -keypass android -alias t -keyalg RSA -validity 2 -dname CN=test
DIGEST=$(keytool -list -v -keystore test.jks -storepass android | sed -n 's/.*SHA256: //p' | tr -d ':' | tr A-F a-f)
# The two apps trust each other's release certificate: here, the throwaway one.
sed -i "s/const val CERTIFICATE = \"329f4f9a[0-9a-f]*\"/const val CERTIFICATE = \"$DIGEST\"/" underpass/app/src/main/java/space/vortexmc/underpass/Pause.kt
sed -i "s/const val CERTIFICATE = \"c2c31d96[0-9a-f]*\"/const val CERTIFICATE = \"$DIGEST\"/" android/app/src/main/java/com/grabbit/android/core/Underpass.kt
# A way to add the test server without typing it.
sed -i 's|^        store = Store(this)$|        store = Store(this)\n        intent.getStringExtra("testlink")?.let { store.add(it) }|' underpass/app/src/main/java/space/vortexmc/underpass/MainActivity.kt
grep -q testlink underpass/app/src/main/java/space/vortexmc/underpass/MainActivity.kt
# Every word of the torrent engine goes to the log, in this test build only.
python3 - <<'PY'
p = "android/app/src/main/java/com/grabbit/android/engine/TorrentEngine.kt"
s = open(p).read()
log = """        opened.addListener(object : AlertListener {
            override fun types(): IntArray? = null
            override fun alert(alert: Alert<*>) {
                android.util.Log.i("LT", alert.type().toString() + " " + alert.message())
            }
        })
        opened.start(SessionParams(settings))"""
s = s.replace("        opened.start(SessionParams(settings))", log)
s = s.replace(".connectionsLimit(100)", ".connectionsLimit(100)\n            .setInteger(settings_pack.int_types.alert_mask.swigValue(), 0x7ff7bfff)")
open(p, "w").write(s)
p = "android/app/src/main/java/com/grabbit/android/ui/MainViewModel.kt"
s = open(p).read()
old = "val state = withContext(Dispatchers.IO) { downloadManager.underpass() }"
assert old in s
s = s.replace(old, old + '\n                android.util.Log.i("VM", "underpass $state")', 1)
s = s.replace("} catch (e: TunnelGone) {", '} catch (e: TunnelGone) {\n                    android.util.Log.i("VM", "gone", e)')
s = s.replace("val found = downloadManager.torrentContents(magnet)", 'val found = downloadManager.torrentContents(magnet)\n                    android.util.Log.i("VM", "found ${found.files.size}")')
open(p, "w").write(s)
PY
for v in 9.9.4 8.14.3; do
  curl -sSfL -o g.zip "https://services.gradle.org/distributions/gradle-$v-bin.zip" && unzip -q g.zip -d "$HOME"
done
(cd underpass && ANDROID_NDK_HOME="$ANDROID_HOME/ndk/28.2.13676358" ABI=amd64 engine/build.sh >../engine.log 2>&1 \
  || { tail -30 ../engine.log; exit 1; })
(cd underpass && "$HOME/gradle-9.9.4/bin/gradle" -q :app:assembleRelease -Pabi=x86_64)
(cd android && "$HOME/gradle-8.14.3/bin/gradle" -q assembleRelease -PtestAbi=x86_64 -PgrabbitVersion=9.9.9)
SIGN="$ANDROID_HOME/build-tools/36.0.0/apksigner sign --ks test.jks --ks-pass pass:android"
$SIGN --out u.apk underpass/app/build/outputs/apk/release/app-release-unsigned.apk
$SIGN --out g.apk android/app/build/outputs/apk/release/app-release-unsigned.apk
