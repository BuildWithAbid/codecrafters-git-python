import sys
import os
import zlib
import hashlib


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


def write_object(kind, body):
    header = f"{kind} {len(body)}".encode() + b"\x00"
    store = header + body
    sha = hashlib.sha1(store).hexdigest()
    dir_path = os.path.join(".git", "objects", sha[:2])
    os.makedirs(dir_path, exist_ok=True)
    file_path = os.path.join(dir_path, sha[2:])
    if not os.path.exists(file_path):
        with open(file_path, "wb") as f:
            f.write(zlib.compress(store))
    return sha


def cmd_cat_file(args):
    if len(args) < 2 or args[0] != "-p":
        raise RuntimeError("Usage: cat-file -p <sha>")
    sha = args[1]
    _, _, body = read_object(sha)
    sys.stdout.buffer.write(body)


def cmd_hash_object(args):
    write = False
    path = None
    for a in args:
        if a == "-w":
            write = True
        else:
            path = a
    if path is None:
        raise RuntimeError("Usage: hash-object [-w] <file>")
    with open(path, "rb") as f:
        data = f.read()
    if write:
        sha = write_object("blob", data)
    else:
        header = f"blob {len(data)}".encode() + b"\x00"
        sha = hashlib.sha1(header + data).hexdigest()
    print(sha)


def main():
    if len(sys.argv) < 2:
        raise RuntimeError("Usage: <command> [<args>...]")

    command = sys.argv[1]
    args = sys.argv[2:]

    if command == "init":
        cmd_init()
    elif command == "cat-file":
        cmd_cat_file(args)
    elif command == "hash-object":
        cmd_hash_object(args)
    else:
        raise RuntimeError(f"Unknown command #{command}")


if __name__ == "__main__":
    main()
