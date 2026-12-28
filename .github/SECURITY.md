# Security Policy

## Supported versions

Only the latest commit on `main` is supported. This repository holds the Ansible configuration for
my Linux machines, so fixes are applied there first.

## Reporting a vulnerability

Do not report security vulnerabilities in public issues or pull requests.

Use GitHub's private vulnerability reporting for this repository:
<https://github.com/flaudisio/linux-setup-playbook/security/advisories/new>.

Include the affected files, a description of the impact, and steps to reproduce when possible.
Expect an initial response within a few days.

## Secrets

Secrets are encrypted with SOPS and the age private keys are not stored in this repository. Do not
include real credentials, private keys, or access tokens in reports, commits, issues, or pull
requests.
