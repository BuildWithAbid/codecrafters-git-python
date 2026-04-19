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


def parse_tree(body):
    entries = []
    i = 0
    while i < len(body):
        space = body.index(b" ", i)
        mode = body[i:space].decode()
        null = body.index(b"\x00", space)
        name = body[space + 1:null].decode()
        sha = body[null + 1:null + 21].hex()
        entries.append((mode, name, sha))
        i = null + 21
    return entries


def cmd_ls_tree(args):
    name_only = False
    sha = None
    for a in args:
        if a == "--name-only":
            name_only = True
        else:
            sha = a
    if sha is None:
        raise RuntimeError("Usage: ls-tree [--name-only] <sha>")
    kind, _, body = read_object(sha)
    if kind != "tree":
        raise RuntimeError(f"not a tree: {sha}")
    for mode, name, child_sha in parse_tree(body):
        if name_only:
            print(name)
        else:
            obj_kind = "tree" if mode == "40000" else "blob"
            print(f"{mode:0>6} {obj_kind} {child_sha}\t{name}")


def write_tree_from_dir(path):
    entries = []
    for name in sorted(os.listdir(path)):
        if name == ".git":
            continue
        full = os.path.join(path, name)
        if os.path.isdir(full):
            mode = "40000"
            sha_hex = write_tree_from_dir(full)
        else:
            st = os.stat(full)
            mode = "100755" if st.st_mode & 0o111 else "100644"
            with open(full, "rb") as f:
                sha_hex = write_object("blob", f.read())
        entries.append((mode, name, bytes.fromhex(sha_hex)))
    body = b"".join(f"{m} {n}".encode() + b"\x00" + s for m, n, s in entries)
    return write_object("tree", body)


def cmd_write_tree(args):
    print(write_tree_from_dir("."))


def cmd_commit_tree(args):
    tree_sha = args[0]
    parents = []
    message = ""
    i = 1
    while i < len(args):
        if args[i] == "-p":
            parents.append(args[i + 1])
            i += 2
        elif args[i] == "-m":
            message = args[i + 1]
            i += 2
        else:
            i += 1
    author = "Author <author@example.com> 1700000000 +0000"
    lines = [f"tree {tree_sha}"]
    for p in parents:
        lines.append(f"parent {p}")
    lines.append(f"author {author}")
    lines.append(f"committer {author}")
    lines.append("")
    lines.append(message)
    body = ("\n".join(lines) + "\n").encode()
    print(write_object("commit", body))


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
    elif command == "ls-tree":
        cmd_ls_tree(args)
    elif command == "write-tree":
        cmd_write_tree(args)
    elif command == "commit-tree":
        cmd_commit_tree(args)
    else:
        raise RuntimeError(f"Unknown command #{command}")


if __name__ == "__main__":
    main()
