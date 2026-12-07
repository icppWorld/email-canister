// What a swipe across a message row does in each person's webmail: theirs
// alone, kept only for a member, and gone with their last mailbox.

#include <string>

#include "api.h"
#include "db.h"
#include "support.h"

using namespace native;

namespace {

// How many rows control.db keeps for USER_C
int64_t swipes_of_c() {
  return control_integer("SELECT count(*) FROM swipes WHERE principal = '" +
                         USER_C + "'");
}

std::string swipes(const std::string &left, const std::string &right) {
  return "(record { left = " + left + " : nat64; right = " + right +
         " : nat64 })";
}

// The reply holds both sides as given, in whichever order the fields come
void expect_swipes(const std::string &test, const std::string &reply,
                   const std::string &left, const std::string &right) {
  expect(test, reply, "left = " + left + " ");
  expect(test, reply, "right = " + right + " ");
}

void member(const std::string &test, const std::string &local, bool add) {
  const std::string who = "\"" + local + "\", principal \"" + USER_C + "\"";
  // Adding takes the mailbox's uidvalidity to check too: none here
  if (add) CALL(test, admin_add_member, "(" + who + ", null)", CONTROLLER);
  else CALL(test, admin_remove_member, "(" + who + ")", CONTROLLER);
}

} // namespace

void test_swipes(MockIC &mock_ic) {
  (void)mock_ic;
  const std::string defaults = swipes("0", "1");
  {
    const std::string test = "without a mailbox: the defaults, and no choice";
    expect_swipes(test, CALL(test, mail_swipes, "()", USER_C), "0", "1");
    TRAPS(test, mail_swipes_set, swipes("2", "4"), USER_C,
          "only a member of a mailbox has swipe actions");
    TRAPS(test, mail_swipes_set, swipes("2", "4"), ANONYMOUS,
          "only a member of a mailbox has swipe actions");
  }
  add_mailbox("knot's mailbox", USER_C, "knot");
  {
    const std::string test = "a member keeps their own swipe actions";
    CALL(test, mail_swipes_set, swipes("2", "4"), USER_C);
    expect_swipes(test, CALL(test, mail_swipes, "()", USER_C), "2", "4");
    // Another member of another mailbox still has the defaults
    expect_swipes(test, CALL(test, mail_swipes, "()", USER_A), "0", "1");
    CALL(test, mail_swipes_set, swipes("3", "0"), USER_C);
    expect_swipes(test, CALL(test, mail_swipes, "()", USER_C), "3", "0");
    TRAPS(test, mail_swipes_set, swipes("5", "0"), USER_C,
          "no such swipe action");
    TRAPS(test, mail_swipes_set, swipes("0", "5"), USER_C,
          "no such swipe action");
    // The last choice is still the one kept
    expect_swipes(test, CALL(test, mail_swipes, "()", USER_C), "3", "0");
    CALL(test, mail_swipes_set, defaults, USER_C);
    expect_swipes(test, CALL(test, mail_swipes, "()", USER_C), "0", "1");
    check(test, swipes_of_c() == 0, "the defaults kept a row");
  }
  {
    const std::string test = "a read that fails is no answer";
    db::fail_statements("SELECT to_left, to_right FROM swipes");
    TRAPS(test, mail_swipes, "()", USER_C,
          "the swipe actions could not be read");
    check(test, db::fail_statements("") == 1, "the read was not tried");
    expect_swipes(test, CALL(test, mail_swipes, "()", USER_C), "0", "1");
  }
  {
    const std::string test = "they go with the member's last mailbox";
    add_mailbox(test, USER_A, "eider");
    member(test, "eider", true);
    CALL(test, mail_swipes_set, swipes("4", "4"), USER_C);
    member(test, "knot", false);
    check(test, swipes_of_c() == 1, "they went while they had another mailbox");
    member(test, "eider", false);
    check(test, swipes_of_c() == 0, "they stayed after their last mailbox");
    expect_swipes(test, CALL(test, mail_swipes, "()", USER_C), "0", "1");
  }
  {
    const std::string test = "they go with a purged last mailbox";
    member(test, "eider", true);
    CALL(test, mail_swipes_set, swipes("2", "3"), USER_C);
    CALL(test, admin_set_disabled, "(\"eider\", true)", CONTROLLER);
    expect(test, CALL(test, admin_purge, "(\"eider\")", CONTROLLER),
           "remaining = 0");
    check(test, swipes_of_c() == 0, "they stayed after the purge");
  }
}
