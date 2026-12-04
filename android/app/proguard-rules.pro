-keep class com.yausername.** { *; }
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
