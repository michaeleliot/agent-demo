"""Issue or rotate a local research API token."""

import argparse
from secrets import token_hex

from .store import SessionStore


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("user_id", help="Stable user ID, such as alice")
    args = parser.parse_args()
    user_id = args.user_id.strip()
    if not user_id:
        parser.error("user_id must not be blank")
    token = token_hex(32)
    SessionStore.from_env().set_user_token(user_id, token)
    print(token)


if __name__ == "__main__":
    main()
