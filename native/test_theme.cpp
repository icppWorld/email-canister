// Whether each person's webmail is light or dark: theirs alone, kept only for
// a member, and gone with their last mailbox.

#include <string>

#include "api.h"
#include "db.h"
#include "support.h"

using namespace native;

namespace {

// How many rows control.db keeps for USER_C
int64_t themes_of_c() {
  return control_integer("SELECT count(*) FROM themes WHERE principal = '" +
                         USER_C + "'");
}

std::string theme(const std::string &value) {
  return "(" + value + " : nat64)";
}

void member(const std::string &test, const std::string &local, bool add) {
  const std::string who = "\"" + local + "\", principal \"" + USER_C + "\"";
  // Adding takes the mailbox's uidvalidity to check too: none here
  if (add) CALL(test, admin_add_member, "(" + who + ", null)", CONTROLLER);
  else CALL(test, admin_remove_member, "(" + who + ")", CONTROLLER);
}

} // namespace

void test_theme(MockIC &mock_ic) {
  (void)mock_ic;
  {
    const std::string test = "without a mailbox: the system's, and no choice";
    expect(test, CALL(test, mail_theme, "()", USER_C), "(0 : nat64)");
    TRAPS(test, mail_theme_set, theme("2"), USER_C,
          "only a member of a mailbox has a theme");
    TRAPS(test, mail_theme_set, theme("1"), ANONYMOUS,
          "only a member of a mailbox has a theme");
  }
  add_mailbox("plover's mailbox", USER_C, "plover");
  {
    const std::string test = "a member keeps their own theme";
    CALL(test, mail_theme_set, theme("2"), USER_C);
    expect(test, CALL(test, mail_theme, "()", USER_C), "(2 : nat64)");
    // Another member of another mailbox still follows the system
    expect(test, CALL(test, mail_theme, "()", USER_A), "(0 : nat64)");
    CALL(test, mail_theme_set, theme("1"), USER_C);
    expect(test, CALL(test, mail_theme, "()", USER_C), "(1 : nat64)");
    TRAPS(test, mail_theme_set, theme("3"), USER_C, "no such theme");
    // The light one is still the one kept
    expect(test, CALL(test, mail_theme, "()", USER_C), "(1 : nat64)");
    CALL(test, mail_theme_set, theme("0"), USER_C);
    expect(test, CALL(test, mail_theme, "()", USER_C), "(0 : nat64)");
    check(test, themes_of_c() == 0, "the system's kept a row");
  }
  {
    const std::string test = "a read that fails is no answer";
    db::fail_statements("SELECT theme FROM themes");
    TRAPS(test, mail_theme, "()", USER_C, "the theme could not be read");
    check(test, db::fail_statements("") == 1, "the read was not tried");
    expect(test, CALL(test, mail_theme, "()", USER_C), "(0 : nat64)");
  }
  {
    const std::string test = "it goes with the member's last mailbox";
    add_mailbox(test, USER_A, "avocet");
    member(test, "avocet", true);
    CALL(test, mail_theme_set, theme("2"), USER_C);
    member(test, "plover", false);
    check(test, themes_of_c() == 1, "it went while they had another mailbox");
    member(test, "avocet", false);
    check(test, themes_of_c() == 0, "it stayed after their last mailbox");
    expect(test, CALL(test, mail_theme, "()", USER_C), "(0 : nat64)");
  }
  {
    const std::string test = "it goes with a purged last mailbox";
    member(test, "avocet", true);
    CALL(test, mail_theme_set, theme("1"), USER_C);
    CALL(test, admin_set_disabled, "(\"avocet\", true)", CONTROLLER);
    expect(test, CALL(test, admin_purge, "(\"avocet\")", CONTROLLER),
           "remaining = 0");
    check(test, themes_of_c() == 0, "it stayed after the purge");
  }
}
