#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."

archive="$PWD/dist/Marina-macOS.zip"
agent_home="/Users/agent"
hermes_home="$agent_home/.hermes"
hermes_repo="$hermes_home/hermes-agent"
app="/Applications/Marina.app"
bundle_id="com.skep13.marina"
gateway="system/com.hermes.agent.gateway"

usage() {
  printf '%s\n' "Usage: $0 [--check | --app-only | --subscriptions | --home-token /path/to/rotated-token]"
}

home_token=""
case "${1:-}" in
  "") ;;
  --check|--app-only) [[ $# == 1 ]] || { usage; exit 2; } ;;
  --subscriptions) [[ $# == 1 ]] || { usage; exit 2; } ;;
  --home-token)
    [[ $# == 2 && -s "$2" ]] || { usage; exit 2; }
    home_token="$2"
    ;;
  *) usage; exit 2 ;;
esac

if [[ "$(id -u)" == 0 ]]; then
  printf '%s\n' "Run this from your own Terminal account. It asks for macOS administrator approval when needed." >&2
  exit 1
fi

as_agent() (
  cd /
  sudo -H -u agent /usr/bin/env HERMES_HOME="$hermes_home" \
    PATH="$agent_home/.local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin" \
    /bin/sh -c 'cd "$HOME" && exec "$@"' marina-install "$@"
)

find_hermes_cli() {
  as_agent /bin/sh -c '
    for candidate in "$1/.hermes/bin/hermes" "$HOME/.local/bin/hermes" \
      "$1/venv/bin/hermes" "$1/.venv/bin/hermes"; do
      if [ -x "$candidate" ]; then
        printf "%s\n" "$candidate"
        exit 0
      fi
    done
    command -v hermes
  ' marina-install "$hermes_repo"
}

find_hermes_python() {
  as_agent /bin/sh -c '
    for directory in "$1/venv/bin" "$1/.venv/bin" "$1/.hermes/bin"; do
      for candidate in "$directory/python" "$directory/python3" "$directory"/python3.[0-9]*; do
        if [ -x "$candidate" ] && "$candidate" -I -c "import yaml" >/dev/null 2>&1; then
          printf "%s\n" "$candidate"
          exit 0
        fi
      done
    done
    exit 1
  ' marina-install "$hermes_repo"
}

find_system_python() {
  as_agent /bin/sh -c '
    for candidate in /opt/homebrew/bin/python3 /usr/bin/python3; do
      if [ -x "$candidate" ] && "$candidate" -I -c "import sys; sys.exit(sys.version_info < (3, 9))" >/dev/null 2>&1; then
        printf "%s\n" "$candidate"
        exit 0
      fi
    done
    exit 1
  '
}

stage_yaml() {
  local candidate yaml_source
  for candidate in "$PWD/.venv/bin/python3" /opt/homebrew/bin/python3 /usr/bin/python3; do
    [[ -x "$candidate" ]] || continue
    if yaml_source="$("$candidate" -c 'import pathlib, yaml; print(pathlib.Path(yaml.__file__).parent)' 2>/dev/null)"; then
      mkdir -p "$stage/hermes/vendor/yaml"
      cp "$yaml_source/"*.py "$stage/hermes/vendor/yaml/"
      chmod 755 "$stage/hermes/vendor" "$stage/hermes/vendor/yaml"
      chmod 644 "$stage/hermes/vendor/yaml/"*.py
      return 0
    fi
  done
  return 1
}

if [[ "${1:-}" == --subscriptions ]]; then
  /bin/bash "$PWD/desktop/sign-in.sh" chatgpt
  /bin/bash "$PWD/desktop/sign-in.sh" claude
  exit 0
fi

[[ -s "$archive" ]] || { printf '%s\n' "Build Marina with desktop/build-mac.sh first." >&2; exit 1; }
# The archive is whatever was built last: refuse one older than the app's code.
newer="$(find desktop/ui desktop/src-tauri/src desktop/src-tauri/Cargo.toml -type f -newer "$archive" -print -quit)"
if [[ -n "$newer" ]]; then
  printf '%s\n' "$newer changed after the last build. Run desktop/build-mac.sh first." >&2
  exit 1
fi
stage="$(mktemp -d /tmp/marina-install.XXXXXX)"
cleanup() { rm -rf "$stage"; }
trap cleanup EXIT
ditto -x -k "$archive" "$stage"
new_app="$stage/Marina.app"
codesign --verify --strict "$new_app"
new_id="$(/usr/libexec/PlistBuddy -c 'Print CFBundleIdentifier' "$new_app/Contents/Info.plist")"
[[ "$new_id" == "$bundle_id" ]]
if [[ "${1:-}" == --check ]]; then
  printf '%s\n' "Marina archive verified. The installation check made no system changes."
  exit 0
fi

if [[ -e "$app" ]]; then
  old_id="$(/usr/libexec/PlistBuddy -c 'Print CFBundleIdentifier' "$app/Contents/Info.plist")"
  if [[ "$old_id" != "$bundle_id" ]]; then
    printf '%s\n' "$app belongs to a different app. Move it before installing this build." >&2
    exit 1
  fi
fi

if [[ "${1:-}" == --app-only ]]; then
  printf '%s\n' "Approve the macOS administrator prompt to update Marina in Applications."
else
  printf '%s\n' "Approve the macOS administrator prompt to configure Hermes and replace Marina in Applications."
fi
sudo -v
chmod 711 "$stage"
mkdir -m 755 "$stage/hermes"
cp scripts/hermes/configure.py "$stage/hermes/"
chmod 644 "$stage/hermes/configure.py"
if [[ "${1:-}" != --app-only ]]; then
  hermes_cli="$(find_hermes_cli)" || { printf '%s\n' "Could not find the agent user's Hermes launcher." >&2; exit 1; }
  cp scripts/hermes/{providers.yaml,SKILL.md,SOUL.md,MEMORY.md,USER.md,lab_status.py,desk.py,marina-home.example.json} "$stage/hermes/"
  cp server/process/home_assistant.py "$stage/hermes/"
  chmod 644 "$stage/hermes/"*

  if ! hermes_python="$(find_hermes_python)"; then
    if ! hermes_python="$(find_system_python)" || ! stage_yaml; then
      printf '%s\n' "Could not stage a Python runtime with YAML support for the Hermes configuration." >&2
      exit 1
    fi
  fi
  as_agent "$hermes_python" -I "$stage/hermes/configure.py" --check
  printf 'Using Hermes at %s and configuration Python at %s.\n' "$hermes_cli" "$hermes_python"
  agent_group="$(id -gn agent)"

  copy_key_if_missing() {
    local source="$1" target="$2"
    if [[ -s "$source" ]] && ! as_agent /bin/test -s "$target"; then
      sudo /usr/bin/install -d -o agent -g "$agent_group" -m 700 "$(dirname "$target")"
      sudo /usr/bin/install -o agent -g "$agent_group" -m 600 "$source" "$target"
    fi
  }
  copy_key_if_missing "$HOME/.annex/lab3-key" "$agent_home/.annex/lab3-key"
  # Hermes gets the status-only key, never Marina's own bridge key (docs/LIFE.md).
  if [[ -s "$HOME/.marina/status-key" ]]; then
    sudo /usr/bin/install -d -o agent -g "$agent_group" -m 700 "$hermes_home"
    sudo /usr/bin/install -o agent -g "$agent_group" -m 600 "$HOME/.marina/status-key" "$hermes_home/marina-bridge-key"
  fi

  as_agent "$hermes_python" "$stage/hermes/configure.py" --generate-api-key
  if [[ -n "$home_token" ]]; then
    sudo /usr/bin/install -o agent -g "$agent_group" -m 600 "$home_token" "$hermes_home/homeassistant-token"
  fi
  sudo launchctl kickstart -k "$gateway"
  ready=false
  for ((attempt=0; attempt<30; attempt++)); do
    if /usr/bin/curl -fsS --max-time 1 http://127.0.0.1:8642/health >/dev/null 2>&1; then
      ready=true
      break
    fi
    sleep 1
  done
  if [[ "$ready" != true ]]; then
    printf '%s\n' "Hermes did not start listening on port 8642. The Dock app has not been replaced." >&2
    exit 1
  fi
else
  hermes_python="$(find_system_python)" || { printf '%s\n' "Could not find Python to load the existing Hermes keys." >&2; exit 1; }
fi

backup_dir="$HOME/Library/Application Support/Marina/Backups"
if [[ -d "$app" ]]; then
  mkdir -p "$backup_dir"
  backup="$(mktemp -d "$backup_dir/Marina.XXXXXX")"
fi

install_stage="$(sudo /usr/bin/mktemp -d /Applications/.marina-install.XXXXXX)"
sudo /usr/bin/ditto --norsrc "$new_app" "$install_stage/Marina.app"
sudo /usr/bin/codesign --verify --strict "$install_stage/Marina.app"
pkill -TERM -u "$(id -u)" -f '^/Applications/Marina\.app/Contents/MacOS/(annex-desktop|marina-desktop)( |$)' || true

if [[ -d "$app" ]]; then
  sudo /bin/mv "$app" "$install_stage/previous.app"
fi
if ! sudo /bin/mv "$install_stage/Marina.app" "$app"; then
  if sudo /bin/test -d "$install_stage/previous.app"; then
    sudo /bin/mv "$install_stage/previous.app" "$app"
  fi
  exit 1
fi

executable="$app/Contents/MacOS/marina-desktop"
with_voice_key() {
  /usr/bin/python3 -c 'import json, sys
keys = json.load(sys.stdin)
try:
    keys["voice"] = keys.get("voice") or open(sys.argv[1]).read().strip()
except OSError:
    pass
print(json.dumps(keys))' "$HOME/.annex/marina-api-key"
}
if ! as_agent "$hermes_python" -I "$stage/hermes/configure.py" --export-desktop-keys \
      | with_voice_key | "$executable" --install-keychain ||
   ! "$executable" --verify-keychain; then
  # Keep the existing Dock target usable if the login Keychain is locked.
  sudo /bin/mv "$app" "$install_stage/Marina.app"
  if sudo /bin/test -d "$install_stage/previous.app"; then
    sudo /bin/mv "$install_stage/previous.app" "$app"
  fi
  printf 'The Keychain check failed. The update was rolled back. Staged app: %s\n' "$install_stage/Marina.app" >&2
  exit 1
fi

if sudo /bin/test -d "$install_stage/previous.app"; then
  sudo /bin/mv "$install_stage/previous.app" "$backup/Marina.app"
  printf 'Old app backed up to %s\n' "$backup/Marina.app"
fi
sudo /bin/rmdir "$install_stage"

# The hand-off mailbox (scripts/agents) gives Qwen4 and ChatGPT work through
# Hermes's API, so it needs Hermes's key in this account too.
if ( umask 077; mkdir -p "$HOME/.marina"
     as_agent "$hermes_python" -I "$stage/hermes/configure.py" --export-desktop-keys \
       | /usr/bin/python3 -c 'import json, sys; sys.stdout.write(json.load(sys.stdin).get("hermes") or "")' \
       > "$HOME/.marina/hermes-api-key.new" ) && [[ -s "$HOME/.marina/hermes-api-key.new" ]]; then
  mv "$HOME/.marina/hermes-api-key.new" "$HOME/.marina/hermes-api-key"
else
  printf '%s\n' "Couldn't save Hermes's key for the hand-off mailbox; Qwen4 and ChatGPT hand-offs won't run." >&2
fi
rm -f "$HOME/.marina/hermes-api-key.new"
bash scripts/agents/install.sh || printf '%s\n' "The hand-off mailbox didn't install; run scripts/agents/install.sh." >&2

/usr/bin/open "$app"
printf '%s\n' "Marina is installed at the Dock application's existing path."
