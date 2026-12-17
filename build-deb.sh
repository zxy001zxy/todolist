#!/bin/sh
# Build the binary package without installing it or reading any user's data.
set -eu
umask 022
cd "$(dirname "$0")"
out=${1:-"$PWD/dist"}
mkdir -p "$out"
out=$(cd "$out" && pwd)
name=rijian-todo
version=$(dpkg-parsechangelog -lpackaging/changelog -SVersion)
export SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-$(dpkg-parsechangelog -lpackaging/changelog -STimestamp)}
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
root="$work/root"
app="$root/usr/share/$name"
doc="$root/usr/share/doc/$name"
menu="$root/usr/share/applications/$name.desktop"
login="$root/etc/xdg/autostart/$name.desktop"

# Only package the runtime modules and artwork. Keep the tree independent of the checkout.
install -d "$root/DEBIAN" "$root/usr/bin" "$app/assets" "$doc"
install -m 0755 todo.py "$app/"
install -m 0644 attachments.py task_store.py title_edit.py widgets.py style.qss "$app/"
install -m 0644 assets/*.svg "$app/assets/"
ln -s "../share/$name/todo.py" "$root/usr/bin/$name"
install -Dm 0644 assets/rijian.svg "$root/usr/share/icons/hicolor/scalable/apps/$name.svg"
install -Dm 0644 "packaging/$name.desktop" "$menu"
install -Dm 0644 "$menu" "$login"
printf 'X-GNOME-Autostart-enabled=true\n' >> "$login"
desktop-file-validate "$menu" "$login"
printf '/etc/xdg/autostart/%s.desktop\n' "$name" > "$root/DEBIAN/conffiles"
gzip -9n < packaging/changelog > "$doc/changelog.gz"

(
    cd "$root"
    find usr -type f -print0 | LC_ALL=C sort -z | xargs -0 md5sum > DEBIAN/md5sums
)
size=$(du -sk --apparent-size "$root/usr" "$root/etc" | awk '{total += $1} END {print total}')
{
    printf 'Version: %s\nInstalled-Size: %s\n' "$version" "$size"
    cat packaging/control
} > "$root/DEBIAN/control"

deb="${name}_${version}_all.deb"
dpkg-deb --root-owner-group -Zxz --build "$root" "$work/$deb"
install -m 0644 "$work/$deb" "$out/$deb"
(cd "$out" && sha256sum "$deb" > "$deb.sha256")
printf '已生成 %s/%s\n' "$out" "$deb"
