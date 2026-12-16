#!/usr/bin/env bash
# Direct SDK build for the native, no-dependency preview only.
set -euo pipefail
: "${JAVA_HOME:?Set to JDK 17}"
: "${ANDROID_JAR:?Set to the verified Android 35 platform android.jar}"
: "${ANDROID_BUILD_TOOLS:?Set to the verified Android 35.0.0 build-tools directory}"
: "${OUTPUT_DIR:?Set to a private output directory}"
root=$(cd "$(dirname "$0")/../.." && pwd)
catalog=${CATALOG_ROOT:-"$root/fixtures/preview"}
mkdir -p "$OUTPUT_DIR"
out=$(cd "$OUTPUT_DIR" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export PATH="$JAVA_HOME/bin:$PATH"
# One throwaway signing identity for this launcher + fixture A/B set only. Never release it.
export FRONTIER_PREVIEW_TEST_PASSWORD=$(python3 -c 'import secrets; print(secrets.token_hex(18))')
keytool -genkeypair -alias frontier-test -keystore "$work/test.jks" -storetype PKCS12 \
    -storepass:env FRONTIER_PREVIEW_TEST_PASSWORD -keyalg RSA -keysize 2048 -validity 30 \
    -dname 'CN=Frontier Hub local test, O=Test only, C=US' > "$out/keytool.log" 2>&1
java -version
apk_files=()
for build in app fixture fixture-update; do
    module=$build
    code=1
    version=0.1-preview
    if [[ "$build" == fixture-update ]]; then module=fixture; code=2; version=0.2-preview; fi
    p="$work/$build"; mkdir -p "$p/classes" "$p/dex"
    src="$root/android-launcher/$module/src/main"
    package_id=org.frontierhub.fixture
    if [[ "$module" == app ]]; then package_id=org.frontierhub.launcher.preview; fi
    python3 - "$src/AndroidManifest.xml" "$p/AndroidManifest.xml" "$package_id" "$code" "$version" <<'PY'
import sys
from pathlib import Path
src, dest, package, version_code, version_name = sys.argv[1:]
s = Path(src).read_text(encoding="utf-8").replace("<manifest ", f'<manifest package="{package}" android:versionCode="{version_code}" android:versionName="{version_name}" ', 1)
# Direct aapt2 sees the final package, unlike Gradle's namespace-aware merger.
s = s.replace('android:name=".HubActivity"', 'android:name="org.frontierhub.launcher.HubActivity"')
Path(dest).write_text(s, encoding="utf-8")
PY
    assets=()
    if [[ "$module" == app ]]; then assets=(-A "$catalog"); fi
    "$ANDROID_BUILD_TOOLS/aapt2" link -I "$ANDROID_JAR" -o "$p/unsigned.apk" \
        --manifest "$p/AndroidManifest.xml" --min-sdk-version 26 --target-sdk-version 35 "${assets[@]}"
    mapfile -d '' java_files < <(find "$src/java" -name '*.java' -print0)
    javac --release 17 -classpath "$ANDROID_JAR" -d "$p/classes" "${java_files[@]}"
    mapfile -d '' class_files < <(find "$p/classes" -name '*.class' -print0)
    "$ANDROID_BUILD_TOOLS/d8" --lib "$ANDROID_JAR" --min-api 26 --output "$p/dex" "${class_files[@]}"
    python3 - "$p" <<'PY'
from pathlib import Path
import sys, zipfile
root = Path(sys.argv[1])
with zipfile.ZipFile(root / "unsigned.apk", "a", compression=zipfile.ZIP_DEFLATED) as apk:
    for f in sorted((root / "dex").glob("classes*.dex")):
        apk.write(f, f.name)
PY
    "$ANDROID_BUILD_TOOLS/zipalign" -f 4 "$p/unsigned.apk" "$p/aligned.apk"
    final="$out/frontier-hub-$build-preview-debug.apk"
    apk_files+=("$final")
    "$ANDROID_BUILD_TOOLS/apksigner" sign --ks "$work/test.jks" --ks-key-alias frontier-test \
        --ks-pass env:FRONTIER_PREVIEW_TEST_PASSWORD --out "$final" "$p/aligned.apk"
    "$ANDROID_BUILD_TOOLS/apksigner" verify --verbose --print-certs "$final" > "$out/$build-signature.log"
    "$ANDROID_BUILD_TOOLS/aapt2" dump badging "$final" > "$out/$build-manifest.log"
    "$ANDROID_BUILD_TOOLS/aapt2" dump permissions "$final" > "$out/$build-permissions.log"
done
# Validate the three-file batch before handing it off as an upgrade set.
signer=""
for build in app fixture fixture-update; do
    observed=$(awk -F ': ' '/^Signer #[0-9]+ certificate SHA-256 digest:/ {print $2}' "$out/$build-signature.log")
    [[ "$observed" =~ ^[0-9a-f]{64}$ ]]
    if [[ -z "$signer" ]]; then signer=$observed; fi
    [[ "$signer" == "$observed" ]]
done
grep -q "^package: name='org.frontierhub.fixture' versionCode='1' " "$out/fixture-manifest.log"
grep -q "^package: name='org.frontierhub.fixture' versionCode='2' " "$out/fixture-update-manifest.log"
printf 'Matched signing certificate SHA-256: %s\n' "$signer"
(cd "$out"; sha256sum -- "${apk_files[@]##*/}") | tee "$out/SHA256SUMS"
