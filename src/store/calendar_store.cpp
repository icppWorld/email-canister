#include "calendar_store.h"

#include <algorithm>
#include <map>
#include <string_view>
#include <utility>

#include "db.h"
#include "sha256.h"

namespace store {

namespace {

// Lines end in CRLF, and no other control character but a tab appears
bool clean_lines(std::string_view block) {
  for (size_t i = 0; i < block.size(); ++i) {
    const auto c = static_cast<unsigned char>(block[i]);
    if (c == '\r') {
      if (i + 1 >= block.size() || block[i + 1] != '\n') return false;
      ++i;
    } else if (c == '\n' || c == 0x7f || (c < 0x20 && c != '\t')) {
      return false;
    }
  }
  return true;
}

// The block's lines, split on CRLF
std::vector<std::string_view> lines_of(std::string_view block) {
  std::vector<std::string_view> lines;
  size_t start = 0;
  while (true) {
    const size_t end = block.find("\r\n", start);
    if (end == std::string_view::npos) {
      lines.push_back(block.substr(start));
      return lines;
    }
    lines.push_back(block.substr(start, end - start));
    start = end + 2;
  }
}

// A name that needs no quoting or escaping in a URL or a property value
bool plain_name(std::string_view s, size_t max, std::string_view extra) {
  if (s.empty() || s.size() > max) return false;
  for (char c : s) {
    const bool alnum = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
                       (c >= '0' && c <= '9');
    if (!alnum && extra.find(c) == std::string_view::npos) return false;
  }
  return true;
}

// The block's content lines, unfolded (RFC 5545 3.1): a line that starts
// with a space or a tab continues the one before
std::vector<std::string> unfolded(const std::vector<std::string_view> &raw) {
  std::vector<std::string> lines;
  for (std::string_view line : raw) {
    if (!lines.empty() && !line.empty() && (line[0] == ' ' || line[0] == '\t'))
      lines.back().append(line.substr(1));
    else lines.emplace_back(line);
  }
  return lines;
}

std::string upper(std::string s) {
  for (char &c : s) {
    if (c >= 'a' && c <= 'z') c = static_cast<char>(c - 'a' + 'A');
  }
  return s;
}

// The component a BEGIN or END line names, in upper case, or empty for any
// other line. A line is read in any case, as a parser reads it.
std::string component_of(const std::string &line, std::string_view keyword) {
  const size_t colon = line.find(':');
  if (colon == std::string::npos || upper(line.substr(0, colon)) != keyword)
    return "";
  return upper(line.substr(colon + 1));
}

// A BEGIN or END line with parameters, which parsers read differently: some
// as a component's edge, others as a property
bool has_parameters(const std::string &line) {
  const size_t cut = line.find_first_of(":;");
  if (cut == std::string::npos || line[cut] != ';') return false;
  const std::string name = upper(line.substr(0, cut));
  return name == "BEGIN" || name == "END";
}

// The components a calendar holds, which no block may hold inside it
const std::string_view k_outer[] = {"VCALENDAR", "VEVENT", "VTIMEZONE"};

// Why `block` is not one `component` that has the property line `id_line`,
// or empty. It may hold subcomponents, such as a VALARM.
std::string invalid_block(std::string_view block, std::string_view component,
                          const std::string &id_line) {
  if (block.size() > k_max_event_bytes) return "the block is too large";
  if (!clean_lines(block))
    return "lines must end in CRLF, with no other control characters";
  // The first and last lines exactly as the webmail writes them, unfolded
  const std::vector<std::string_view> raw = lines_of(block);
  const std::vector<std::string> lines = unfolded(raw);
  if (lines.size() < 3 || lines.front() != "BEGIN:" + std::string(component) ||
      lines.back() != "END:" + std::string(component) ||
      raw.back() != lines.back())
    return "the block must be one " + std::string(component);
  // Subcomponents, such as a VALARM, must nest; the id is read only on the
  // block's own component, once
  const std::string id_name = upper(id_line.substr(0, id_line.find(':')));
  std::vector<std::string> open;
  int ids = 0;
  for (size_t i = 1; i + 1 < lines.size(); ++i) {
    if (has_parameters(lines[i]))
      return "the block has a BEGIN or END line with parameters";
    const std::string begins = component_of(lines[i], "BEGIN");
    const std::string ends = component_of(lines[i], "END");
    for (std::string_view outer : k_outer) {
      if (begins == outer || ends == outer)
        return "the block holds another " + std::string(outer);
    }
    if (!begins.empty()) {
      open.push_back(begins);
    } else if (!ends.empty()) {
      if (open.empty() || open.back() != ends)
        return "the block's components do not nest";
      open.pop_back();
    } else if (open.empty() &&
               upper(lines[i].substr(0, lines[i].find_first_of(":;"))) ==
                   id_name) {
      if (lines[i] != id_line) return "the block has another " + id_name;
      ++ids;
    }
  }
  if (!open.empty()) return "the block's components do not nest";
  if (ids != 1)
    return ids == 0 ? "the block has no " + id_line
                    : "the block has more than one " + id_name;
  return "";
}

enum InvitationState : int64_t { Unanswered = 0, Accepted = 1, Deleted = 2 };

// The line of an invitation's block that a cancellation changes: the block is
// ours, so it has this line once, and no text in it holds a line break
const std::string_view k_confirmed = "\r\nSTATUS:CONFIRMED\r\n";
const std::string_view k_cancelled = "\r\nSTATUS:CANCELLED\r\n";

std::string invalid_event(const Event &event) {
  if (!plain_name(event.uid, k_max_uid, "@._-"))
    return "the uid must be letters, digits and @._- only";
  if (event.starts < 0 || event.ends < event.starts)
    return "the event must end after it starts";
  return invalid_block(event.vevent, "VEVENT", "UID:" + event.uid);
}

std::string invalid_zones(const std::vector<TimeZone> &zones) {
  if (zones.size() > k_max_zones_per_event)
    return "too many time zones in one event";
  for (const TimeZone &zone : zones) {
    if (!plain_name(zone.tzid, 64, "/_+-"))
      return "the time zone must be an IANA name";
    std::string why =
        invalid_block(zone.block, "VTIMEZONE", "TZID:" + zone.tzid);
    if (!why.empty()) return why;
  }
  return "";
}

// Drops the zones no event names any more
bool drop_unused_zones(sqlite3 *file) {
  db::Stmt drop(file, "DELETE FROM zones WHERE NOT EXISTS (SELECT 1 FROM "
                      "event_zones e WHERE e.tzid = zones.tzid)");
  return drop && drop.done();
}

// Folds a line we write ourselves at 75 octets, as RFC 5545 asks, without
// splitting a UTF-8 character
void append_line(std::string &out, std::string_view line) {
  size_t taken = 0;
  size_t room = 75;
  while (line.size() - taken > room) {
    size_t cut = taken + room;
    while (cut > taken &&
           (static_cast<unsigned char>(line[cut]) & 0xC0) == 0x80)
      --cut;
    out.append(line.substr(taken, cut - taken));
    out.append("\r\n ");
    taken = cut;
    room = 74; // the leading space counts
  }
  out.append(line.substr(taken));
  out.append("\r\n");
}

// A TEXT value, escaped (RFC 5545 3.3.11)
std::string text_value(std::string_view s) {
  std::string out;
  for (char c : s) {
    if (c == '\\' || c == ';' || c == ',') out.push_back('\\');
    out.push_back(c);
  }
  return out;
}

// Lines as one block, folded, with no line end after its last
std::string block_of(const std::vector<std::string> &lines) {
  std::string out;
  for (const std::string &line : lines)
    append_line(out, line);
  out.resize(out.size() - 2);
  return out;
}

std::string digest(const std::string &text) {
  return sha256_hex(reinterpret_cast<const uint8_t *>(text.data()),
                    text.size());
}

// The uid of an invitation's event: only the same sender, naming the same
// organizer and event, gets to it
std::string invitation_uid(const std::string &sender,
                           const ingest::Invitation &invitation) {
  return "invitation-" +
         digest(sender + "\n" + invitation.organizer + "\n" + invitation.uid);
}

// The zones of an invitation, or nullopt when they cannot be read
std::optional<std::vector<TimeZone>> invitation_zones(sqlite3 *file,
                                                      const std::string &uid) {
  db::Stmt select(file, "SELECT tzid, block FROM invitation_zones "
                        "WHERE uid = ? ORDER BY tzid");
  if (!select) return std::nullopt;
  select.text(1, uid);
  std::vector<TimeZone> out;
  while (select.row())
    out.push_back({select.column_text(0), select.column_text(1)});
  if (select.failed()) return std::nullopt;
  return out;
}

void replace_first(std::string &text, const std::string &from,
                   const std::string &to) {
  const size_t at = text.find(from);
  if (at != std::string::npos) text.replace(at, from.size(), to);
}

bool remove_invitation_event(sqlite3 *file, const std::string &uid) {
  db::Stmt zones(file, "DELETE FROM invitation_zones WHERE uid = ?");
  db::Stmt event(file, "DELETE FROM events WHERE uid = ?");
  return zones && event && zones.text(1, uid).done() &&
         event.text(1, uid).done();
}

// Whether one more invitation fits. At the cap, an unanswered one that is
// over makes room.
std::optional<bool> invitation_fits(sqlite3 *file, int64_t now_seconds) {
  db::Stmt events(file, "SELECT count(*) FROM events");
  db::Stmt unanswered(file, "SELECT count(*) FROM invitations WHERE state = 0");
  db::Stmt over(file, "SELECT i.uid FROM invitations i JOIN events e "
                      "ON e.uid = i.uid WHERE i.state = 0 AND e.ends < ? "
                      "ORDER BY e.ends LIMIT 1");
  db::Stmt remove(file, "DELETE FROM invitations WHERE uid = ?");
  if (!events || !unanswered || !over || !remove || !events.row() ||
      !unanswered.row())
    return std::nullopt;
  if (events.column_integer(0) >= k_max_events) return false;
  if (unanswered.column_integer(0) < k_max_unanswered) return true;
  if (!over.integer(1, now_seconds).row()) {
    if (over.failed()) return std::nullopt;
    return false;
  }
  const std::string uid = over.column_text(0);
  over.reset();
  if (!remove_invitation_event(file, uid) || !remove.text(1, uid).done())
    return std::nullopt;
  return true;
}

} // namespace

std::optional<EventPage> list_events(const Mailbox &box, int64_t from,
                                     int64_t to, std::optional<int64_t> cursor,
                                     int64_t limit, size_t max_bytes) {
  db::Stmt select(box.file,
                  "SELECT id, e.uid, vevent, starts, ends, modified_ns, "
                  "i.sender, i.state "
                  // The half-open window [from, to): an event that ends at
                  // `from` is over, and one with no length is in it when it
                  // starts there
                  "FROM events e LEFT JOIN invitations i ON i.uid = e.uid "
                  "WHERE ends >= ?1 "
                  "AND (ends > ?1 OR ends = starts) AND starts < ?2 "
                  "AND id > ?3 ORDER BY id LIMIT ?4");
  if (!select) return std::nullopt;
  select.integer(1, from).integer(2, to).integer(3, cursor.value_or(0));
  select.integer(4, limit + 1);
  EventPage page;
  size_t bytes = 0;
  while (select.row()) {
    Event e;
    e.row = select.column_integer(0);
    e.uid = select.column_text(1);
    e.vevent = select.column_text(2);
    e.starts = select.column_integer(3);
    e.ends = select.column_integer(4);
    e.modified_ns = select.column_integer(5);
    size_t size = e.vevent.size();
    if (!select.column_is_null(6)) {
      std::optional<std::vector<TimeZone>> zones =
          invitation_zones(box.file, e.uid);
      if (!zones) return std::nullopt;
      for (const TimeZone &z : *zones)
        size += z.block.size();
      e.invitation = InvitationInfo{select.column_text(6),
                                    select.column_integer(7) == Accepted,
                                    std::move(*zones)};
    }
    // One more than fits says there is more: the page ends before it
    if (static_cast<int64_t>(page.items.size()) == limit ||
        (!page.items.empty() && bytes + size > max_bytes)) {
      page.cursor = page.items.back().row;
      break;
    }
    bytes += size;
    page.items.push_back(std::move(e));
  }
  if (select.failed()) return std::nullopt;
  return page;
}

std::optional<std::string> put_event(const Mailbox &box, const Event &event,
                                     const std::vector<TimeZone> &zones) {
  std::string why = invalid_event(event);
  if (why.empty()) why = invalid_zones(zones);
  if (!why.empty()) return why;

  MailboxWrite write(box);
  if (!write) return std::nullopt;
  db::Stmt invited(box.file, "SELECT 1 FROM invitations WHERE uid = ?");
  if (!invited) return std::nullopt;
  if (invited.text(1, event.uid).row())
    return "the event is an invitation, which only its sender changes";
  if (invited.failed()) return std::nullopt;
  db::Stmt known(box.file, "SELECT id FROM events WHERE uid = ?");
  if (!known) return std::nullopt;
  if (!known.text(1, event.uid).row()) {
    if (known.failed()) return std::nullopt;
    db::Stmt count(box.file, "SELECT count(*) FROM events");
    if (!count || !count.row()) return std::nullopt;
    if (count.column_integer(0) >= k_max_events)
      return "the calendar is full: it holds " + std::to_string(k_max_events) +
             " events";
  }
  db::Stmt upsert(box.file,
                  "INSERT INTO events(uid, vevent, starts, ends, modified_ns) "
                  "VALUES(?1, ?2, ?3, ?4, ?5) ON CONFLICT(uid) DO UPDATE SET "
                  "vevent = ?2, starts = ?3, ends = ?4, modified_ns = ?5 "
                  "RETURNING id");
  if (!upsert || !upsert.text(1, event.uid)
                      .text(2, event.vevent)
                      .integer(3, event.starts)
                      .integer(4, event.ends)
                      .integer(5, event.modified_ns)
                      .row())
    return std::nullopt;
  const int64_t id = upsert.column_integer(0);
  if (!upsert.done()) return std::nullopt;

  // The event names these zones now, and only these
  db::Stmt forget(box.file, "DELETE FROM event_zones WHERE event_id = ?");
  // A zone already stored keeps its block: other events read their times in
  // it, and a block sent with this one, from a newer zone list perhaps,
  // would move them
  db::Stmt zone(box.file,
                "INSERT OR IGNORE INTO zones(tzid, block) VALUES(?1, ?2)");
  db::Stmt name(box.file, "INSERT OR IGNORE INTO event_zones(event_id, tzid) "
                          "VALUES(?, ?)");
  if (!forget || !zone || !name || !forget.integer(1, id).done())
    return std::nullopt;
  for (const TimeZone &z : zones) {
    zone.reset();
    name.reset();
    if (!zone.text(1, z.tzid).text(2, z.block).done() ||
        !name.integer(1, id).text(2, z.tzid).done())
      return std::nullopt;
  }
  if (!drop_unused_zones(box.file)) return std::nullopt;
  if (!zones.empty()) {
    db::Stmt count(box.file, "SELECT count(*) FROM zones");
    if (!count || !count.row()) return std::nullopt;
    if (count.column_integer(0) > k_max_zones)
      return "the calendar names too many time zones";
  }
  if (!write.commit()) return std::nullopt;
  return "";
}

std::optional<bool> delete_event(const Mailbox &box, const std::string &uid) {
  MailboxWrite write(box);
  db::Stmt names(box.file, "DELETE FROM event_zones WHERE event_id IN "
                           "(SELECT id FROM events WHERE uid = ?)");
  db::Stmt invited(box.file, "UPDATE invitations SET state = 2 WHERE uid = ?");
  db::Stmt zones(box.file, "DELETE FROM invitation_zones WHERE uid = ?");
  db::Stmt remove(box.file, "DELETE FROM events WHERE uid = ?");
  if (!write || !names || !invited || !zones || !remove ||
      !names.text(1, uid).done() || !invited.text(1, uid).done() ||
      !zones.text(1, uid).done() || !remove.text(1, uid).done())
    return std::nullopt;
  if (db::changes(box.file) == 0) return false; // rolled back: nothing changed
  if (!drop_unused_zones(box.file) || !write.commit()) return std::nullopt;
  return true;
}

std::optional<bool> accept_invitation(const Mailbox &box,
                                      const std::string &uid) {
  MailboxWrite write(box);
  db::Stmt accept(box.file, "UPDATE invitations SET state = 1 "
                            "WHERE uid = ? AND state = 0");
  if (!write || !accept || !accept.text(1, uid).done()) return std::nullopt;
  if (db::changes(box.file) == 0) return false; // rolled back: nothing changed
  if (!write.commit()) return std::nullopt;
  return true;
}

Applied apply_invitation(sqlite3 *file, int64_t message_uid,
                         const std::string &sender,
                         const ingest::Invitation &invitation, int64_t now_ns,
                         bool by_member) {
  const std::string from = ingest::lower_ascii(sender);
  const std::string uid = invitation_uid(from, invitation);
  std::optional<int64_t> state;
  bool older = false;
  bool newer = true;
  {
    db::Stmt known(file, "SELECT sequence, stamp, state FROM invitations "
                         "WHERE uid = ?");
    if (!known) return Applied::Failed;
    if (known.text(1, uid).row()) {
      const auto stored =
          std::make_pair(known.column_integer(0), known.column_integer(1));
      const auto got = std::make_pair(invitation.sequence, invitation.stamp);
      older = got < stored;
      newer = got > stored;
      state = known.column_integer(2);
    } else if (known.failed()) {
      return Applied::Failed;
    }
  }
  const auto remember = [&] {
    db::Stmt brought(file, "UPDATE messages SET invite = ? WHERE uid = ?");
    return brought && brought.text(1, uid).integer(2, message_uid).done();
  };
  const bool live = state && *state != Deleted;

  if (invitation.cancel) {
    if (!live) return Applied::Refused;
    if (older) return Applied::Unchanged;
    db::Stmt read(file, "SELECT vevent FROM events WHERE uid = ?");
    db::Stmt change(file, "UPDATE events SET vevent = ?, modified_ns = ? "
                          "WHERE uid = ?");
    db::Stmt number(file, "UPDATE invitations SET sequence = ?, stamp = ? "
                          "WHERE uid = ?");
    if (!read || !change || !number) return Applied::Failed;
    if (!read.text(1, uid).row()) {
      return read.failed() ? Applied::Failed : Applied::Refused;
    }
    std::string vevent = read.column_text(0);
    read.reset();
    replace_first(vevent, std::string(k_confirmed), std::string(k_cancelled));
    if (!change.text(1, vevent).integer(2, now_ns).text(3, uid).done() ||
        !number.integer(1, invitation.sequence)
             .integer(2, invitation.stamp)
             .text(3, uid)
             .done() ||
        !remember())
      return Applied::Failed;
    return Applied::Changed;
  }

  if (live && !newer) {
    return remember() ? Applied::Unchanged : Applied::Failed;
  }
  if (state && !live && !by_member) return Applied::Unchanged;

  Event event;
  event.uid = uid;
  event.starts = invitation.starts;
  event.ends = invitation.ends;
  std::vector<std::string> lines = {"BEGIN:VEVENT", "UID:" + uid};
  lines.insert(lines.end(), invitation.lines.begin(), invitation.lines.end());
  lines.emplace_back("STATUS:CONFIRMED");
  lines.emplace_back("END:VEVENT");
  event.vevent = block_of(lines);
  std::vector<TimeZone> zones;
  for (const ingest::InvitationZone &z : invitation.zones)
    zones.push_back({z.tzid, block_of(z.lines)});
  if (!invalid_event(event).empty() || !invalid_zones(zones).empty())
    return Applied::Refused;
  if (!live) {
    const std::optional<bool> fits =
        invitation_fits(file, now_ns / 1'000'000'000);
    if (!fits) return Applied::Failed;
    if (!*fits) return Applied::Refused;
  }

  db::Stmt put(file,
               "INSERT INTO events(uid, vevent, starts, ends, modified_ns) "
               "VALUES(?1, ?2, ?3, ?4, ?5) ON CONFLICT(uid) DO UPDATE SET "
               "vevent = ?2, starts = ?3, ends = ?4, modified_ns = ?5");
  // A deleted one a member adds again is not answered yet
  db::Stmt row(file,
               "INSERT INTO invitations(uid, sender, organizer, source_uid, "
               "sequence, stamp, state) VALUES(?1, ?2, ?3, ?4, ?5, ?6, 0) "
               "ON CONFLICT(uid) DO UPDATE SET sequence = ?5, stamp = ?6, "
               "state = iif(state = 2, 0, state)");
  db::Stmt forget(file, "DELETE FROM invitation_zones WHERE uid = ?");
  db::Stmt zone(file, "INSERT INTO invitation_zones(uid, tzid, block) "
                      "VALUES(?, ?, ?)");
  if (!put || !row || !forget || !zone ||
      !put.text(1, uid)
           .text(2, event.vevent)
           .integer(3, event.starts)
           .integer(4, event.ends)
           .integer(5, now_ns)
           .done() ||
      !row.text(1, uid)
           .text(2, from)
           .text(3, invitation.organizer)
           .text(4, invitation.uid)
           .integer(5, invitation.sequence)
           .integer(6, invitation.stamp)
           .done() ||
      !forget.text(1, uid).done())
    return Applied::Failed;
  for (const TimeZone &z : zones) {
    zone.reset();
    if (!zone.text(1, uid).text(2, z.tzid).text(3, z.block).done())
      return Applied::Failed;
  }
  return remember() ? Applied::Changed : Applied::Failed;
}

bool drop_unanswered(sqlite3 *file, int64_t message_uid) {
  std::string uid;
  {
    db::Stmt find(file, "SELECT i.uid FROM messages m JOIN invitations i "
                        "ON i.uid = m.invite WHERE m.uid = ? AND i.state = 0");
    if (!find) return false;
    if (!find.integer(1, message_uid).row()) return !find.failed();
    uid = find.column_text(0);
  }
  db::Stmt row(file, "DELETE FROM invitations WHERE uid = ?");
  return row && remove_invitation_event(file, uid) && row.text(1, uid).done();
}

std::optional<std::string> feed_token(int64_t mailbox) {
  db::Stmt select(db::control(),
                  "SELECT token FROM feeds WHERE mailbox_id = ?");
  if (!select) return std::nullopt;
  if (select.integer(1, mailbox).row()) return select.column_text(0);
  if (select.failed()) return std::nullopt;
  return "";
}

bool set_feed_token(int64_t mailbox, const std::string &token) {
  db::Transaction write(db::control());
  db::Stmt add(db::control(),
               "INSERT INTO feeds(mailbox_id, token) VALUES(?, ?)");
  return write && add && stop_feed(mailbox) &&
         (token.empty() || add.integer(1, mailbox).text(2, token).done()) &&
         write.commit();
}

Lookup feed_mailbox(const std::string &token, int64_t &id, std::string &local) {
  db::Stmt select(db::control(),
                  "SELECT m.id, m.local FROM feeds f JOIN mailboxes m "
                  "ON m.id = f.mailbox_id WHERE f.token = ? AND "
                  "m.vacant = 0 AND m.disabled = 0 AND m.purging = 0");
  if (!select) return Lookup::Failed;
  if (!select.text(1, token).row())
    return select.failed() ? Lookup::Failed : Lookup::Missing;
  id = select.column_integer(0);
  local = select.column_text(1);
  return Lookup::Found;
}

std::optional<std::string> feed(sqlite3 *file, const std::string &name,
                                int64_t now_seconds) {
  std::string out;
  append_line(out, "BEGIN:VCALENDAR");
  append_line(out, "VERSION:2.0");
  append_line(out, "PRODID:-//email-canister//calendar//EN");
  append_line(out, "CALSCALE:GREGORIAN");
  append_line(out, "X-WR-CALNAME:" + text_value(name));
  append_line(out, "NAME:" + text_value(name));
  // Asks the apps that honour it to look again every hour
  append_line(out, "REFRESH-INTERVAL;VALUE=DURATION:PT1H");
  append_line(out, "X-PUBLISHED-TTL:PT1H");
  std::map<std::string, std::string> served; // the zones' blocks, by name
  {
    db::Stmt zones(file, "SELECT tzid, block FROM zones ORDER BY tzid");
    if (!zones) return std::nullopt;
    while (zones.row()) {
      out.append(zones.column_text(1));
      out.append("\r\n");
      served[zones.column_text(0)] = zones.column_text(1);
    }
    if (zones.failed()) return std::nullopt;
  }
  const std::string_view end = "END:VCALENDAR\r\n";
  // Only the ids are sorted; each block is read once, until the file is full
  db::Stmt events(file, "SELECT e.id, i.uid FROM events e LEFT JOIN "
                        "invitations i ON i.uid = e.uid WHERE e.ends >= ? "
                        "AND (i.uid IS NULL OR i.state = 1) "
                        "ORDER BY e.starts DESC, e.id DESC");
  db::Stmt block(file, "SELECT vevent FROM events WHERE id = ?");
  if (!events || !block) return std::nullopt;
  events.integer(1, now_seconds - k_feed_past_seconds);
  while (events.row()) {
    block.reset();
    if (!block.integer(1, events.column_integer(0)).row()) return std::nullopt;
    std::string text = block.column_text(0);
    // An invitation's zones come right before the first event in them, under
    // a name of their own when another zone in the file has theirs
    std::string before;
    std::vector<TimeZone> added;
    bool readable = true;
    if (!events.column_is_null(1)) {
      const std::optional<std::vector<TimeZone>> zones =
          invitation_zones(file, events.column_text(1));
      if (!zones) return std::nullopt;
      for (TimeZone zone : *zones) {
        std::string name = zone.tzid;
        const auto taken = served.find(name);
        if (taken != served.end() && taken->second != zone.block) {
          name += "-" + digest(zone.block).substr(0, 8);
          for (const char *property : {"\r\nDTSTART", "\r\nDTEND"})
            replace_first(text, property + (";TZID=" + zone.tzid + ":"),
                          property + (";TZID=" + name + ":"));
          replace_first(zone.block, "\r\nTZID:" + zone.tzid + "\r\n",
                        "\r\nTZID:" + name + "\r\n");
        }
        const auto same = served.find(name);
        if (same != served.end() && same->second == zone.block) continue;
        // A zone made up to have that very name
        if (same != served.end()) readable = false;
        before += zone.block + "\r\n";
        added.push_back({name, zone.block});
      }
    }
    if (!readable) continue;
    if (out.size() + before.size() + text.size() + 2 + end.size() >
        k_max_feed_bytes)
      break;
    for (TimeZone &zone : added)
      served[zone.tzid] = std::move(zone.block);
    out.append(before);
    out.append(text);
    out.append("\r\n");
  }
  if (events.failed()) return std::nullopt;
  out.append(end);
  return out;
}

} // namespace store
