// Video meeting rooms for calendar events: the deployment's, which only an
// admin changes, a mailbox's, which its members share, the room a mailbox's
// events start with, and each member's own OpenChat user id.

#include <string>
#include <utility>

#include "api.h"
#include "db.h"
#include "meeting_store.h"
#include "support.h"

using namespace native;

namespace {

const std::string USER_ID = "3skqk-iqaaa-aaaaf-aaa3q-cai";
const std::string GROUP = "https://oc.app/group/ryjl3-tyaaa-aaaaa-aaaba-cai";
const std::string CHANNEL =
    "https://oc.app/community/dgegb-daaaa-aaaar-arlhq-cai/channel/"
    "209373796018851130225332557520295823390";

std::string room(const std::string &id, const std::string &name,
                 const std::string &link) {
  return "(record { id = " + id + " : nat64; name = \"" + name +
         "\"; link = \"" + link + "\" })";
}

std::string preset(const std::string &kind, const std::string &room_id) {
  return "(record { kind = " + kind + " : nat64; room = " + room_id +
         " : nat64 })";
}

// The id a put replied, such as (7 : nat64): its first digits
std::string id_of(const std::string &reply) {
  const size_t first = reply.find_first_of("0123456789");
  if (first == std::string::npos) return "";
  const size_t end = reply.find_first_not_of("0123456789", first);
  return reply.substr(first, end - first);
}

int64_t control_count(const std::string &table, const std::string &where) {
  return control_integer("SELECT count(*) FROM " + table + " WHERE " + where);
}

void member(const std::string &test, const std::string &local,
            const std::string &principal, bool add) {
  const std::string who = "\"" + local + "\", principal \"" + principal + "\"";
  if (add) CALL(test, admin_add_member, "(" + who + ", null)", CONTROLLER);
  else CALL(test, admin_remove_member, "(" + who + ")", CONTROLLER);
}

} // namespace

