function pill-sudo --description 'Use the Modesty pill for a sudo prompt'
    set -l helper "$XDG_RUNTIME_DIR/modesty-auth/agent"
    if not test -x "$helper"
        echo 'Modesty authentication is unavailable. Use sudo in the terminal.' >&2
        return 1
    end
    env SUDO_ASKPASS="$helper" /usr/bin/sudo -A $argv
end
