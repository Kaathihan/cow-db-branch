# cow-db-branch Sample Session

Output captured from running `examples/demo.sh` (`init` -> `branch` -> `subset` -> `diff` -> `list`):

```text
=== 1. Initialize store ===
Initialized cow-db-branch store at ./.cowdb
  Database : ./app.db
  Branch   : main (active)
  Strategy : apfs_clone
  Size     : 12.00 KB
  SHA-256  : a4f23fbba4c3364c4c5447ccfbc9d01cb42315991db632e912b06210f7cefa34
  Time     : 4.58 ms

=== 2. Create CoW branch ===
Created branch 'feat-migration' from 'main'
  Strategy : apfs_clone
  Size     : 12.00 KB
  SHA-256  : a4f23fbba4c3364c4c5447ccfbc9d01cb42315991db632e912b06210f7cefa34
  Time     : 4.94 ms

=== 3. Create subsetted branch (max 5 rows/table) ===
Created subset branch 'dev-seed' from 'main' (limit=5)
  Tables   : 2
  Rows     : 10 / 40
  Size     : 12.00 KB
  SHA-256  : f0f43dcb5211ab9bfbbc1172f67e6924e24eeec5e146afdde0b8254074cd5144
  Time     : 2.99 ms
    - orders: 5 / 20 rows
    - users: 5 / 20 rows

=== 4. Diff main vs dev-seed ===
Diff: main -> dev-seed
  TABLE    STATUS     SCHEMA      ROWS_A   ROWS_B    DELTA
  -------------------------------------------------------
  orders   modified   same            20        5      -15
  users    modified   same            20        5      -15

=== 5. List branches ===
Branches for ./app.db (store: ./.cowdb):
  * main             parent=-            strategy=apfs_clone    size=12.00 KB   sha256=a4f23fbba4c3
    feat-migration   parent=main         strategy=apfs_clone    size=12.00 KB   sha256=a4f23fbba4c3
    dev-seed         parent=main         strategy=sqlite_subset size=12.00 KB   sha256=f0f43dcb5211 [subset<=5]
```
