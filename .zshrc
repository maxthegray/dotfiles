export TERM=xterm-256color

# Starship launches for every prompt, so a stable generated config path makes
# prompt colors switch without restarting the shell. Fall back to the tracked
# Everforest config before termtheme has been initialized.
export STARSHIP_CONFIG="${XDG_CACHE_HOME:-$HOME/.cache}/termtheme/starship.toml"
[ -r "$STARSHIP_CONFIG" ] || export STARSHIP_CONFIG="$HOME/.config/starship.toml"
eval "$(starship init zsh)"


export FZF_DEFAULT_COMMAND='fd --type f --strip-cwd-prefix --hidden --follow --exclude .git'

export FZF_CTRL_T_COMMAND="$FZF_DEFAULT_COMMAND"


export NVM_DIR="$HOME/.nvm"
[ -s "$NVM_DIR/nvm.sh" ] && \. "$NVM_DIR/nvm.sh"  # This loads nvm
[ -s "$NVM_DIR/bash_completion" ] && \. "$NVM_DIR/bash_completion"  # This loads nvm bash_completion
export PATH="$HOME/.local/bin:$PATH"
export CLAUDE_CODE_NO_FLICKER=1
# nvim's terminal can't close OSC 8 links; disable to stop dotted-underline bleed
if [ -n "$NVIM" ]; then export FORCE_HYPERLINK=0; fi

# fzf shell integration (Ctrl-r history search, Ctrl-t file picker)
source "$(brew --prefix)/opt/fzf/shell/key-bindings.zsh"
source "$(brew --prefix)/opt/fzf/shell/completion.zsh"

# zsh-autosuggestions (gray ghost text, accept with →)
source "$(brew --prefix)/share/zsh-autosuggestions/zsh-autosuggestions.zsh"

# zsh-syntax-highlighting (blue = valid command, red = not found)
source "$(brew --prefix)/share/zsh-syntax-highlighting/zsh-syntax-highlighting.zsh"
ZSH_HIGHLIGHT_STYLES[command]='fg=#83a598'
ZSH_HIGHLIGHT_STYLES[builtin]='fg=#83a598'
ZSH_HIGHLIGHT_STYLES[alias]='fg=#83a598'
ZSH_HIGHLIGHT_STYLES[function]='fg=#83a598'
_termtheme_zsh="${XDG_CACHE_HOME:-$HOME/.cache}/termtheme/zsh.zsh"
[ -r "$_termtheme_zsh" ] && source "$_termtheme_zsh"

# The executable performs durable and live application work. This wrapper also
# sources shell-local colors, which a child process cannot change in its parent.
function termtheme() {
  "$HOME/.local/bin/termtheme" "$@"
  local result=$?
  if (( result == 0 )) && [ -r "$_termtheme_zsh" ]; then
    source "$_termtheme_zsh"
  fi
  return $result
}
function theme() { termtheme use "$@"; }

# zoxide (smart cd — z <partial name> jumps to frecent dirs)
eval "$(zoxide init zsh)"

# yazi (terminal file manager). `y` instead of `yazi` so that quitting with q
# cd's the shell into the directory you ended up in. Quit with Q to stay put.
function y() {
	local tmp cwd
	tmp="$(mktemp -t yazi-cwd.XXXXXX)"
	yazi "$@" --cwd-file="$tmp"
	IFS= read -r -d '' cwd < "$tmp"
	[ -n "$cwd" ] && [ "$cwd" != "$PWD" ] && builtin cd -- "$cwd"
	rm -f -- "$tmp"
}

# Write git branch to per-pane file so tmux status bar is always accurate.
# Logic lives in ~/.local/bin/tmux-git-branch so nvim can call it too (see its
# FocusGained autocmd) and keep the indicator fresh while nvim holds the pane.
function _tmux_update_branch() {
  [ -z "$TMUX_PANE" ] && return
  "$HOME/.local/bin/tmux-git-branch" "$TMUX_PANE" "$PWD"
}
add-zsh-hook chpwd _tmux_update_branch
_tmux_update_branch

# Clear stale agent status files + refresh branch every prompt
function _tmux_precmd() {
  print -rn -- $'\e[0m'   # defensive: clear any SGR (e.g. leaked underline) before prompt
  [ -z "$TMUX_PANE" ] && return
  rm -f "/tmp/claude_status_$TMUX_PANE"
  if [ -e "/tmp/claude_state_$TMUX_PANE" ] || [ -e "/tmp/codex_state_$TMUX_PANE" ]; then
    rm -f "/tmp/claude_state_$TMUX_PANE" "/tmp/codex_state_$TMUX_PANE"
    tmux set -pu -t "$TMUX_PANE" @agent_state \; set -pu -t "$TMUX_PANE" @codex_session
    ~/.local/bin/agent-window "$TMUX_PANE"
  fi
  rm -f "/tmp/codex_status_$TMUX_PANE"
  rm -f "/tmp/ollama_status_$TMUX_PANE"
  _tmux_update_branch
}
add-zsh-hook precmd _tmux_precmd

