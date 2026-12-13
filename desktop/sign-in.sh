#!/bin/bash
set -euo pipefail
provider="${1:?Select chatgpt or claude}"
resources="$(cd "$(dirname "$0")" && pwd)"
cd /
if [[ "$provider" == github ]]; then
  for gh in /opt/homebrew/bin/gh /usr/local/bin/gh; do
    if [[ -x "$gh" ]]; then
      "$gh" auth login --hostname github.com --web --git-protocol https --skip-ssh-key
      echo "Return to Marina → Memory → GitHub and refresh."
      exit 0
    fi
  done
  echo "Install GitHub CLI first."
  exit 1
fi
agent_home=/Users/agent
agent_path="$agent_home/.local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
python=/opt/homebrew/bin/python3
[[ -x "$python" ]] || python=/usr/bin/python3
as_agent() {
  /usr/bin/sudo -H -u agent /usr/bin/env HERMES_HOME="$agent_home/.hermes" PATH="$agent_path" \
    /bin/sh -c 'cd "$HOME" && exec "$@"' marina-login "$@"
}
echo "Marina needs administrator approval to sign in as the Mac's Hermes user."
/usr/bin/sudo -v
cli="$(as_agent /bin/sh -c '
  for bin in "$HERMES_HOME/hermes-agent/.hermes/bin/hermes" "$HERMES_HOME/hermes-agent/venv/bin/hermes" "$HERMES_HOME/hermes-agent/.venv/bin/hermes" "$HOME/.local/bin/hermes"; do
    if [ -x "$bin" ]; then echo "$bin"; exit 0; fi
  done
  command -v hermes
')" || { echo "Hermes launcher unavailable."; exit 1; }
case "$provider" in
  chatgpt)
    args=("$cli" auth add openai-codex)
    help="$(as_agent "$cli" auth add --help 2>&1 || true)"
    if [[ "$help" == *--browser* ]]; then args+=(--browser); fi
    ;;
  claude)
    if ! as_agent /bin/sh -c 'command -v claude >/dev/null'; then
      as_agent npm install --global --prefix "$agent_home/.local" @anthropic-ai/claude-code
    fi
    if ! as_agent "$cli" plugins list | grep -F 'claude-subscription-directsdk' >/dev/null; then
      as_agent "$cli" plugins install claude-subscription-directsdk
    fi
    args=(claude auth login)
    ;;
  *) exit 2 ;;
esac
echo 'Finish authorization in your browser. If needed, follow the link or device-code instructions below.'
# Keep stdin attached directly to Terminal. The GUI user opens the link
# because the service account has no access to their browser session.
as_agent "${args[@]}" 2>&1 | "$python" -I "$resources/open-login.py" "$provider"
echo 'Login command finished. Restarting the local Hermes gateway…'
/usr/bin/sudo launchctl kickstart -k system/com.hermes.agent.gateway
echo 'Return to Marina and try your model.'
