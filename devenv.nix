{
  pkgs,
  ...
}: {
  packages = with pkgs; [git python3 uv pipx];
  # See full reference at https://devenv.sh/reference/options/
}