# tmux pet reacts to commits, pushes, builds and deploys; any command keeps it
# awake. Deploys touch ~/.tmux_pet/deploying so tmux-ftc doesn't mistake the
# RC app restarting during an install for a crash.
function _pet_is_deploy() { [[ $1 == ((make|bot)\ (deploy|install|hot)*|*gradle*\ *install*|*gradle*\ *deploySloth*) ]] }
function _pet_preexec() {
  _pet_cmd=$1
  [[ -d ~/.tmux_pet ]] || return
  _pet_is_deploy $1 && : >| ~/.tmux_pet/deploying
}
function _pet_precmd() {
  local st=$? ev=
  [[ -d ~/.tmux_pet ]] || return
  : >| ~/.tmux_pet/activity
  (( st > 128 )) && { _pet_cmd=; return }   # Ctrl-C isn't a failure
  if _pet_is_deploy $_pet_cmd; then
    : >| ~/.tmux_pet/deploying
    (( st )) && ev=build-fail || ev=deploy
  else
    case $_pet_cmd in
      (git\ commit*) (( st )) || ev=commit ;;
      (git\ push*)   (( st )) || ev=push ;;
      (./gradlew*|gradle\ *|pytest*|python*\ -m\ pytest*|(make|bot)\ (build|test)*|cargo\ build*|cargo\ test*|npm\ test*|npm\ run\ build*|go\ build*|go\ test*)
        (( st )) && ev=build-fail || ev=build-ok ;;
    esac
  fi
  _pet_cmd=
  [[ -n $ev ]] || return
  pet event $ev &!
}
add-zsh-hook preexec _pet_preexec
precmd_functions=(_pet_precmd ${precmd_functions:#_pet_precmd})

alias cat='bat'
alias ls='eza --icons'
alias ll='eza --icons -l --git'
alias la='eza --icons -la --git'

alias ftcstarter='cd ~/Coding/Robotics/FTC/ftc-starter && onefetch'
alias ftcdecode='cd ~/Coding/Robotics/FTC/ftc-decode && onefetch'

alias cc='claude'
alias ccr='claude --resume'
alias ccc='claude --continue'
alias ccp='claude -p'
function codex() {
  if [[ -n "$TMUX_PANE" ]]; then
    print -r -- '{}' | python3 "$HOME/.codex/statusline.py"
    tmux refresh-client -S 2>/dev/null
  fi
  command codex "$@"
}
alias cx='codex'

# local LLMs via ollama (offline). The tmux token bar is now driven globally by
# the ollama-bar-watch LaunchAgent (tails the server log) — works for the native
# menu / `ollama run` / any model, so these stay plain ollama-track aliases.
alias coder='ollama-track qwen2.5-coder:14b'   # coding chat REPL
alias llm='ollama-track gemma4:latest'         # general chat REPL
alias gemma='ollama-track gemma4:latest'       # gemma chat REPL
# one-shot: `ask "question"` or `cat file | ask "explain"` (defaults to gemma4)
function ask() { ollama-track gemma4:latest "$*"; }
# gemma one-shot: `gemma-ask "question"`
function gemma-ask() { ollama-track gemma4:latest "$*"; }
# coding one-shot: `code-ask "write a binary search in java"`
function code-ask() { ollama-track qwen2.5-coder:14b "$*"; }
# aider: repo-aware editing agent on the local coder model — `cd <project> && aid`
export OLLAMA_API_BASE=http://127.0.0.1:11434
alias aid='aider --model ollama_chat/qwen2.5-coder:14b'

export OLLAMA_NOHISTORY=1
function _ollama_no_histsave() {
  emulate -L zsh
  case ${1%%$'\n'} in
    'ask '*|'code-ask '*|'gemma-ask '*|'ollama-track '*) return 1 ;;
    'ollama run '*' '*) return 1 ;;
  esac
  return 0
}
add-zsh-hook zshaddhistory _ollama_no_histsave

# later: tag completion and dependency highlighting
source "$HOME/Coding/later/shell/later.zsh"

bot() {
  local repo=~/Coding/Robotics/FTC/biobuzz
  [[ $PWD/ == $repo/* ]] || { print -u2 "bot only works inside biobuzz"; return 1; }
  make --no-print-directory -C $repo "$@"
}
