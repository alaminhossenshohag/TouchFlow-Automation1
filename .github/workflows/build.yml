name: Build TouchFlow APK

on:
  workflow_dispatch:
  push:
    branches:
      - main

jobs:
  build:
    runs-on: ubuntu-latest

    steps:
      - name: Checkout
        uses: actions/checkout@v4

      - name: Setup Java
        uses: actions/setup-java@v4
        with:
          distribution: temurin
          java-version: '17'

      - name: Setup Android SDK
        uses: android-actions/setup-android@v3

      - name: Setup Gradle
        uses: gradle/actions/setup-gradle@v4
        with:
          gradle-version: '8.5'

      - name: Extract app ZIP
        run: |
          mkdir -p extracted
          unzip -q app.zip -d extracted

          if [ -f extracted/app/build.gradle.kts ]; then
            cp -a extracted/app/. app/
          elif [ -f extracted/build.gradle.kts ]; then
            cp -a extracted/. app/
          else
            echo "App build.gradle.kts not found"
            exit 1
          fi

      - name: Build APK
        run: gradle :app:assembleDebug

      - name: Upload APK
        uses: actions/upload-artifact@v4
        with:
          name: TouchFlowAutomation-debug-apk
          path: app/build/outputs/apk/debug/*.apk
