#!/bin/sh
# DESIGN ONLY. Do not execute without separate acquisition approval and authenticated-index verification.
set -eu
umask 077
: "${ACQUISITION_DIR:?Set a NEW owner-approved private staging directory}"
test ! -e "$ACQUISITION_DIR"
mkdir -m 700 -- "$ACQUISITION_DIR"
cd -- "$ACQUISITION_DIR"
# libunwind8 1.6.2-3build1.1; authentic repository/index chain must be verified FIRST.
curl --fail --proto '=https' --tlsv1.2 --output 'libunwind8_1.6.2-3build1.1_amd64.deb' 'https://archive.ubuntu.com/ubuntu/pool/main/libu/libunwind/libunwind8_1.6.2-3build1.1_amd64.deb'
printf '%s  %s\n' '825cb8724bb6b3389587e30c03ab3381f56a2422cafe3b1945f37e055c65e942' 'libunwind8_1.6.2-3build1.1_amd64.deb' | sha256sum --check --strict -
test "$(wc -c < 'libunwind8_1.6.2-3build1.1_amd64.deb')" -eq 55254
dpkg-deb --field 'libunwind8_1.6.2-3build1.1_amd64.deb' Package Version Architecture Depends Pre-Depends
# python3-pip-whl 24.0+dfsg-1ubuntu1.3; authentic repository/index chain must be verified FIRST.
curl --fail --proto '=https' --tlsv1.2 --output 'python3-pip-whl_24.0+dfsg-1ubuntu1.3_all.deb' 'https://archive.ubuntu.com/ubuntu/pool/universe/p/python-pip/python3-pip-whl_24.0+dfsg-1ubuntu1.3_all.deb'
printf '%s  %s\n' '4b7c50db8f261b208c1d9cde8db148c1f682cc516957b986ada5088cfcee1359' 'python3-pip-whl_24.0+dfsg-1ubuntu1.3_all.deb' | sha256sum --check --strict -
test "$(wc -c < 'python3-pip-whl_24.0+dfsg-1ubuntu1.3_all.deb')" -eq 1706638
dpkg-deb --field 'python3-pip-whl_24.0+dfsg-1ubuntu1.3_all.deb' Package Version Architecture Depends Pre-Depends
# python3-setuptools-whl 68.1.2-2ubuntu1.2; authentic repository/index chain must be verified FIRST.
curl --fail --proto '=https' --tlsv1.2 --output 'python3-setuptools-whl_68.1.2-2ubuntu1.2_all.deb' 'https://archive.ubuntu.com/ubuntu/pool/universe/s/setuptools/python3-setuptools-whl_68.1.2-2ubuntu1.2_all.deb'
printf '%s  %s\n' 'edfa94cc1f6a33af99cfaf6ebfe35dbcd9c4bdd8555b90c0d8e78479faf5c8f0' 'python3-setuptools-whl_68.1.2-2ubuntu1.2_all.deb' | sha256sum --check --strict -
test "$(wc -c < 'python3-setuptools-whl_68.1.2-2ubuntu1.2_all.deb')" -eq 716284
dpkg-deb --field 'python3-setuptools-whl_68.1.2-2ubuntu1.2_all.deb' Package Version Architecture Depends Pre-Depends
# python3.12-venv 3.12.3-1ubuntu0.17; authentic repository/index chain must be verified FIRST.
curl --fail --proto '=https' --tlsv1.2 --output 'python3.12-venv_3.12.3-1ubuntu0.17_amd64.deb' 'https://archive.ubuntu.com/ubuntu/pool/universe/p/python3.12/python3.12-venv_3.12.3-1ubuntu0.17_amd64.deb'
printf '%s  %s\n' 'b8d4bfea3df63945b6a202bd0773caf7727dde86d2df91df6e88a8ccf7c18b7e' 'python3.12-venv_3.12.3-1ubuntu0.17_amd64.deb' | sha256sum --check --strict -
test "$(wc -c < 'python3.12-venv_3.12.3-1ubuntu0.17_amd64.deb')" -eq 5684
dpkg-deb --field 'python3.12-venv_3.12.3-1ubuntu0.17_amd64.deb' Package Version Architecture Depends Pre-Depends
# strace 6.8-0ubuntu2; authentic repository/index chain must be verified FIRST.
curl --fail --proto '=https' --tlsv1.2 --output 'strace_6.8-0ubuntu2_amd64.deb' 'https://archive.ubuntu.com/ubuntu/pool/main/s/strace/strace_6.8-0ubuntu2_amd64.deb'
printf '%s  %s\n' 'd588810ae26b06fee6678dc81e5b54f6efcde8e718e4589adb4d11d254b9820b' 'strace_6.8-0ubuntu2_amd64.deb' | sha256sum --check --strict -
test "$(wc -c < 'strace_6.8-0ubuntu2_amd64.deb')" -eq 584172
dpkg-deb --field 'strace_6.8-0ubuntu2_amd64.deb' Package Version Architecture Depends Pre-Depends
