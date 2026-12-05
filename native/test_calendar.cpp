// The calendar's iCalendar rules that need no mailbox (docs/protocols.md):
// folding at 75 octets and unfolding (RFC 5545 3.1), fuzzed with a fixed
// seed, and which of RFC 5545's own recurrence examples (3.8.5.3) an
// invitation keeps

#include <algorithm>
#include <cstdint>
#include <functional>
#include <random>
#include <set>
#include <string>
#include <string_view>
#include <vector>

#include "calendar_store.h"
#include "invitation.h"
#include "support.h"

using namespace native;

namespace {

const uint32_t k_seed = 5545; // the same cases on every run
const int k_rounds = 2000;

// Characters of one to four bytes, and the ones a content line treats apart
const std::vector<std::string> k_characters = {
    "a",
    "Z",
    "7",
    " ",
    ":",
    ";",
    ",",
    "\"",
    "=",
    "\xc3\xa9",         // é
    "\xd0\x96",         // Ж
    "\xe2\x82\xac",     // €
    "\xe6\x97\xa5",     // 日
    "\xf0\x9f\x98\x80", // 😀
    "\xf0\x9d\x84\x9e", // 𝄞
};

std::string utf8_text(std::mt19937 &random, size_t max_characters) {
  std::uniform_int_distribution<size_t> length(1, max_characters);
  std::uniform_int_distribution<size_t> pick(0, k_characters.size() - 1);
  std::string out;
  for (size_t n = length(random); n > 0; --n)
    out += k_characters[pick(random)];
  return out;
}

// Bytes that are no UTF-8: lead and continuation bytes in any order
std::string other_bytes(std::mt19937 &random) {
  std::uniform_int_distribution<size_t> length(1, 400);
  std::uniform_int_distribution<int> byte(0x80, 0xff);
  std::string out;
  for (size_t n = length(random); n > 0; --n)
    out.push_back(static_cast<char>(byte(random)));
  return out;
}

bool starts_character(char c) {
  return (static_cast<unsigned char>(c) & 0xC0) != 0x80;
}

// store::append_line folds `line` as RFC 5545 3.1 asks: lines of at most 75
// octets, each continuation after one space, none inside a character when
// the line is UTF-8, and unfolding gives the line back
void check_folded(const std::string &test, const std::string &line, bool utf8) {
  std::string out;
  store::append_line(out, line);
  std::string back;
  size_t start = 0;
  while (start < out.size()) {
    const size_t end = out.find("\r\n", start);
    check(test, end != std::string::npos, "no CRLF after the last line");
    std::string_view physical(out.data() + start, end - start);
    check(test, physical.size() <= 75,
          "a line of " + std::to_string(physical.size()) + " octets");
    if (start > 0) {
      check(test, physical.size() > 1 && physical[0] == ' ',
            "a continuation without its space, or empty");
      physical.remove_prefix(1);
      check(test, !utf8 || starts_character(physical[0]),
            "a fold inside a character");
    }
    back.append(physical);
    start = end + 2;
  }
  check(test, back == line, "unfolding does not give the line back");
}

const std::string k_sender = "org@sender.example";
const std::string k_domain = "sender.example";
// The messages here are not DKIM signed
const std::function<bool(const ingest::Reply &)> k_unsigned =
    [](const ingest::Reply &) { return false; };

const std::vector<std::string> k_zone = {
    "BEGIN:VTIMEZONE",
    "TZID:America/New_York",
    "BEGIN:DAYLIGHT",
    "DTSTART:19700308T020000",
    "TZOFFSETFROM:-0500",
    "TZOFFSETTO:-0400",
    "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU",
    "END:DAYLIGHT",
    "BEGIN:STANDARD",
    "DTSTART:19701101T020000",
    "TZOFFSETFROM:-0400",
    "TZOFFSETTO:-0500",
    "RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU",
    "END:STANDARD",
    "END:VTIMEZONE",
};

// A REQUEST whose event has `lines` after its UID, DTSTAMP and ORGANIZER, in
// the zone above, with each line ended by `eol`
std::string request(const std::vector<std::string> &lines,
                    const std::string &eol = "\r\n") {
  std::vector<std::string> all = {"BEGIN:VCALENDAR", "PRODID:-//Test//EN",
                                  "VERSION:2.0", "METHOD:REQUEST"};
  all.insert(all.end(), k_zone.begin(), k_zone.end());
  all.insert(all.end(),
             {"BEGIN:VEVENT", "UID:fuzz@sender.example",
              "DTSTAMP:20270101T000000Z", "ORGANIZER:mailto:" + k_sender});
  all.insert(all.end(), lines.begin(), lines.end());
  all.insert(all.end(), {"END:VEVENT", "END:VCALENDAR"});
  std::string out;
  for (const std::string &line : all)
    out += line + eol;
  return out;
}

const std::vector<std::string> k_times = {"DTSTART:20270102T100000Z",
                                          "DTEND:20270102T110000Z"};

// The invitation's line that starts with `name`, or ""
std::string line_of(const ingest::CalendarPart &part, const std::string &name) {
  if (!part.invitation) return "";
  for (const std::string &line : part.invitation->lines) {
    if (line.compare(0, name.size(), name) == 0) return line;
  }
  return "";
}

// The line with a fold at each of `cuts`, byte offsets inside it, which may
// fall inside a character, as RFC 5545 3.1 lets a writer do; `eol` and a
// space or a tab make each fold
std::string folded_at(const std::string &line, std::vector<size_t> cuts,
                      const std::string &eol, std::mt19937 &random) {
  std::sort(cuts.begin(), cuts.end());
  cuts.erase(std::unique(cuts.begin(), cuts.end()), cuts.end());
  std::string out;
  size_t taken = 0;
  for (size_t cut : cuts) {
    out += line.substr(taken, cut - taken) + eol +
           (std::uniform_int_distribution<int>(0, 1)(random) ? " " : "\t");
    taken = cut;
  }
  return out + line.substr(taken);
}

// The parts of a rule, each NAME=value, with INTERVAL=1 left out
std::set<std::string> parts_of(const std::string &rule) {
  std::set<std::string> out;
  size_t start = 0;
  while (start <= rule.size()) {
    const size_t end = std::min(rule.find(';', start), rule.size());
    const std::string part = rule.substr(start, end - start);
    if (part != "INTERVAL=1") out.insert(part);
    start = end + 1;
  }
  return out;
}

struct Rule {
  const char *example; // RFC 5545 3.8.5.3, in the order it lists them
  const char *start;   // the date of its DTSTART, at 09:00 in New York
  const char *rule;
  bool kept; // or the invitation is refused (docs/protocols.md, D1)
};

const Rule k_rules[] = {
    {"daily, 10 times", "19970902", "FREQ=DAILY;COUNT=10", true},
    {"daily until a date", "19970902", "FREQ=DAILY;UNTIL=19971224T000000Z",
     true},
    {"every other day", "19970902", "FREQ=DAILY;INTERVAL=2", true},
    {"every 10 days, 5 times", "19970902", "FREQ=DAILY;INTERVAL=10;COUNT=5",
     true},
    {"each day in January, yearly", "19980101",
     "FREQ=YEARLY;UNTIL=20000131T140000Z;BYMONTH=1;BYDAY=SU,MO,TU,WE,TH,FR,SA",
     true},
    {"each day in January, daily", "19980101",
     "FREQ=DAILY;UNTIL=20000131T140000Z;BYMONTH=1", false},
    {"weekly, 10 times", "19970902", "FREQ=WEEKLY;COUNT=10", true},
    {"weekly until a date", "19970902", "FREQ=WEEKLY;UNTIL=19971224T000000Z",
     true},
    {"every other week", "19970902", "FREQ=WEEKLY;INTERVAL=2;WKST=SU", true},
    {"Tuesday and Thursday until a date", "19970902",
     "FREQ=WEEKLY;UNTIL=19971007T000000Z;WKST=SU;BYDAY=TU,TH", true},
    {"Tuesday and Thursday, 10 times", "19970902",
     "FREQ=WEEKLY;COUNT=10;WKST=SU;BYDAY=TU,TH", true},
    {"every other week, three days", "19970901",
     "FREQ=WEEKLY;INTERVAL=2;UNTIL=19971224T000000Z;WKST=SU;BYDAY=MO,WE,FR",
     true},
    {"every other week, two days, 8 times", "19970902",
     "FREQ=WEEKLY;INTERVAL=2;COUNT=8;WKST=SU;BYDAY=TU,TH", true},
    {"first Friday, 10 times", "19970905", "FREQ=MONTHLY;COUNT=10;BYDAY=1FR",
     true},
    {"first Friday until a date", "19970905",
     "FREQ=MONTHLY;UNTIL=19971224T000000Z;BYDAY=1FR", true},
    {"first and last Sunday", "19970907",
     "FREQ=MONTHLY;INTERVAL=2;COUNT=10;BYDAY=1SU,-1SU", true},
    {"second to last Monday", "19970922", "FREQ=MONTHLY;COUNT=6;BYDAY=-2MO",
     true},
    {"third to last day", "19970928", "FREQ=MONTHLY;BYMONTHDAY=-3", false},
    {"2nd and 15th", "19970902", "FREQ=MONTHLY;COUNT=10;BYMONTHDAY=2,15",
     false},
    {"first and last day", "19970930", "FREQ=MONTHLY;COUNT=10;BYMONTHDAY=1,-1",
     false},
    {"every 18 months, six days", "19970910",
     "FREQ=MONTHLY;INTERVAL=18;COUNT=10;BYMONTHDAY=10,11,12,13,14,15", false},
    {"Tuesdays, every other month", "19970902",
     "FREQ=MONTHLY;INTERVAL=2;BYDAY=TU", true},
    {"June and July", "19970610", "FREQ=YEARLY;COUNT=10;BYMONTH=6,7", false},
    {"three months, every other year", "19970310",
     "FREQ=YEARLY;INTERVAL=2;COUNT=10;BYMONTH=1,2,3", false},
    {"days of the year", "19970101",
     "FREQ=YEARLY;INTERVAL=3;COUNT=10;BYYEARDAY=1,100,200", false},
    {"20th Monday of the year", "19970519", "FREQ=YEARLY;BYDAY=20MO", false},
    {"Monday of week 20", "19970512", "FREQ=YEARLY;BYWEEKNO=20;BYDAY=MO",
     false},
    {"Thursdays in March", "19970313", "FREQ=YEARLY;BYMONTH=3;BYDAY=TH", true},
    {"Thursdays in summer", "19970605", "FREQ=YEARLY;BYDAY=TH;BYMONTH=6,7,8",
     false},
    {"Friday the 13th", "19970902", "FREQ=MONTHLY;BYDAY=FR;BYMONTHDAY=13",
     false},
    {"Saturday after the first Sunday", "19970913",
     "FREQ=MONTHLY;BYDAY=SA;BYMONTHDAY=7,8,9,10,11,12,13", false},
    {"election day", "19961105",
     "FREQ=YEARLY;INTERVAL=4;BYMONTH=11;BYDAY=TU;BYMONTHDAY=2,3,4,5,6,7,8",
     false},
    {"third of three weekdays", "19970904",
     "FREQ=MONTHLY;COUNT=3;BYDAY=TU,WE,TH;BYSETPOS=3", true},
    {"second to last weekday", "19970929",
     "FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-2", true},
    {"every 3 hours", "19970902",
     "FREQ=HOURLY;INTERVAL=3;UNTIL=19970902T170000Z", false},
    {"every 15 minutes", "19970902", "FREQ=MINUTELY;INTERVAL=15;COUNT=6",
     false},
    {"every hour and a half", "19970902", "FREQ=MINUTELY;INTERVAL=90;COUNT=4",
     false},
    {"every 20 minutes, by hour", "19970902",
     "FREQ=DAILY;BYHOUR=9,10,11,12,13,14,15,16;BYMINUTE=0,20,40", false},
    {"every 20 minutes, minutely", "19970902",
     "FREQ=MINUTELY;INTERVAL=20;BYHOUR=9,10,11,12,13,14,15,16", false},
    {"week starts on Monday", "19970805",
     "FREQ=WEEKLY;INTERVAL=2;COUNT=4;BYDAY=TU,SU;WKST=MO", true},
    {"week starts on Sunday", "19970805",
     "FREQ=WEEKLY;INTERVAL=2;COUNT=4;BYDAY=TU,SU;WKST=SU", true},
    {"an invalid date is skipped", "20070115",
     "FREQ=MONTHLY;BYMONTHDAY=15,30;COUNT=5", false},
    // RFC 5546 4.4.7 writes FREQ last
    {"FREQ after the other parts", "19970902", "WKST=SU;BYDAY=TU;FREQ=WEEKLY",
     true},
};

} // namespace

