# Barangay Service Center
DSA Final Project: resident records and document request queuing for a barangay hall.

## Problem
Barangay halls often track residents on paper and serve walk-ins without a clear
order. Records are slow to find, the line causes disputes, and mistakes are hard
to reverse. This system fixes all three.

## How to run
1. Install Python 3.9 or newer (tick "Add Python to PATH" on Windows).
2. Windows: double-click `run.bat`. The first run needs internet to install Flask.
   Or in a terminal:  `pip install -r requirements.txt`  then  `python app.py`
3. Open http://127.0.0.1:5000

Tests:  `python -m unittest discover tests -v`

The database is `database/barangay.db`, filled with fictional sample residents.
To start over, stop the app, delete that file and run again.

## Sign-in accounts (demo only)
| Username | Password | Role |
|---|---|---|
| admin | admin123 | Everything, including delete and Login Activity |
| staff | staff123 | No delete, no Login Activity, undoes only own actions |

Passwords are stored as hashes, not plain text. A notification after sign-in shows
your last sign-in and any failed attempts since then.

## Registration with a real email
1. Use a Gmail account for sending. Turn on 2-Step Verification, then create an
   App Password at https://myaccount.google.com/apppasswords
2. Put the Gmail address and the 16-letter app password in `email_config.json`.
   Do not use your normal Gmail password.
3. Restart the app. Registrants now receive a 6-digit code by email.

If the file is left blank, the code is printed in the terminal instead.
After verifying, the account stays pending until an admin approves it in
**User Accounts**.

**Before submitting or sharing the project, clear `email_config.json`.**

## Where each concept is
| Concept | File | Used in |
|---|---|---|
| Queue (linked list) | dsa/queue.py | Service Queue page |
| Stack | dsa/stack.py | Undo button, Undo History page |
| Binary Search Tree | dsa/bst.py | Name Directory page |
| Merge sort | dsa/sorting.py | Residents table, Search & Sort page |
| Binary search | dsa/searching.py | Search & Sort page |
| Linear search | dsa/searching.py | Residents search box |

Other files: `app.py` (pages and actions), `database.py` (SQLite),
`templates/` and `static/` (interface), `tests/` (automated tests).
