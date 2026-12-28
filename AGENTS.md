# AGENTS.md

Ansible playbooks that provision this machine (Xubuntu 24.04). Inventory uses
`ansible_connection=local`; everything targets `localhost`, never a remote host.

## Tooling

- `mise` manages tools and is the task runner. Python venv `.venv` is auto-created by mise.
- `mise run install` (alias `i`): install hashed venv deps + git-pinned roles/collections. Re-run
  after editing `requirements.in`, `requirements.txt` or `requirements.yml`.
- `mise run lint`: runs `prek` (the pre-commit successor) against all files, including yamllint,
  markdownlint, shellcheck, private-key detection, betterleaks and the SOPS-encryption check. Config
  stays in `.pre-commit-config.yaml`; a `prek` git hook also runs on every commit. It does not run
  `ansible-lint`.
- `mise run lint:docs`: fails when a backticked Markdown path does not exist;
  `scripts/check-doc-paths.py` scans tracked docs. CI runs it in `.github/workflows/lint.yml`.
- `mise run test:role`: runs `molecule test` for the role in the current directory, and fails
  immediately when it has no `molecule/default/molecule.yml`. `molecule` and
  `molecule-plugins[docker]` come from `requirements.txt`, so `mise run install` provides them;
  Docker must be running.
- `mise run bump-version`: `bump-my-version` CalVer `YYYY.0M.patch`. `VERSION` is the source of
  truth; tags are `v<version>`.
- `prek` is pinned in `mise.toml` `[tools]`.

## Role tests

