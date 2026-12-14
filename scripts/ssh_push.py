# -*- coding: utf-8 -*-
"""上传本地脚本到远端并执行（paramiko）。

用法：
  set SSH_PASS / SSH_HOST / SSH_USER
  python ssh_push.py 本地脚本 远端路径 [参数...]
"""
import os
import posixpath
import sys

import paramiko

HOST = os.environ.get("SSH_HOST", "47.250.161.169")
PORT = int(os.environ.get("SSH_PORT", "22"))
USER = os.environ.get("SSH_USER", "root")
PASS = os.environ.get("SSH_PASS", "")


def main():
    if len(sys.argv) < 3:
        sys.exit("usage: ssh_push.py <local_script> <remote_path> [args...]")
    local = sys.argv[1]
    remote = sys.argv[2]
    extra = " ".join(sys.argv[3:])
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(
        HOST, PORT, USER, PASS,
        timeout=15, banner_timeout=25, auth_timeout=25,
        look_for_keys=False, allow_agent=False,
    )
    sftp = client.open_sftp()
    remote_dir = posixpath.dirname(remote)
    if remote_dir:
        try:
            sftp.stat(remote_dir)
        except IOError:
            sftp.mkdir(remote_dir)
    sftp.put(local, remote)
    sftp.chmod(remote, 0o755)
    sftp.close()

    cmd = "sed -i 's/\\r$//' %s; bash %s %s" % (remote, remote, extra)
    _stdin, stdout, stderr = client.exec_command(cmd, timeout=300)
    out = stdout.read().decode("utf-8", "replace")
    err = stderr.read().decode("utf-8", "replace")
    rc = stdout.channel.recv_exit_status()
    sys.stdout.write("=== STDOUT ===\n" + out)
    if err.strip():
        sys.stdout.write("=== STDERR ===\n" + err)
    sys.stdout.write("=== EXIT %d ===\n" % rc)
    client.close()
    sys.exit(0 if rc == 0 else 1)


if __name__ == "__main__":
    main()
