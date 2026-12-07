#include "swipe_store.h"

#include "db.h"

namespace store {

bool swipes(const std::string &principal, Swipes &chosen) {
  chosen = Swipes{};
  db::Stmt select(db::control(),
                  "SELECT to_left, to_right FROM swipes WHERE principal = ?");
  if (!select) return false;
  if (select.text(1, principal).row()) {
    chosen.left = static_cast<SwipeAction>(select.column_integer(0));
    chosen.right = static_cast<SwipeAction>(select.column_integer(1));
  }
  return !select.failed();
}

bool set_swipes(const std::string &principal, const Swipes &swipes) {
  const Swipes defaults;
  if (swipes.left == defaults.left && swipes.right == defaults.right) {
    db::Stmt remove(db::control(), "DELETE FROM swipes WHERE principal = ?");
    return remove && remove.text(1, principal).done();
  }
  db::Stmt put(db::control(), "INSERT OR REPLACE INTO swipes(principal, "
                              "to_left, to_right) VALUES(?, ?, ?)");
  return put && put.text(1, principal)
                    .integer(2, static_cast<int64_t>(swipes.left))
                    .integer(3, static_cast<int64_t>(swipes.right))
                    .done();
}

bool drop_orphan_swipes() {
  db::Stmt drop(db::control(), "DELETE FROM swipes WHERE principal NOT IN "
                               "(SELECT principal FROM members)");
  return drop && drop.done();
}

} // namespace store
