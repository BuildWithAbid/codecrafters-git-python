import sys
import os
import zlib


def cmd_init():
    os.mkdir(".git")
    os.mkdir(".git/objects")
    os.mkdir(".git/refs")
    with open(".git/HEAD", "w") as f:
        f.write("ref: refs/heads/main\n")
    print("Initialized git directory")


def read_object(sha):
    path = os.path.join(".git", "objects", sha[:2], sha[2:])
    with open(path, "rb") as f:
        raw = zlib.decompress(f.read())
    header_end = raw.index(b"\x00")
    header = raw[:header_end]
    body = raw[header_end + 1:]
    kind, _, size = header.partition(b" ")
    return kind.decode(), int(size), body


def cmd_cat_file(args):
    if len(args) < 2 or args[0] != "-p":
        raise RuntimeError("Usage: cat-file -p <sha>")
    sha = args[1]
    _, _, body = read_object(sha)
    sys.stdout.buffer.write(body)


def main():
    if len(sys.argv) < 2:
        raise RuntimeError("Usage: <command> [<args>...]")

    command = sys.argv[1]
    args = sys.argv[2:]

    if command == "init":
        cmd_init()
    elif command == "cat-file":
        cmd_cat_file(args)
    else:
        raise RuntimeError(f"Unknown command #{command}")


if __name__ == "__main__":
    main()
