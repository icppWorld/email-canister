#include "meeting_store.h"

#include <string_view>

#include "allowlist.h"
#include "db.h"

namespace store {

namespace {

bool lower_or_digit(char c) {
  return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9');
}

bool alphanumeric(std::string_view s) {
  if (s.empty()) return false;
  for (char c : s) {
    if (!lower_or_digit(c) && !(c >= 'A' && c <= 'Z')) return false;
  }
  return true;
}

bool digits(std::string_view s) {
  if (s.empty() || s.size() > 39) return false; // an OpenChat channel id: u128
  for (char c : s) {
    if (c < '0' || c > '9') return false;
  }
  return true;
}

// Takes `prefix` off the front of `s`
bool take(std::string_view &s, std::string_view prefix) {
  if (s.substr(0, prefix.size()) != prefix) return false;
  s.remove_prefix(prefix.size());
  return true;
}

// The text up to the next '/' or the end, taken off `s`
std::string_view segment(std::string_view &s) {
  const size_t end = s.find('/');
  const std::string_view out = s.substr(0, end);
  s.remove_prefix(end == std::string_view::npos ? s.size() : end);
  return out;
}

} // namespace

bool valid_openchat_id(const std::string &id) {
  if (id.empty() || id.size() > 63) return false;
  size_t group = 0;
  for (char c : id) {
    if (c == '-') {
      if (group == 0) return false;
      group = 0;
    } else if (!lower_or_digit(c) || ++group > 5) {
      return false;
    }
  }
  return group > 0;
}

bool valid_room_link(const std::string &link) {
  if (link.size() > k_max_room_link) return false;
  std::string_view rest = link;
  if (!take(rest, "https://oc.app/")) return false;
  std::string_view code;
  if (const size_t query = rest.find('?'); query != std::string_view::npos) {
    code = rest.substr(query);
    rest = rest.substr(0, query);
    if (!take(code, "?code=") || !alphanumeric(code) || code.size() > 32)
      return false;
  }
  // A group or a user as OpenChat's Copy url gives it, under chats/, or
  // without
  const bool chats = take(rest, "chats/");
  const std::string_view kind = segment(rest);
  if (!take(rest, "/") || !valid_openchat_id(std::string(segment(rest))))
    return false;
  if (kind == "user" || kind == "group") return rest.empty();
  if (chats) return false;
  if (kind != "community" || !take(rest, "/channel/")) return false;
  return digits(rest);
}

std::string refuse_room(const MeetingRoom &room) {
  if (room.name.empty() || room.name.size() > k_max_room_name)
    return "a room's name has 1 to " + std::to_string(k_max_room_name) +
           " bytes";
  // A name goes into a quoted parameter of the event (RFC 5545 3.2)
  if (has_control_character(room.name) ||
      room.name.find('"') != std::string::npos)
    return "a room's name has no control characters or quotes";
  if (!valid_room_link(room.link))
    return "a room's link is an OpenChat link to a user, a group or a "
           "community channel";
  return "";
}

std::optional<std::vector<MeetingRoom>> meeting_rooms(int64_t scope) {
  db::Stmt select(db::control(), "SELECT id, name, link FROM meeting_rooms "
                                 "WHERE mailbox = ? ORDER BY id");
  if (!select) return std::nullopt;
  select.integer(1, scope);
  std::vector<MeetingRoom> rooms;
  while (select.row()) {
    rooms.push_back(MeetingRoom{select.column_integer(0), select.column_text(1),
                                select.column_text(2)});
  }
  if (select.failed()) return std::nullopt;
  return rooms;
}

int64_t put_meeting_room(int64_t scope, MeetingRoom room,
                         std::string &refused) {
  refused = scope >= 0 ? refuse_room(room) : "no such scope";
  if (!refused.empty()) return 0;
  if (room.id == 0) {
    db::Stmt count(db::control(),
                   "SELECT count(*) FROM meeting_rooms WHERE mailbox = ?");
    if (!count || !count.integer(1, scope).row()) {
      refused = "the rooms could not be read";
      return 0;
    }
    if (count.column_integer(0) >= static_cast<int64_t>(k_max_rooms)) {
      refused = "there are at most " + std::to_string(k_max_rooms) + " rooms";
      return 0;
    }
    db::Stmt add(db::control(), "INSERT INTO meeting_rooms(mailbox, name, "
                                "link) VALUES(?, ?, ?)");
    if (!add ||
        !add.integer(1, scope).text(2, room.name).text(3, room.link).done()) {
      refused = "the room could not be stored";
      return 0;
    }
    return db::last_insert_id(db::control());
  }
  db::Stmt change(db::control(), "UPDATE meeting_rooms SET name = ?, link = ? "
                                 "WHERE id = ? AND mailbox = ?");
  if (!change || !change.text(1, room.name)
                      .text(2, room.link)
                      .integer(3, room.id)
                      .integer(4, scope)
                      .done()) {
    refused = "the room could not be stored";
    return 0;
  }
  if (db::changes(db::control()) == 0) {
    refused = "no such room";
    return 0;
  }
  return room.id;
}

std::string delete_meeting_room(int64_t scope, int64_t id) {
  db::Transaction transaction(db::control());
  db::Stmt remove(db::control(),
                  "DELETE FROM meeting_rooms WHERE id = ? AND mailbox = ?");
  if (!transaction || !remove ||
      !remove.integer(1, id).integer(2, scope).done())
    return "the room could not be deleted";
  if (db::changes(db::control()) == 0) return "no such room";
  // The mailboxes that started with it now start with no meeting, rather
  // than with a room they did not choose
  db::Stmt presets(db::control(), "UPDATE meeting_presets SET kind = ?, "
                                  "room = 0 WHERE kind = ? AND room = ?");
  if (!presets ||
      !presets.integer(1, static_cast<int64_t>(PresetKind::k_none))
           .integer(2, static_cast<int64_t>(PresetKind::k_room))
           .integer(3, id)
           .done() ||
      !transaction.commit())
    return "the room could not be deleted";
  return "";
}

std::optional<MeetingPreset> meeting_preset(int64_t mailbox) {
  db::Stmt select(db::control(), "SELECT kind, room FROM meeting_presets "
                                 "WHERE mailbox = ?");
  if (!select) return std::nullopt;
  MeetingPreset preset;
  if (select.integer(1, mailbox).row()) {
    preset.kind = static_cast<PresetKind>(select.column_integer(0));
    preset.room = select.column_integer(1);
  }
  if (select.failed()) return std::nullopt;
  return preset;
}

std::string set_meeting_preset(int64_t mailbox, const MeetingPreset &preset) {
  if (preset.kind < PresetKind::k_not_chosen ||
      preset.kind > k_last_preset_kind)
    return "no such kind of preset";
  if (preset.kind == PresetKind::k_not_chosen) {
    db::Stmt remove(db::control(),
                    "DELETE FROM meeting_presets WHERE mailbox = ?");
    return remove && remove.integer(1, mailbox).done()
               ? ""
               : "the preset could not be stored";
  }
  const int64_t room = preset.kind == PresetKind::k_room ? preset.room : 0;
  if (preset.kind == PresetKind::k_room) {
    db::Stmt find(db::control(), "SELECT 1 FROM meeting_rooms WHERE id = ? "
                                 "AND mailbox IN (?, ?)");
    if (!find) return "the preset could not be stored";
    const bool found = find.integer(1, room)
                           .integer(2, k_deployment_rooms)
                           .integer(3, mailbox)
                           .row();
    if (find.failed()) return "the preset could not be stored";
    if (!found) return "no such room";
  }
  db::Stmt put(db::control(), "INSERT OR REPLACE INTO meeting_presets("
                              "mailbox, kind, room) VALUES(?, ?, ?)");
  return put && put.integer(1, mailbox)
                     .integer(2, static_cast<int64_t>(preset.kind))
                     .integer(3, room)
                     .done()
             ? ""
             : "the preset could not be stored";
}

std::optional<std::string> openchat_id(const std::string &principal) {
  db::Stmt select(db::control(),
                  "SELECT user_id FROM openchat_ids WHERE principal = ?");
  if (!select) return std::nullopt;
  std::string id;
  if (select.text(1, principal).row()) id = select.column_text(0);
  if (select.failed()) return std::nullopt;
  return id;
}

bool set_openchat_id(const std::string &principal, const std::string &id) {
  if (id.empty()) {
    db::Stmt remove(db::control(),
                    "DELETE FROM openchat_ids WHERE principal = ?");
    return remove && remove.text(1, principal).done();
  }
  db::Stmt put(db::control(), "INSERT OR REPLACE INTO openchat_ids("
                              "principal, user_id) VALUES(?, ?)");
  return put && put.text(1, principal).text(2, id).done();
}

bool drop_mailbox_rooms(int64_t mailbox) {
  if (mailbox == k_deployment_rooms) return false;
  db::Stmt rooms(db::control(), "DELETE FROM meeting_rooms WHERE mailbox = ?");
  db::Stmt preset(db::control(),
                  "DELETE FROM meeting_presets WHERE mailbox = ?");
  return rooms && rooms.integer(1, mailbox).done() && preset &&
         preset.integer(1, mailbox).done();
}

bool drop_orphan_openchat_ids() {
  db::Stmt drop(db::control(), "DELETE FROM openchat_ids WHERE principal NOT "
                               "IN (SELECT principal FROM members)");
  return drop && drop.done();
}

} // namespace store
