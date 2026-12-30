# pier's agents' SSH keys, one per host they run on (dotfiles' modules/pi/pier-secrets.nix),
# as root's authorized_keys lines for the NixOS guests on vulcanus's LAN. `restrict`: commands
# only, no forwarding, agent or pty. Both hosts reach these guests through vulcanus (its
# subnet route, or as the jump host), which they see as 192.168.0.111, so `from=` holds a
# copy of a key used from anywhere else off, not one host's from the other's. Ansible gives
# the Proxmox guests and vulcanus the same keys (ansible/pier-agents.yaml).
[
  ''restrict,from="192.168.0.111" ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIBxeT/aha1T6rC/bDeO5YBwRl76noxR8lMfwNbt+kCf0 pier-agents@thenixbeast''
  ''restrict,from="192.168.0.111" ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIBBJLrwKoebM8lGawpzYdIx9yvKFvAI5E9KdW6PEYzoG pier-agents@steamdeck''
]
