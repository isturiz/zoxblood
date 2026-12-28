if (( $+commands[zoxblood] )); then
  eval "$(zoxblood init zsh)"
else
  echo 'zoxblood: command not found, please install it from https://github.com/isturiz/zoxblood'
fi