void test_calendar(MockIC &) {
  std::mt19937 random(k_seed);

  for (int round = 0; round < k_rounds; ++round) {
    const std::string test =
        "append_line folds at 75 octets, round " + std::to_string(round);
    check_folded(test, utf8_text(random, 200), true);
    check_folded(test + ", no UTF-8", other_bytes(random), false);
  }
  check_folded("append_line keeps an empty line", "", true);
  check_folded("append_line keeps a line of 75 octets", std::string(75, 'x'),
               true);
  check_folded("append_line folds a line of 76 octets", std::string(76, 'x'),
               true);

  // An invitation's SUMMARY folded anywhere, also inside a character, with a
  // space or a tab, after CRLF or LF, is read whole; and so is one that
  // append_line folded
  for (int round = 0; round < k_rounds / 4; ++round) {
    const std::string test =
        "a folded SUMMARY is unfolded, round " + std::to_string(round);
    const std::string summary = "SUMMARY:" + utf8_text(random, 120);
    std::uniform_int_distribution<size_t> at(1, summary.size() - 1);
    std::vector<size_t> cuts(std::uniform_int_distribution<int>(0, 6)(random));
    for (size_t &cut : cuts)
      cut = at(random);
    const std::string eol =
        std::uniform_int_distribution<int>(0, 1)(random) ? "\r\n" : "\n";
    std::vector<std::string> lines = k_times;
    lines.push_back(folded_at(summary, cuts, eol, random));
    expect_equal(test,
                 line_of(ingest::read_calendar(request(lines, eol), k_sender,
                                               k_domain, k_unsigned),
                         "SUMMARY:"),
                 summary);

    std::string ours;
    store::append_line(ours, summary);
    ours.resize(ours.size() - 2);
    lines.back() = ours;
    expect_equal(test + ", as append_line folds it",
                 line_of(ingest::read_calendar(request(lines), k_sender,
                                               k_domain, k_unsigned),
                         "SUMMARY:"),
                 summary);
  }

  // RFC 5545 3.1: a fold's one space or tab goes, and only that one
  expect_equal(
      "unfolding takes one space or tab away",
      line_of(ingest::read_calendar(
                  request({k_times[0], k_times[1],
                           "DESCRIPTION:A fo\r\n lded\r\n  line\r\n\t\tend"}),
                  k_sender, k_domain, k_unsigned),
              "DESCRIPTION:"),
      "DESCRIPTION:A folded line\tend");

  // RFC 5545 3.3.11: a TEXT value keeps its escapes, a colon unescaped
  expect_equal(
      "a TEXT value keeps its escapes",
      line_of(ingest::read_calendar(
                  request({k_times[0], k_times[1],
                           "SUMMARY:Room 3\\, floor 2\\; at 10:00\\n"
                           "bring a pen \\\\ paper"}),
                  k_sender, k_domain, k_unsigned),
              "SUMMARY:"),
      "SUMMARY:Room 3\\, floor 2\\; at 10:00\\nbring a pen \\\\ paper");

  // RFC 5545 3.8.5.3, its recurrence examples: those that always reach a
  // next date are kept as they are; the others refuse the invitation
  for (const Rule &rule : k_rules) {
    const std::string test =
        std::string("RFC 5545 3.8.5.3, ") + rule.example + ": " + rule.rule;
    const std::string start = std::string(rule.start) + "T090000";
    const ingest::CalendarPart part = ingest::read_calendar(
        request({"DTSTART;TZID=America/New_York:" + start,
                 "DTEND;TZID=America/New_York:" + std::string(rule.start) +
                     "T100000",
                 std::string("RRULE:") + rule.rule}),
        k_sender, k_domain, k_unsigned);
    check(test, part.invitation.has_value() == rule.kept,
          rule.kept ? "refused" : "kept");
    if (!rule.kept) continue;
    const std::string kept = line_of(part, "RRULE:");
    check(test, parts_of(kept.substr(6)) == parts_of(rule.rule),
          "kept as " + kept);
    check(test, kept.compare(0, 11, "RRULE:FREQ=") == 0,
          "FREQ is not first: " + kept);
  }
}
