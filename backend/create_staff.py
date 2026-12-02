import sys
from getpass import getpass

import auth
import staff_accounts

USAGE = 'Create or reset:  python backend/create_staff.py add S001 "Full Name"\nDeactivate:       python backend/create_staff.py off S001'

try:
    if len(sys.argv) == 4 and sys.argv[1] == "add":
        staff_accounts.save(sys.argv[2], sys.argv[3], getpass("Password: "), getpass("Repeat: "))
        print("Saved.")
    elif len(sys.argv) == 3 and sys.argv[1] == "off":
        print("Deactivated." if staff_accounts.deactivate(sys.argv[2]) else "No such staff ID.")
    else:
        print(USAGE)
except auth.LoginError as error:
    print(error)
