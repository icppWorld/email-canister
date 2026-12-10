// Video meeting rooms for calendar events, kept in control.db: the
// deployment's rooms, which an admin sets up and every member picks from; each
// mailbox's rooms, which its members set up and share; the room a mailbox's
// new events start with; and each member's OpenChat user id, for a direct chat
// with them. A room is an OpenChat chat, named by its link: a direct chat, a
// group or a community channel. Its invite code (?code=) is in the link only
// when the room hands it to guests.

#pragma once

#include <cstdint>
#include <optional>
#include <string>
#include <vector>

namespace store {

// The scope of the deployment's rooms, where a mailbox's are its id
constexpr int64_t k_deployment_rooms = 0;
// Rooms in one scope, and the bytes of a name and of a link
constexpr size_t k_max_rooms = 20;
constexpr size_t k_max_room_name = 64;
constexpr size_t k_max_room_link = 256;

struct MeetingRoom {
  int64_t id = 0;
  std::string name;
  std::string link;
};

// What a mailbox's new events start with
enum class PresetKind : int64_t {
  k_not_chosen = 0, // its first deployment room, or none without one
  k_none = 1,
  k_direct = 2, // a direct chat with the member who makes the event
  k_room = 3,   // `room`, the deployment's or the mailbox's
};
constexpr PresetKind k_last_preset_kind = PresetKind::k_room;

struct MeetingPreset {
  PresetKind kind = PresetKind::k_not_chosen;
  int64_t room = 0;
};

// An OpenChat canister id as text, such as a user's or a group's: groups of
// up to five lower-case letters and digits, joined by '-'
bool valid_openchat_id(const std::string &id);

// https://oc.app/ and user/<id>, group/<id> or community/<id>/channel/<n>,
// with an optional ?code=<letters and digits>
bool valid_room_link(const std::string &link);

// Why the room cannot be stored, or ""
std::string refuse_room(const MeetingRoom &room);

// A scope's rooms, oldest first, or nullopt when they could not be read
std::optional<std::vector<MeetingRoom>> meeting_rooms(int64_t scope);

// Adds the room when its id is 0, or changes the scope's room of that id.
// The room's id, or "" and the reason in `refused`.
int64_t put_meeting_room(int64_t scope, MeetingRoom room, std::string &refused);

// Deletes the scope's room, and sets the presets that name it to none. ""
// or the reason.
std::string delete_meeting_room(int64_t scope, int64_t id);

std::optional<MeetingPreset> meeting_preset(int64_t mailbox);

// "" or the reason: a room must be the deployment's or the mailbox's own
std::string set_meeting_preset(int64_t mailbox, const MeetingPreset &preset);

// The principal's OpenChat user id, "" without one; nullopt when it could not
// be read
std::optional<std::string> openchat_id(const std::string &principal);

// Stores it; "" deletes it
bool set_openchat_id(const std::string &principal, const std::string &id);

// A purged mailbox's rooms and preset
bool drop_mailbox_rooms(int64_t mailbox);

// The OpenChat ids of principals who are no longer a member of any mailbox
bool drop_orphan_openchat_ids();

} // namespace store
