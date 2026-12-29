"""Make someone an admin: python -m app.set_admin EMAIL"""
import sys

from app.db.database import SessionLocal
from app.db.session import get_user_by_email

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with SessionLocal() as db:
        user = get_user_by_email(db, sys.argv[1])
        if not user:
            sys.exit("Nobody has registered with that address")
        user.is_admin = True
        db.commit()
        print(f"{user.name} is now an admin")
