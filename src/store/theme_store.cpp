#include "theme_store.h"

#include "db.h"

namespace store {

bool theme(const std::string &principal, Theme &chosen) {
  chosen = Theme::k_system;
  db::Stmt select(db::control(),
                  "SELECT theme FROM themes WHERE principal = ?");
  if (!select) return false;
  if (select.text(1, principal).row())
    chosen = static_cast<Theme>(select.column_integer(0));
  return !select.failed();
}

bool set_theme(const std::string &principal, Theme theme) {
  if (theme == Theme::k_system) {
    db::Stmt remove(db::control(), "DELETE FROM themes WHERE principal = ?");
    return remove && remove.text(1, principal).done();
  }
  db::Stmt put(db::control(),
               "INSERT OR REPLACE INTO themes(principal, theme) VALUES(?, ?)");
  return put &&
         put.text(1, principal).integer(2, static_cast<int64_t>(theme)).done();
}

bool drop_orphan_themes() {
  db::Stmt drop(db::control(), "DELETE FROM themes WHERE principal NOT IN "
                               "(SELECT principal FROM members)");
  return drop && drop.done();
}

} // namespace store