void test_meetings(MockIC &mock_ic) {
  (void)mock_ic;
  {
    const std::string test = "the link check takes OpenChat chats only";
    using store::valid_room_link;
    check(test, valid_room_link("https://oc.app/user/" + USER_ID), "a user");
    check(test, valid_room_link(GROUP), "a group");
    check(test,
          valid_room_link(
              "https://oc.app/chats/group/ryjl3-tyaaa-aaaaa-aaaba-cai"),
          "a group as OpenChat's Copy url gives it");
    check(test, valid_room_link("https://oc.app/chats/user/" + USER_ID),
          "a direct chat as OpenChat's Copy url gives it");
    check(test, valid_room_link(GROUP + "?code=1a2b3c4d5e6f"), "invite code");
    check(test, valid_room_link(CHANNEL), "a channel");
    check(test, valid_room_link(CHANNEL + "?code=abc"), "a channel's code");
    for (const std::string &bad : {
             std::string("http://oc.app/group/ryjl3-tyaaa-aaaaa-aaaba-cai"),
             std::string("https://oc.app.evil.example/group/ryjl3-tyaaa"),
             std::string("https://evil.example/oc.app/group/ryjl3-tyaaa"),
             std::string("https://oc.app/group/"),
             std::string("https://oc.app/group/ryjl3-tyaaa/"),
             std::string("https://oc.app/group/RYJL3-tyaaa"),
             std::string("https://oc.app/group/ryjl3--tyaaa"),
             std::string("https://oc.app/group/ryjl3tyaaa"),
             std::string("https://oc.app/community/dgegb-daaaa"),
             std::string("https://oc.app/community/dgegb-daaaa/channel/"),
             std::string("https://oc.app/community/dgegb-daaaa/channel/x1"),
             std::string("https://oc.app/hotgroups"),
             std::string(
                 "https://oc.app/chats/community/dgegb-daaaa/channel/1"),
             std::string("https://oc.app/chats/chats/group/ryjl3-tyaaa"),
             GROUP + "?code=",
             GROUP + "?code=a b",
             GROUP + "?code=a&x=1",
             GROUP + "?ref=abc",
             GROUP + "#code",
             GROUP + "?code=" + std::string(33, 'a'),
             "https://oc.app/group/" + std::string(250, 'a'),
         })
      check(test, !valid_room_link(bad), "took " + bad);
  }
  {
    const std::string test = "an OpenChat user id is a canister id's text";
    check(test, store::valid_openchat_id(USER_ID), "a user id");
    for (const std::string &bad :
         {"", "-abc", "abc-", "ab--cd", "abcdef", "ABCDE", "ab cd", "ab/cd",
          "https://oc.app/user/3skqk-iqaaa"})
      check(test, !store::valid_openchat_id(bad), "took " + bad);
  }
  add_mailbox("wren's mailbox", USER_C, "wren");
  add_mailbox("teal's mailbox", USER_A, "teal");
  std::string admin_room;
  {
    const std::string test = "only an admin sets up the deployment's rooms";
    TRAPS(test, admin_meeting_room_put, room("0", "Team", GROUP), USER_C,
          "controllers only");
    TRAPS(test, admin_meeting_rooms, "()", USER_C, "controllers only");
    admin_room = id_of(CALL(test, admin_meeting_room_put,
                            room("0", "Team", GROUP), CONTROLLER));
    check(test, !admin_room.empty(), "no id");
    expect(test, CALL(test, admin_meeting_rooms, "()", CONTROLLER),
           "name = \"Team\"");
    // Every member of every mailbox sees it
    for (const auto &[local, who] :
         {std::pair<std::string, std::string>{"wren", USER_C},
          {"teal", USER_A}})
      expect(test, CALL(test, mail_meeting_rooms, in(local, "()"), who),
             "\"" + GROUP + "\"");
    // No member can change or delete it through their mailbox
    TRAPS(test, mail_meeting_room_put,
          in("wren", room(admin_room, "Mine", GROUP)), USER_C, "no such room");
    TRAPS(test, mail_meeting_room_delete,
          in("wren", "(" + admin_room + " : nat64)"), USER_C, "no such room");
    expect(test, CALL(test, admin_meeting_rooms, "()", CONTROLLER),
           "name = \"Team\"");
  }
  std::string wren_room;
  {
    const std::string test = "a mailbox's rooms are its members' alone";
    wren_room =
        id_of(CALL(test, mail_meeting_room_put,
                   in("wren", room("0", "ATT TowerChain", CHANNEL)), USER_C));
    expect(test, CALL(test, mail_meeting_rooms, in("wren", "()"), USER_C),
           "ATT TowerChain");
    expect_not(test, CALL(test, mail_meeting_rooms, in("teal", "()"), USER_A),
               "ATT TowerChain");
    TRAPS(test, mail_meeting_rooms, in("wren", "()"), USER_A,
          "no such mailbox for this principal");
    TRAPS(test, mail_meeting_room_put,
          in("teal", room(wren_room, "Taken", GROUP)), USER_A, "no such room");
    TRAPS(test, mail_meeting_room_delete,
          in("teal", "(" + wren_room + " : nat64)"), USER_A, "no such room");
    TRAPS(test, admin_meeting_room_delete, "(" + wren_room + " : nat64)",
          CONTROLLER, "no such room");
    // A change keeps the id
    expect_equal(
        test,
        id_of(CALL(test, mail_meeting_room_put,
                   in("wren", room(wren_room, "ATT", CHANNEL)), USER_C)),
        wren_room);
    expect(test, CALL(test, mail_meeting_rooms, in("wren", "()"), USER_C),
           "name = \"ATT\"");
    // A deleted room's id goes to no new room, so that an edit from a list
    // read before the delete cannot change another room
    const std::string gone =
        id_of(CALL(test, mail_meeting_room_put,
                   in("wren", room("0", "Gone", GROUP)), USER_C));
    CALL(test, mail_meeting_room_delete, in("wren", "(" + gone + " : nat64)"),
         USER_C);
    const std::string next =
        id_of(CALL(test, mail_meeting_room_put,
                   in("wren", room("0", "Next", GROUP)), USER_C));
    check(test, next != gone, "a deleted room's id was given out again");
    CALL(test, mail_meeting_room_delete, in("wren", "(" + next + " : nat64)"),
         USER_C);
  }
  {
    const std::string test = "a room's name and link are checked";
    TRAPS(test, mail_meeting_room_put,
          in("wren", room("0", "x", "https://evil.example/")), USER_C,
          "a room's link is an OpenChat link");
    TRAPS(test, mail_meeting_room_put, in("wren", room("0", "", GROUP)), USER_C,
          "a room's name has 1 to 64 bytes");
    TRAPS(test, mail_meeting_room_put,
          in("wren", room("0", std::string(65, 'n'), GROUP)), USER_C,
          "a room's name has 1 to 64 bytes");
    TRAPS(test, mail_meeting_room_put, in("wren", room("0", "a\\\"b", GROUP)),
          USER_C, "no control characters or quotes");
    TRAPS(test, mail_meeting_room_put, in("wren", room("0", "a\\nb", GROUP)),
          USER_C, "no control characters or quotes");
  }
  {
    const std::string test = "a mailbox has at most 20 rooms";
    const int64_t had = control_count("meeting_rooms", "mailbox != 0");
    for (int i = 0; i < 20; ++i)
      CALL(test, mail_meeting_room_put, in("teal", room("0", "r", GROUP)),
           USER_A);
    TRAPS(test, mail_meeting_room_put, in("teal", room("0", "r", GROUP)),
          USER_A, "there are at most 20 rooms");
    check(test, control_count("meeting_rooms", "mailbox != 0") == had + 20,
          "the rooms were not all added");
  }
  {
    const std::string test = "the preset names a room the mailbox can pick";
    // None chosen: kind 0
    expect(test, CALL(test, mail_meeting_rooms, in("wren", "()"), USER_C),
           "kind = 0 ");
    CALL(test, mail_meeting_preset_set, in("wren", preset("3", wren_room)),
         USER_C);
    expect(test, CALL(test, mail_meeting_rooms, in("wren", "()"), USER_C),
           "kind = 3 ");
    CALL(test, mail_meeting_preset_set, in("wren", preset("3", admin_room)),
         USER_C);
    // Another mailbox's room, or one that does not exist, is refused
    TRAPS(test, mail_meeting_preset_set, in("teal", preset("3", wren_room)),
          USER_A, "no such room");
    TRAPS(test, mail_meeting_preset_set, in("teal", preset("3", "999")), USER_A,
          "no such room");
    TRAPS(test, mail_meeting_preset_set, in("teal", preset("4", "0")), USER_A,
          "no such kind of preset");
    // A preset that names no room reads no room
    CALL(test, mail_meeting_preset_set,
         in("teal", preset("1", "18446744073709551615")), USER_A);
    expect(test, CALL(test, mail_meeting_rooms, in("teal", "()"), USER_A),
           "kind = 1 ");
    CALL(test, mail_meeting_preset_set, in("teal", preset("2", "0")), USER_A);
    expect(test, CALL(test, mail_meeting_rooms, in("teal", "()"), USER_A),
           "kind = 2 ");
    // Deleting the room it names takes the preset to no meeting, not to a
    // room the mailbox did not choose
    CALL(test, admin_meeting_room_delete, "(" + admin_room + " : nat64)",
         CONTROLLER);
    expect(test, CALL(test, mail_meeting_rooms, in("wren", "()"), USER_C),
           "kind = 1 ");
    expect(test, CALL(test, mail_meeting_rooms, in("teal", "()"), USER_A),
           "kind = 2 ");
  }
  {
    const std::string test = "a member keeps their own OpenChat user id";
    TRAPS(test, mail_openchat_set, "(\"" + USER_ID + "\")", ANONYMOUS,
          "only a member of a mailbox has an OpenChat user id");
    TRAPS(test, mail_openchat_set, "(\"not an id\")", USER_C,
          "an OpenChat user id looks like");
    CALL(test, mail_openchat_set, "(\"" + USER_ID + "\")", USER_C);
    expect(test, CALL(test, mail_meeting_rooms, in("wren", "()"), USER_C),
           "openchat = \"" + USER_ID + "\"");
    // Another member sees their own, not this one's
    member(test, "wren", USER_A, true);
    expect(test, CALL(test, mail_meeting_rooms, in("wren", "()"), USER_A),
           "openchat = \"\"");
    member(test, "wren", USER_A, false);
    CALL(test, mail_openchat_set, "(\"\")", USER_C);
    expect(test, CALL(test, mail_meeting_rooms, in("wren", "()"), USER_C),
           "openchat = \"\"");
  }
  {
    const std::string test = "a read that fails is no answer";
    db::fail_statements("SELECT id, name, link FROM meeting_rooms");
    TRAPS(test, mail_meeting_rooms, in("wren", "()"), USER_C,
          "the meeting rooms could not be read");
    check(test, db::fail_statements("") == 1, "the read was not tried");
    db::fail_statements("SELECT user_id FROM openchat_ids");
    TRAPS(test, mail_meeting_rooms, in("wren", "()"), USER_C,
          "the meeting rooms could not be read");
    check(test, db::fail_statements("") == 1, "the id's read was not tried");
  }
  {
    const std::string test = "an id goes with the member's last mailbox";
    CALL(test, mail_openchat_set, "(\"" + USER_ID + "\")", USER_C);
    member(test, "teal", USER_C, true);
    member(test, "wren", USER_C, false);
    check(test,
          control_count("openchat_ids", "user_id = '" + USER_ID + "'") == 1,
          "it went while they had another mailbox");
    member(test, "teal", USER_C, false);
    check(test,
          control_count("openchat_ids", "user_id = '" + USER_ID + "'") == 0,
          "it stayed after their last mailbox");
  }
  {
    const std::string test = "a purged mailbox's rooms and preset go with it";
    member(test, "wren", USER_C, true);
    CALL(test, mail_meeting_preset_set, in("wren", preset("3", wren_room)),
         USER_C);
    CALL(test, mail_openchat_set, "(\"" + USER_ID + "\")", USER_C);
    const std::string id =
        std::to_string(control_integer("SELECT id FROM mailboxes WHERE "
                                       "local = 'wren'"));
    CALL(test, admin_set_disabled, "(\"wren\", true)", CONTROLLER);
    expect(test, CALL(test, admin_purge, "(\"wren\")", CONTROLLER),
           "remaining = 0");
    check(test, control_count("meeting_rooms", "mailbox = " + id) == 0,
          "its rooms stayed");
    check(test, control_count("meeting_presets", "mailbox = " + id) == 0,
          "its preset stayed");
    check(test, control_count("openchat_ids", "1") == 0,
          "the member's id stayed");
  }
}
