#!/bin/sh
# Register this checkout in the user's application menu and desktop session.
set -eu
project=$(CDPATH='' cd -P -- "$(dirname -- "$0")" && pwd)
apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
autostart="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"
name=rijian-todo.desktop
case "${1:-}" in
    --installed)
        if ! command -v rijian-todo >/dev/null; then
            echo '请先安装日笺清单 deb 包。' >&2
            exit 1
        fi ;;
    "") ;;
    *) echo "用法: $0 [--installed]" >&2; exit 2 ;;
esac
temporary=$(mktemp -d)
trap 'rm -f "$temporary/menu.desktop" "$temporary/login.desktop"; rmdir "$temporary"' EXIT
cat > "$temporary/menu.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=日笺清单
GenericName=Todo List
Comment=添加待办事项，按日期管理任务
Exec=/usr/bin/python3 -B "$project/todo.py"
Icon=$project/assets/rijian.svg
Terminal=false
Categories=Office;ProjectManagement;
Keywords=todo;rijian;清单;待办;任务;日历;
DESKTOP
# Keep the files independent so disabling login startup leaves the menu intact.
cp "$temporary/menu.desktop" "$temporary/login.desktop"
printf 'X-GNOME-Autostart-enabled=true\n' >> "$temporary/login.desktop"
if [ "${1:-}" = --installed ]; then
    # XDG gives per-user entries priority. Only retire this checkout's unchanged
    # entries, never a custom entry or a user's disabled autostart setting.
    retire_entry() {
        [ -e "$1" ] || return 0
        if [ -L "$1" ] || ! cmp -s "$1" "$2"; then
            printf '保留自定义入口 %s\n' "$1"
            return 0
        fi
        backup=$(mktemp "$1.source.XXXXXX")
        mv -T "$1" "$backup"
        printf '原入口已备份至 %s\n' "$backup"
    }
    retire_entry "$apps/$name" "$temporary/menu.desktop"
    retire_entry "$autostart/$name" "$temporary/login.desktop"
    exit 0
fi
mkdir -p "$apps" "$autostart"
desktop-file-validate "$temporary/menu.desktop" "$temporary/login.desktop"
install -T -m 0644 "$temporary/menu.desktop" "$apps/$name"
install -T -m 0644 "$temporary/login.desktop" "$autostart/$name"
printf '已添加应用菜单入口 %s\n已启用登录自启动 %s\n' "$apps/$name" "$autostart/$name"
