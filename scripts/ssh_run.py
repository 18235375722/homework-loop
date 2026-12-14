# -*- coding: utf-8 -*-
"""用密码登录远端执行一条命令（paramiko），用于临时云主机运维。

用法：
  set SSH_PASS / SSH_HOST / SSH_USER
  python ssh_run.py "命令"
"""
import os
import sys

import paramiko

HOST = os.environ.get("SSH_HOST", "47.250.161.169")
PORT = int(os.environ.get("SSH_PORT", "22"))
USER = os.environ.get("SSH_USER", "root")
PASS = os.environ.get("SSH_PASS", "")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "echo no-cmd"
    timeout = int(os.environ.get("SSH_TIMEOUT", "120"))
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(
        HOST, PORT, USER, PASS,
        timeout=15, banner_timeout=25, auth_timeout=25,
        look_for_keys=False, allow_agent=False,
    )
    _stdin, stdout, stderr = client.exec_command(cmd, timeout=timeout)
    out = stdout.read().decode("utf-8", "replace")
    err = stderr.read().decode("utf-8", "replace")
    rc = stdout.channel.recv_exit_status()
    sys.stdout.write("=== STDOUT ===\n" + out)
    if err.strip():
        sys.stdout.write("=== STDERR ===\n" + err)
    sys.stdout.write("=== EXIT %d ===\n" % rc)
    client.close()


if __name__ == "__main__":
    main()
