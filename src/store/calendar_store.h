// A mailbox's calendar: its events, the time zones they name, and the secret
// address of its iCalendar feed. The webmail writes each event as one
// standard VEVENT block (RFC 5545); this code checks the block's shape,
// stores it, and joins the blocks into the feed, folded anew at 75 octets.
// It never reads recurrence rules or time zones. Invitations that came by
// mail are events too, written here from what src/ingest/invitation.h keeps
// of them. Nothing here traps.

#pragma once

#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

#include "allowlist.h"
#include "invitation.h"

namespace store {

const size_t k_max_event_bytes = 16384;         // one VEVENT or VTIMEZONE block
const int64_t k_max_events = 5000;              // per calendar
const int64_t k_max_zones = 100;                // per calendar
const size_t k_max_zones_per_event = 4;         // in one put
const size_t k_max_uid = 255;                   // characters
const int64_t k_max_unanswered = 500;           // invitations, per calendar
const int64_t k_max_dates_of_repeat = 100;      // that differ
const size_t k_max_feed_bytes = 1'900'000;      // under the IC's 2 MB reply
const int64_t k_feed_past_seconds = 31'536'000; // a year of past events
const size_t k_max_guests = ingest::k_max_guests; // in one invitation

struct TimeZone {
  std::string tzid;
  std::string block;
};

// What an event that came by mail has besides
struct InvitationInfo {
  std::string sender; // the From address
  bool accepted{false};
  std::vector<TimeZone> zones; // that its times are in
  // Whom an answer goes to, or empty when it cannot be answered by mail
  std::string organizer;
};

struct Event {
  std::string uid;
  std::string vevent;
  int64_t starts{0}; // UTC seconds
  int64_t ends{0};   // UTC seconds, far ahead for a repeat that never ends
  int64_t modified_ns{0};
  int64_t row{0};                           // the cursor of a page
  std::optional<InvitationInfo> invitation; // as listed
};

struct EventPage {
  std::vector<Event> items;
  std::optional<int64_t> cursor; // absent when there is nothing more
};

// The events that overlap [from, to), after `cursor`, up to `limit` of them
// and about `max_bytes` of blocks
std::optional<EventPage> list_events(const Mailbox &box, int64_t from,
                                     int64_t to, std::optional<int64_t> cursor,
                                     int64_t limit, size_t max_bytes);

// Adds or replaces the event, with the zones it names: the block must be one
// VEVENT whose UID line is the uid, with one DTSTAMP and one DTSTART, and each
// zone one VTIMEZONE whose TZID line is its tzid, one for each TZID the event
// names. Returns why it was refused, or nullopt when the database failed;
// empty when it is stored. A zone no event names any more is dropped.
std::optional<std::string> put_event(const Mailbox &box, const Event &event,
                                     const std::vector<TimeZone> &zones);

// Whether there was such an event, or nullopt when the database failed. An
// invitation deleted here stays deleted when its sender updates it.
std::optional<bool> delete_event(const Mailbox &box, const std::string &uid);

// Accepts an invitation, which puts its event in the feed; nothing is sent.
// Whether it was not answered yet, or nullopt when the database failed.
std::optional<bool> accept_invitation(const Mailbox &box,
                                      const std::string &uid);

// An answer to an invitation, for its organizer
struct Answer {
  // The uid of the event it is about: for one date of a repeat, the whole
  // event's, as the answer is for all its dates
  std::string event;
  std::string organizer; // whom it goes to
  std::string title;     // the event's, as plain text, or empty
  std::string ics;       // a METHOD:REPLY calendar (RFC 5546)
};

// The answer of `attendee`, an address, accepting or declining the invitation
// with this uid, written at `now_seconds`. Returns why there is none, or
// nullopt when the database failed; empty when `out` holds it.
std::optional<std::string> answer_of(const Mailbox &box, const std::string &uid,
                                     bool accept, const std::string &attendee,
                                     int64_t now_seconds, Answer &out);

// A member's event as mail for its guests
struct Invite {
  std::string title; // the event's, as plain text, or empty
  std::string ics;   // a METHOD:REQUEST or METHOD:CANCEL calendar (RFC 5546)
};

// The invitation to the event with this uid for `guests`, who must each be an
// ATTENDEE of it, or with `cancel` its cancellation for them, written at
// `now_seconds`. The event must be a member's with `organizer`, an address, as
// its ORGANIZER. Returns why there is none, or nullopt when the database
// failed; empty when `out` holds it.
std::optional<std::string> invite_of(const Mailbox &box, const std::string &uid,
                                     const std::string &organizer,
                                     const std::vector<std::string> &guests,
                                     bool cancel, int64_t now_seconds,
                                     Invite &out);

// Adds, updates or cancels the event of an invitation that came in the
// message `message_uid`, in the caller's write. An update or a
// cancellation must come from the same sender, delivered by the same domain,
// and name the same organizer; an older one changes nothing, and so does one
// for an event a member deleted, unless a member adds it again (`by_member`).
enum class Applied {
  Failed,    // the database did
  Refused,   // it cannot be stored, as when the calendar is full
  Outdated,  // a member adds a deleted one that its sender changed since
  Unchanged, // the calendar has it, or a later one
  Changed,
};
// Whether an invitation that no signature vouches for, sent through another
// domain than its sender's, is of one the calendar has from that sender
// signed: the same sender, organizer and UID (docs/protocols.md, D34). It
// changes nothing then. Nullopt when that cannot be read.
std::optional<bool> signed_before(sqlite3 *file,
                                  const ingest::Invitation &invitation);

// Whether `uid`, as a message remembers the invitation it brought, is the one
// `invitation` is stored under
bool stored_as(const ingest::Invitation &invitation, const std::string &uid);

Applied apply_invitation(sqlite3 *file, int64_t message_uid,
                         const ingest::Invitation &invitation, int64_t now_ns,
                         bool by_member);

// Whether apply_reply could take `reply`: the mailbox organizes the event it
// answers and invites its guest, or that cannot be read now
bool may_apply_reply(sqlite3 *file, const ingest::Reply &reply,
                     const std::string &organizer);

// Records a guest's answer to the member's event it is about, and writes it
// into the event's block, in the caller's write: the event's ORGANIZER, and the
// answer's when it names one, must be `organizer`, the mailbox's own address,
// and the event must name the guest as an ATTENDEE. An answer no later than
// the last one recorded, by SEQUENCE and then DTSTAMP, changes nothing. A
// block the answers would make too large stays as it is (Refused), and so does
// a member's save of it: the answers stay recorded.
Applied apply_reply(sqlite3 *file, const ingest::Reply &reply,
                    const std::string &organizer, int64_t now_ns);

// Takes an invitation's event out of the calendar while no member has accepted
// it, with the dates of it that differ, in the caller's write. False on
// failure.
bool drop_unanswered(sqlite3 *file, const std::string &uid);

// The token of the mailbox's feed, empty while it is not shared, or nullopt
// when the registry failed
std::optional<std::string> feed_token(int64_t mailbox);

// Shares the mailbox's calendar under `token`, or with an empty token stops
// sharing it. Any earlier address stops working.
bool set_feed_token(int64_t mailbox, const std::string &token);

// The enabled mailbox whose feed has this token: Found, with its id and local
// part, Missing, or Failed
Lookup feed_mailbox(const std::string &token, int64_t &id, std::string &local);

// The calendar as one iCalendar file, named `name`, with the events that end
// after `now - k_feed_past_seconds`: the latest when they would not fit. An
// invitation is in it once a member accepted it, with the guest line of
// `name`, the mailbox's address, as accepted.
std::optional<std::string> feed(sqlite3 *file, const std::string &name,
                                int64_t now_seconds);

// Appends `line` and a CRLF to `out`, folded at 75 octets without splitting a
// UTF-8 character (RFC 5545 3.1)
void append_line(std::string &out, std::string_view line);

} // namespace store
