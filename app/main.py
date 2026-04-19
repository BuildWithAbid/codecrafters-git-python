import sys
import os
import zlib
import hashlib
import struct
import urllib.request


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


OBJ_TYPES = {1: "commit", 2: "tree", 3: "blob", 4: "tag"}


def pkt_lines(data):
    i = 0
    while i < len(data):
        length = int(data[i:i + 4], 16)
        if length == 0:
            i += 4
            yield None
            continue
        payload = data[i + 4:i + length]
        i += length
        yield payload


def build_pkt(line):
    body = line.encode() if isinstance(line, str) else line
    return f"{len(body) + 4:04x}".encode() + body


def fetch_refs(url):
    req = urllib.request.Request(f"{url}/info/refs?service=git-upload-pack")
    with urllib.request.urlopen(req) as r:
        data = r.read()
    refs = {}
    head_sha = None
    for line in pkt_lines(data):
        if line is None or line.startswith(b"#"):
            continue
        line = line.rstrip(b"\n")
        if b"\x00" in line:
            line = line.split(b"\x00", 1)[0]
        sha, _, name = line.partition(b" ")
        if not name:
            continue
        sha = sha.decode()
        name = name.decode()
        refs[name] = sha
        if name == "HEAD":
            head_sha = sha
    return refs, head_sha


def fetch_pack(url, wants):
    body = b""
    for i, w in enumerate(wants):
        if i == 0:
            body += build_pkt(f"want {w} multi_ack_detailed no-done side-band-64k\n")
        else:
            body += build_pkt(f"want {w}\n")
    body += b"0000"
    body += build_pkt("done\n")
    req = urllib.request.Request(
        f"{url}/git-upload-pack",
        data=body,
        headers={"Content-Type": "application/x-git-upload-pack-request"},
    )
    with urllib.request.urlopen(req) as r:
        data = r.read()
    pack = b""
    for line in pkt_lines(data):
        if line is None:
            continue
        if line.startswith(b"NAK"):
            continue
        if line[:1] == b"\x01":
            pack += line[1:]
        elif line[:1] in (b"\x02", b"\x03"):
            continue
        else:
            pack += line
    return pack


def read_varint(buf, pos):
    byte = buf[pos]
    pos += 1
    result = byte & 0x7F
    shift = 7
    while byte & 0x80:
        byte = buf[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        shift += 7
    return result, pos


def apply_delta(base, delta):
    pos = 0
    _, pos = read_varint(delta, pos)
    target_size, pos = read_varint(delta, pos)
    out = bytearray()
    while pos < len(delta):
        cmd = delta[pos]
        pos += 1
        if cmd & 0x80:
            off = 0
            size = 0
            for i in range(4):
                if cmd & (1 << i):
                    off |= delta[pos] << (i * 8)
                    pos += 1
            for i in range(3):
                if cmd & (1 << (4 + i)):
                    size |= delta[pos] << (i * 8)
                    pos += 1
            if size == 0:
                size = 0x10000
            out += base[off:off + size]
        elif cmd:
            out += delta[pos:pos + cmd]
            pos += cmd
        else:
            raise RuntimeError("bad delta op")
    assert len(out) == target_size
    return bytes(out)


def parse_pack(pack):
    assert pack[:4] == b"PACK"
    num_objects = struct.unpack(">I", pack[8:12])[0]
    pos = 12
    objects = {}
    for _ in range(num_objects):
        byte = pack[pos]
        pos += 1
        type_id = (byte >> 4) & 0x7
        size = byte & 0x0F
        shift = 4
        while byte & 0x80:
            byte = pack[pos]
            pos += 1
            size |= (byte & 0x7F) << shift
            shift += 7

        if type_id == 7:
            base_sha = pack[pos:pos + 20].hex()
            pos += 20
            decomp = zlib.decompressobj()
            data = decomp.decompress(pack[pos:])
            pos += len(pack[pos:]) - len(decomp.unused_data)
            base_kind, base_body = objects[base_sha]
            body = apply_delta(base_body, data)
            kind = base_kind
        elif type_id == 6:
            raise RuntimeError("ofs-delta not supported")
        else:
            decomp = zlib.decompressobj()
            data = decomp.decompress(pack[pos:])
            pos += len(pack[pos:]) - len(decomp.unused_data)
            body = data
            kind = OBJ_TYPES[type_id]

        sha = write_object(kind, body)
        objects[sha] = (kind, body)
    return objects


def checkout_tree(tree_sha, base_path):
    _, _, body = read_object(tree_sha)
    for mode, name, child_sha in parse_tree(body):
        target = os.path.join(base_path, name)
        if mode == "40000":
            os.makedirs(target, exist_ok=True)
            checkout_tree(child_sha, target)
        else:
            _, _, content = read_object(child_sha)
            with open(target, "wb") as f:
                f.write(content)
            if mode == "100755":
                os.chmod(target, 0o755)


def cmd_clone(args):
    url = args[0].rstrip("/")
    target = args[1]
    os.makedirs(target, exist_ok=True)
    os.chdir(target)
    cmd_init()

    refs, head_sha = fetch_refs(url)
    if head_sha is None:
        head_sha = refs.get("refs/heads/main") or refs.get("refs/heads/master")

    pack = fetch_pack(url, [head_sha])
    parse_pack(pack)

    os.makedirs(".git/refs/heads", exist_ok=True)
    for name, sha in refs.items():
        if name == "HEAD":
            continue
        ref_path = os.path.join(".git", name)
        os.makedirs(os.path.dirname(ref_path), exist_ok=True)
        with open(ref_path, "w") as f:
            f.write(sha + "\n")

    _, _, commit_body = read_object(head_sha)
    tree_line = commit_body.split(b"\n", 1)[0]
    tree_sha = tree_line.split(b" ", 1)[1].decode()
    checkout_tree(tree_sha, ".")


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
    elif command == "clone":
        cmd_clone(args)
    else:
        raise RuntimeError(f"Unknown command #{command}")


if __name__ == "__main__":
    main()
