"""Create an admin account. Only someone with access to this computer can run it.

Usage:  python create_admin.py you@example.com
"""
import getpass
import sys

from auth_utils import create_user


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    email = sys.argv[1].strip()
    password = getpass.getpass("Password: ")
    if not email or not password:
        sys.exit("Email and password are required.")
    if password != getpass.getpass("Password again: "):
        sys.exit("The passwords do not match.")

    ok, message = create_user(email, password, role="admin")
    if not ok:
        sys.exit(message)
    print(f"Admin account created for {email}")


if __name__ == "__main__":
    main()
