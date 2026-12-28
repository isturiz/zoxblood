if command -sq zoxblood
    zoxblood init fish | source
else
    echo 'zoxblood: command not found, please install it from https://github.com/isturiz/zoxblood'
end
