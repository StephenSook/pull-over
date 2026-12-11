plugins {
    id("com.android.application") version "9.5.3"
    id("org.jetbrains.kotlin.plugin.compose") version "2.4.21"
}

android {
    namespace = "com.stephensookra.pullover"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.stephensookra.pullover"
        minSdk = 26
        targetSdk = 36
        versionCode = 1
        versionName = "0.1"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures { compose = true }
    // The screen tests draw real screens on the JVM (Robolectric), so they need the app's resources.
    testOptions { unitTests { isIncludeAndroidResources = true } }
    sourceSets.getByName("main").assets.directories.add("../../shared")

    buildTypes {
        release {
            // This explicit opt-in signs a local test release with the Android debug key.
            if (providers.gradleProperty("localRelease").orNull == "true") {
                signingConfig = signingConfigs.getByName("debug")
            }
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

// The unit tests read these repository files directly. Name them as inputs, so a change to one of
// them runs the tests again. Without this Gradle calls the tests up to date and shows the old result.
tasks.withType<Test>().configureEach {
    inputs.file("../../../docs/contract/vectors.json")
    inputs.dir("../../shared/replays")
    inputs.file("src/main/AndroidManifest.xml")
    inputs.file("build.gradle.kts")
}

dependencies {
    implementation(platform("androidx.compose:compose-bom:2025.08.00"))
    implementation("androidx.activity:activity-compose:1.10.1")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.9.4")

    val cameraVersion = "1.5.2"
    implementation("androidx.camera:camera-camera2:$cameraVersion")
    implementation("androidx.camera:camera-lifecycle:$cameraVersion")
    implementation("androidx.camera:camera-view:$cameraVersion")
    implementation("com.google.mlkit:barcode-scanning:17.3.0")

    val roomVersion = "2.8.4"
    implementation("androidx.room:room-runtime:$roomVersion")
    annotationProcessor("androidx.room:room-compiler:$roomVersion")

    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("com.google.code.gson:gson:2.11.0")
    testImplementation("junit:junit:4.13.2")
    testImplementation("com.squareup.okhttp3:mockwebserver:4.12.0")
    // Screen tests: touch a drawn screen on the JVM, with no phone.
    testImplementation("org.robolectric:robolectric:4.18.1")
    testImplementation("androidx.compose.ui:ui-test-junit4")
}
