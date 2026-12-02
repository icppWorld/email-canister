// Reads a calendar invitation that came by mail, a text/calendar part (RFC
// 5545, RFC 5546). It is hostile input: of the sender's text only a fixed list
// of properties is kept, each written anew, so what the calendar stores has a
// known shape. Nothing here traps.

#pragma once

#include <cstdint>
#include <optional>
#include <string>
#include <vector>

namespace ingest {

// A time zone the invitation's times are in, under a name of its own
struct InvitationZone {
  std::string tzid;
  std::vector<std::string> lines; // a VTIMEZONE's, unfolded
};

struct Invitation {
  bool cancel{false};    // METHOD:CANCEL, whose event has no more than its ids
  std::string sender;    // the From address, in lower case
  std::string domain;    // that delivered it, in lower case, or empty
  std::string uid;       // the sender's own
  std::string organizer; // the address, in lower case, or empty
  int64_t sequence{0};
  int64_t stamp{0}; // DTSTAMP, in UTC seconds
  int64_t starts{0};
  int64_t ends{0}; // UTC seconds, widened when the times are in no known offset
  std::vector<std::string> lines; // the VEVENT's after its UID, unfolded
  std::vector<InvitationZone> zones;
};

// The one event a REQUEST or a CANCEL from `sender`, delivered by `domain`, is
// about, or nullopt for anything else, and for an event that repeats or is one
// date of a repeat
std::optional<Invitation> read_invitation(const std::string &ics,
                                          const std::string &sender,
                                          const std::string &domain);

// With a to z in upper case
std::string upper_ascii(std::string s);

} // namespace ingest
