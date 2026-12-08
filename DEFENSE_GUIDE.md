# Defense Guide
Everyone should read all of it: the instructor may ask any member anything.

## How the system works
SQLite is the permanent storage. When a page needs a structure, app.py reads the
rows and loads them into our own Queue, Stack or Tree (`load_queues`,
`load_stack`, `build_tree`). The structure then decides the order or the result,
and changes are saved back to the database.

## Login and authorization
- Authentication (who are you): the password is checked against a stored hash.
- Authorization (what may you do): `admin_only` blocks staff on the server, so
  hiding the Delete button is not the only protection.
- `require_login` runs before every page.
- Registration: a 6-digit code is emailed, only its hash is stored, it expires in
  10 minutes and allows 5 tries. An admin then approves the account.
- Limitation: no password reset and no lockout after repeated login failures.

## 1. Queue
- Idea: First In, First Out, like a real line.
- Steps: `enqueue` links a new node after `rear`. `dequeue` returns `front` and
  moves `front` to the next node. Both are O(1).
- Why: whoever arrives first is served first.
- Priority lane: there are two queues. Seniors, PWDs and pregnant residents go to
  the priority queue, which is emptied first. This is NOT a heap priority queue.
  Limitation: if priority people keep arriving, the regular lane waits.

## 2. Stack
- Idea: Last In, First Out.
- Steps: every add, edit, delete, queue, serve or remove is pushed. Undo pops the
  top one and does the reverse.
- Why: undoing must start from the newest change. Undoing an older one first
  could break later ones.

## 3. Binary Search Tree
- Idea: smaller names go left, larger go right.
- Search: compare with the root, go left or right, repeat until found or empty.
- In-order traversal (left, node, right) gives A to Z.
- Complexity: average O(log n), worst O(n) if names are inserted already sorted
  (the tree becomes a chain). A self-balancing tree such as AVL would fix that.
- Deleting: we rebuild the tree from the database each time the page opens, so a
  deleted resident is simply not inserted.

## 4. Merge sort
- Steps: split in halves until single items, then merge two sorted halves by
  repeatedly taking the smaller front item.
- O(n log n) in all cases, stable (ties keep their order), uses O(n) extra memory.
- Why not bubble sort: it is O(n^2). The Search & Sort page shows both counts.

## 5. Binary search and linear search
- Binary: look at the middle, discard half, repeat. O(log n). Needs sorted data,
  so we merge sort by resident number first.
- Linear: check every record. O(n). Used for partial text such as "an", which
  binary search cannot do on names.
- Honest point: for a single lookup, sorting first costs more than a linear
  search. Binary search pays off when sorted data is searched many times.

## Suggested demo (about 8 minutes)
| Member | Part |
|---|---|
| 1 | Problem, dashboard, add and edit a resident (CRUD) |
| 2 | Queue: add a young resident and a senior, serve next. Then Undo (stack) |
| 3 | Name Directory: search "Santos", explain the highlighted path |
| 4 | Binary search step by step, merge sort steps, why these were chosen |

## Likely questions
- **Stack vs queue?** Stack removes the newest, queue removes the oldest.
- **Why a linked list for the queue?** Removing from the front of an array shifts
  every item (O(n)). Moving a pointer is O(1).
- **Is the stack your own?** The class is ours. Inside it uses a Python list,
  where adding and removing at the end are O(1).
- **Do you use Python's sort()?** Not in the system. Only the tests use it, to
  check that our merge sort is correct.
- **What would you improve?** Password change and lockout, a balanced tree, printable
  certificates, and a rule so the regular lane is not starved.
- **Did you use AI?** Answer truthfully. The instructions allow it as assistance
  if you can explain the code.

## Before the defense
The instructions say all members must take part in development and the system
must be original. Have each member change or add something small (a new document
type, a new sort option, a new field) and run the tests. It is the quickest way to
learn the code.
