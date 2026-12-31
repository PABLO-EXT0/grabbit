-keep class com.yausername.** { *; }
# The torrent engine's native side calls these by name.
-keep class org.libtorrent4j.** { *; }
-keep class com.fasterxml.jackson.** { *; }
-keep class com.google.gson.** { *; }
-keep class org.apache.commons.** { *; }
-keep class okhttp3.** { *; }
-keep class okio.** { *; }

-dontwarn com.yausername.**
-dontwarn com.fasterxml.jackson.**
-dontwarn org.apache.commons.**
-dontwarn okhttp3.**
-dontwarn okio.**
-dontwarn org.jsoup.**

-keepclassmembers class * {
    @android.webkit.JavascriptInterface <methods>;
}

# GeckoView (its own consumer rules keep the JNI surface; these cover what is only reached by name).
-keep class org.mozilla.geckoview.** { *; }
-keep class org.mozilla.gecko.** { *; }
-dontwarn java.beans.**
-dontwarn org.yaml.snakeyaml.**
