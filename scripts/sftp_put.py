# -*- coding: utf-8 -*-
"""SFTP 上传单个文件到远端。"""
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
        sys.exit("usage: sftp_put.py <local_file> <remote_path>")
    local, remote = sys.argv[1], sys.argv[2]
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, PORT, USER, PASS, timeout=15,
                   banner_timeout=25, auth_timeout=25,
                   look_for_keys=False, allow_agent=False)
    sftp = client.open_sftp()
    sftp.put(local, remote)
    print("uploaded %s -> %s (%d bytes)" % (local, remote, os.path.getsize(local)))
    sftp.close()
    client.close()


if __name__ == "__main__":
    main()