- Every `roles/local` role that can converge in a container ships `molecule/default/`:
  `molecule.yml` (Docker driver, `ANSIBLE_ROLES_PATH` pointing at `roles/local`), `converge.yml`
  (apt cache and systemd wait pre-tasks, then the role) and `verify.yml` (assertions against the
  role's own defaults, loaded with `vars_files`). `collections.yml` is required when the role
  imports a collection.
- Platform names carry the role prefix: `name: ${MOLECULE_PLATFORM_PREFIX:-<role>-}ubuntu2404` and
  the same for `ubuntu2604`. The platform name is also the Docker container and inventory host name,
  so a bare `ubuntu2404` makes scenarios collide, and concurrent runs of one role destroy each
  other's container. `MOLECULE_PLATFORM_PREFIX=zz-` runs parallel copies; the default must not be
  empty, because molecule rejects `${MOLECULE_PLATFORM_PREFIX:-}`.
- The platform name is the key for `molecule test -p <role>-ubuntu2404`.
- `.github/workflows/molecule.yml` runs `mise run test:role` in one matrix job per role whose
  scenario can be affected: a change under `roles/local/<role>/` tests that role, while a change
  to `ansible.cfg`, `requirements.txt`, `requirements.yml` or `mise.toml` tests every role.
  `workflow_dispatch` runs the whole matrix.
- Running the scenarios locally in parallel costs two containers per role (`molecule test` creates
  both platforms up front). This host holds about 7 systemd containers next to the semaphore stack,
  so three roles at a time is the safe ceiling; above it containers die at boot with exit 255 and
  Ansible reports the host as unreachable.
- Container-only setup the role must not carry belongs in `converge.yml` pre-tasks, for example
  `python3-debian` for `deb822_repository` or `libasound2t64` for a vendor `.deb`.
- Tasks that cannot work in a container are tagged `molecule-notest`; molecule passes
  `--skip-tags molecule-notest,notest`. Say in the role README which tasks those are.
- Assert observed state (the binary runs, dpkg reports the version, the file is a symlink), never a
  re-rendered template or a variable compared with itself.
- No scenario for `xubuntu-desktop` (needs the user's D-Bus session) or `ubuntu-pro` (needs a Pro
  token); `cinc-workstation` covers 24.04 only, because Omnitruck publishes no 26.04 build.

## Running playbooks

- Always use `./run playbooks/<name>.yml [--tags <tag>]`, not raw `ansible-playbook`. The wrapper
  adds `--become --ask-become-pass` (set `NO_SUDO=1` to skip) and falls back to `mise exec`.
  Running `./run` with no args (or `shell`) opens a shell inside the mise env.
- `playbooks/common.yml` is the shared base imported by `personal.yml` and
  `work.yml`; those also load `config/common.yml`.
- Ansible log: `/tmp/ansible.linux-setup-playbook.log`.

## Layout and config

- `roles/local/<name>/`: roles maintained here. Add new roles here.
- `collections/` and `roles/public/`: vendored, installed by `mise run install`, gitignored (only
  `.gitkeep`/`README.md` are tracked). Do not edit or commit into them.
- Roles are referenced by bare name; resolution order is `roles_path = roles/public:roles/local`
  (see `ansible.cfg`).
- `scripts/check-doc-paths.py`: Markdown path checker used by `mise run lint:docs`.
- Variable precedence: `config/common.yml` -> `config/wsl.yml` (WSL only) ->
  `config/local.yml` (per-machine overrides) -> `host_vars/localhost/secrets.sops.yml`
  (SOPS-encrypted secrets). Per-role examples live in each role's `defaults/main.yml`.

## Secrets

- `host_vars/localhost/secrets.sops.yml` holds the secrets, encrypted with SOPS and loaded by the
  `community.sops.sops` vars plugin (see `ansible.cfg`). It is committed; plaintext never is.
- The age private key lives in Doppler project `linux-setup-playbook` as `SOPS_AGE_KEY`. Install
  it with `mise run sops:key`, which writes
  `~/.config/sops/age/linux-setup-playbook.keys.txt`; `sops` finds it through
  `SOPS_AGE_KEY_FILE` (set in `mise.toml`). Every machine that runs `personal.yml` or
  `work.yml` needs it.
- Edit secrets with `sops host_vars/localhost/secrets.sops.yml`. CI has no key, so `mise run
  lint:ansible` sets `SOPS_ANSIBLE_AWX_DISABLE_VARS_PLUGIN_TEMPORARILY=1` and runs with
  `--offline`.
- Secrets that must not be committed go in `host_vars/localhost/local.sops.yml` (gitignored); the
  same plugin loads it.

## Python dependencies

`requirements.in` declares top-level Python dependencies and their rationale; `requirements.txt` is
the generated lockfile with every transitive package pinned and hashed. Never edit
`requirements.txt` by hand: change `requirements.in` and run `mise run requirements:lock` (pass
`--upgrade` to re-resolve versions). Resolution uses the Python version pinned in `mise.toml`.
`mise run install` uses `uv pip install --require-hashes`, so every artifact is verified against the
recorded SHA-256 hash.

## External dependencies

`requirements.yml` installs every external collection and role directly from its GitHub repository,
not from Galaxy. Pin `version` to the release commit hash and keep the tag in a trailing comment:

```yaml
- name: ansible.posix
  source: https://github.com/ansible-collections/ansible.posix.git
  type: git
  version: e98d9a0756458be1ac710988498000973889075c  # tag 2.2.2
```

Resolve tags with `git ls-remote --tags <repo>` (use the peeled `^{}` commit for annotated tags) and
bump the hash and tag comment together. Roles also need `name` and `scm: git`. List transitive
collections explicitly as well: `ansible-galaxy` otherwise resolves collection dependencies from
Galaxy. `mise run install` passes `--offline` to collection install and `--no-deps` to role install,
so a missing pinned transitive collection or role fails instead of silently coming from Galaxy. Do
not configure Galaxy server variables; `ANSIBLE_CONFIG` in `mise.toml` points every Ansible and
molecule subprocess at `ansible.cfg`, so collection lookups stay in `collections/` and never fall
back to Galaxy. `ansible-lint` runs with `--offline` because reinstalling commit-pinned git
collections trips its semver check, while `mise run install` already installs them.

## Conventions

- YAML: 2-space indent, wrapping/lint via `yamllint --strict`. Max line length is **140** (not
  100); `roles/*/*/defaults/**` and `roles/*/*/vars/**` are exempt from the length rule.
- Markdown wraps at 100 and is linted with `markdownlint-cli2` (`.markdownlint.yml`,
  `.editorconfig`); code blocks are exempt from the line-length rule.
- Shell scripts are linted with `shellcheck`; private keys are rejected by pre-commit.
- GitHub Actions steps pin third-party actions to full commit SHAs with the release tag in a
  trailing comment; `sha_pinning_required` is enabled on the repository.
- Dependabot updates `github-actions`, `pip` and `pre-commit`; `ansible-core` 2.22.* stays ignored
  in `.github/dependabot.yml` until manually tested.
- Commits follow Conventional Commits (see `git log`).
