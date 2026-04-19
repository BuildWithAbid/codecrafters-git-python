import sys
import os


def cmd_init():
    os.mkdir(".git")
    os.mkdir(".git/objects")
    os.mkdir(".git/refs")
    with open(".git/HEAD", "w") as f:
        f.write("ref: refs/heads/main\n")
    print("Initialized git directory")


def main():
    if len(sys.argv) < 2:
        raise RuntimeError("Usage: <command> [<args>...]")

    command = sys.argv[1]

    if command == "init":
        cmd_init()
    else:
        raise RuntimeError(f"Unknown command #{command}")


if __name__ == "__main__":
    main()
