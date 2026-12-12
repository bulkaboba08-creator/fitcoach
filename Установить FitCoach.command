#!/bin/zsh
set -eu
source_dir="${0:A:h}/fitcoach"
target="$HOME/.agents/skills/fitcoach"
[[ -f "$source_dir/SKILL.md" ]] || { echo "Папка fitcoach должна лежать рядом с установщиком"; exit 1; }
mkdir -p "$HOME/.agents/skills"
if [[ -L "$target" && "${target:A}" == "${source_dir:A}" ]]; then
  echo 'FitCoach уже подключен.'
elif [[ -e "$target" || -L "$target" ]]; then
  echo 'На этом месте уже есть другой FitCoach. Файлы сохранены.'
  exit 1
else
  ln -s "$source_dir" "$target"
fi
echo 'FitCoach подключен. Открой новый чат в Codex и набери $fitcoach.'
