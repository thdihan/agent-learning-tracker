"""Container entrypoint: make the data volume writable, drop root, then run the CLI.

Docker creates a missing bind-mount folder as root. Running as root briefly lets us
hand ./data to PUID:PGID (default 1000:1000, set them to your own `id -u` / `id -g`
so notes and the database are owned by you on the host), then run unprivileged.
"""

import os
import sys
from pathlib import Path


def _chown_tree(root: Path, uid: int, gid: int) -> None:
    for path in [root, *root.rglob("*")]:
        try:
            st = path.lstat()
            if st.st_uid != uid or st.st_gid != gid:
                os.lchown(path, uid, gid)
        except FileNotFoundError:
            continue


def main() -> None:
    if os.geteuid() == 0:
        uid = int(os.environ.get("PUID", "1000"))
        gid = int(os.environ.get("PGID", "1000"))
        data_dir = Path(os.environ.get("LT_DATA_DIR", "/data"))
        data_dir.mkdir(parents=True, exist_ok=True)
        _chown_tree(data_dir, uid, gid)
        os.setgroups([])
        os.setgid(gid)
        os.setuid(uid)
        os.environ["HOME"] = str(data_dir)
    args = sys.argv[1:] or ["serve"]
    os.execvp("learning-tracker", ["learning-tracker", *args])


if __name__ == "__main__":
    main()
