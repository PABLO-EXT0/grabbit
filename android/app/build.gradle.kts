import java.util.Properties

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.ksp)
}

// One version for the desktop app, the extension and this app.
val appVersion = (findProperty("grabbitVersion") as String?)
    ?: Regex("__version__ = \"([0-9.]+)\"").find(rootProject.file("../grabbit/__init__.py").readText())!!.groupValues[1]
val (major, minor, patch) = appVersion.split(".").map { it.toInt() }

// The release key never lives in the repository: CI passes these, a local build uses keystore.properties.
val keystoreProps = Properties().apply {
    rootProject.file("keystore.properties").takeIf { it.exists() }?.inputStream()?.use { load(it) }
}
fun secret(env: String, property: String): String? =
    System.getenv(env)?.takeIf { it.isNotEmpty() } ?: keystoreProps.getProperty(property)
val releaseStore = secret("GRABBIT_KEYSTORE", "storeFile")?.let { rootProject.file(it) }

// arm64 ships; -PtestAbi=x86_64 is for trying the same code on an emulator.
val testAbi = (findProperty("testAbi") as String?) ?: "arm64-v8a"

android {
    namespace = "com.grabbit.android"
    compileSdk {
        version = release(37) { minorApiLevel = 2 }
    }

    defaultConfig {
        applicationId = "com.grabbit.android"
        minSdk = 26
        targetSdk = 35
        versionCode = major * 10000 + minor * 100 + patch
        versionName = appVersion
        buildConfigField(
            "String", "UPDATE_URL",
            "\"${findProperty("updateUrl") ?: "https://api.github.com/repos/PABLO-EXT0/grabbit/releases/latest"}\""
        )

        // Off only in the geckotest build, which must never offer or install the real Grabbit.
        buildConfigField("boolean", "UPDATES_ENABLED", "true")
        // The folder under Downloads that finished files are saved in.
        buildConfigField("String", "DOWNLOAD_ROOT", "\"Grabbit\"")

        ndk {
            abiFilters += testAbi // each further ABI adds ~100 MB with GeckoView
        }
    }

    // Without a key the release build stays unsigned: never signed with the debug key.
    signingConfigs {
        if (releaseStore != null) {
            create("release") {
                require(releaseStore.exists()) { "No keystore at $releaseStore" }
                storeFile = releaseStore
                storePassword = secret("GRABBIT_KEYSTORE_PASSWORD", "storePassword")
                keyAlias = secret("GRABBIT_KEY_ALIAS", "keyAlias") ?: "grabbit"
                keyPassword = secret("GRABBIT_KEY_PASSWORD", "keyPassword") ?: storePassword
            }
        }
    }

    buildTypes {
        debug {
            // Lets an update be tried on a device beside the real install.
            (findProperty("appIdSuffix") as String?)?.let { applicationIdSuffix = it }
        }
        release {
            isMinifyEnabled = true
            isShrinkResources = false
            signingConfig = signingConfigs.findByName("release")
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
        // The GeckoView test copy: installs beside the real Grabbit, minified like a release, debug-key signed.
        create("geckotest") {
            initWith(getByName("release"))
            matchingFallbacks += "release"
            applicationIdSuffix = ".geckotest"
            versionNameSuffix = "-geckotest"
            signingConfig = signingConfigs.getByName("debug")
            buildConfigField("boolean", "UPDATES_ENABLED", "false")
            buildConfigField("String", "UPDATE_URL", "\"\"")
            buildConfigField("String", "DOWNLOAD_ROOT", "\"Grabbit Test\"")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    packaging {
        jniLibs {
            useLegacyPackaging = true
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

// GeckoView asks for androidx.core 1.19 and lifecycle 2.11, which need AGP 9; the older ones have what it uses.
configurations.all {
    resolutionStrategy.force("androidx.core:core:1.17.0", "androidx.core:core-ktx:1.17.0")
    resolutionStrategy.eachDependency {
        if (requested.group == "androidx.lifecycle") useVersion("2.10.0")
    }
}

dependencies {
    implementation(if (testAbi == "x86_64") libs.geckoview.emulator else libs.geckoview.arm64)
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(libs.androidx.activity.compose)
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.ui)
    implementation(libs.androidx.ui.graphics)
    implementation(libs.androidx.ui.tooling.preview)
    implementation(libs.androidx.material3)
    implementation(libs.androidx.material.icons.extended)
    implementation(libs.androidx.navigation.compose)

    implementation(libs.androidx.room.runtime)
    implementation(libs.androidx.room.ktx)
    ksp(libs.androidx.room.compiler)
    implementation(libs.androidx.datastore.preferences)

    implementation(libs.okhttp)
    implementation(libs.jsoup)
    implementation(libs.kotlinx.coroutines.android)

    implementation(libs.youtubedl.library)
    implementation(libs.youtubedl.ffmpeg)

    implementation(libs.media3.transformer)
    implementation(libs.media3.effect)
    implementation(libs.media3.common)

    testImplementation(libs.junit)
    testImplementation(libs.okhttp.mockwebserver)
    testImplementation(libs.org.json)
    testImplementation(libs.sqlite.jdbc) // runs the database migrations for real

    debugImplementation(libs.androidx.ui.tooling)
}
