#!/usr/bin/env bash
# Source before keytool/gradlew if java -version fails in a new shell:
#   source native/android/scripts/use-java.sh

export JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home"
export ANDROID_HOME="$HOME/Library/Android/sdk"
export PATH="$JAVA_HOME/bin:$ANDROID_HOME/platform-tools:$PATH"
