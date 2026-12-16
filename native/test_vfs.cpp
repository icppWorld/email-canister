// Which files SQLite is told are there: src/store/sqlite_vfs.c.

#include <filesystem>
#include <string>

#include "sqlite3.h"
#include "support.h"

using namespace native;

namespace {

// Asks whether `path` is there; returns the result code, the answer in `found`
int look_up(const std::string &path, int &found) {
  sqlite3_vfs *vfs = sqlite3_vfs_find("canister");
  return vfs->xAccess(vfs, path.c_str(), SQLITE_ACCESS_EXISTS, &found);
}

} // namespace

void test_vfs() {
  int found = -1;
  {
    const std::string test = "SQLite is told a file is there";
    check(test, look_up("control.db", found) == SQLITE_OK && found == 1,
          "control.db is not found");
  }
  for (const char *path :
       {"control.db-journal", "no-directory/file", "control.db/file"}) {
    const std::string test = "SQLite is told a missing file is absent";
    check(test, look_up(path, found) == SQLITE_OK && found == 0,
          std::string(path) + " is not absent");
  }
  {
    // A link to itself: stat fails, but not because the file is missing
    const std::string test = "SQLite is told a file cannot be looked up";
    std::filesystem::create_symlink("loop", "loop");
    const int code = look_up("loop", found);
    std::filesystem::remove("loop");
    check(test, code == SQLITE_IOERR_ACCESS,
          "the result code is " + std::to_string(code));
  }
  {
    const std::string test = "SQLite is told whether a delete found the file";
    sqlite3_vfs *vfs = sqlite3_vfs_find("canister");
    check(test, vfs->xDelete(vfs, "no-file", 0) == SQLITE_IOERR_DELETE_NOENT,
          "a missing file is not reported as missing");
    // unlink refuses a directory, which is still there
    check(test, vfs->xDelete(vfs, "m", 0) == SQLITE_IOERR_DELETE,
          "a file that cannot be deleted is reported as missing");
  }
}
