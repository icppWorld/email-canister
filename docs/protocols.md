# Protocol map

Which protocols govern the mail and the calendar, which sections the canister and the webmail implement, where, which test covers each, and where the code knowingly differs from the text.

This round maps the calendar: iCalendar (RFC 5545), iTIP (RFC 5546) and iMIP (RFC 6047). The message-format and transport rows at the end are listed without detail; a later round maps them.

Test names are under `test/canister/` unless a path says otherwise. In the code, each function that implements a protocol rule cites its RFC section in a comment.

## The RFCs

| RFC  | Protocol                               | Status                           | Where                                                                               | Deviations     |
|------|----------------------------------------|----------------------------------|-------------------------------------------------------------------------------------|----------------|
| 5545 | iCalendar                              | Implemented, a subset            | `src/store/calendar_store.cpp`, `src/ingest/invitation.cpp`, `webmail/src/ical.ts`  | D1–D6, D26–D28 |
| 5546 | iTIP: scheduling methods               | REQUEST, REPLY, CANCEL           | `src/ingest/invitation.cpp`, `src/store/calendar_store.cpp`                         | D7–D18         |
| 6047 | iMIP: iTIP by mail                     | Implemented, without S/MIME      | `src/ingest/mime_extract.c`, `src/store/mail_store.cpp`, `src/api/calendar_api.cpp` | D19–D23        |
| 7986 | New iCalendar properties               | NAME and REFRESH-INTERVAL served | `src/store/calendar_store.cpp` (`feed`)                                             | D24            |
| 7265 | jCal: iCalendar as JSON                | Inside the webmail only          | `webmail/src/ical.ts`, through ical.js                                              | none           |
| 6868 | Parameter value encoding (`^n`, `^'`)  | Not implemented                  | none                                                                                | D25            |
| 4791 | CalDAV                                 | Not applicable                   | the feed is a plain `.ics` file at a secret address                                 | none           |
| 6638 | CalDAV scheduling                      | Not applicable                   | scheduling goes by mail (iMIP), not CalDAV                                          | none           |
| 5322 | Internet message format                | Not yet mapped                   | the MIME round                                                                      |                |
| 2045 | MIME: message bodies                   | Not yet mapped                   | the MIME round                                                                      |                |
| 2046 | MIME: media types                      | Not yet mapped                   | the MIME round                                                                      |                |
| 2047 | MIME: encoded words in headers         | Not yet mapped                   | the MIME round                                                                      |                |
| 2048 | MIME: registration procedures          | Not yet mapped                   | the MIME round                                                                      |                |
| 2049 | MIME: conformance                      | Not yet mapped                   | the MIME round                                                                      |                |
| 2231 | MIME parameter values: charset, splits | Not yet mapped                   | the MIME round                                                                      |                |
| 2183 | Content-Disposition                    | Not yet mapped                   | the MIME round                                                                      |                |
| 2387 | multipart/related                      | Not yet mapped                   | the MIME round                                                                      |                |
| 2392 | cid: and mid: URLs                     | Not yet mapped                   | the MIME round                                                                      |                |
| 3676 | format=flowed                          | Not yet mapped                   | the MIME round                                                                      |                |
| 6530 | Internationalized email: overview      | Not yet mapped                   | the MIME round                                                                      |                |
| 6531 | SMTPUTF8                               | Not yet mapped                   | the MIME round                                                                      |                |
| 6532 | Internationalized email headers        | Not yet mapped                   | the MIME round                                                                      |                |
| 3464 | Delivery status notifications          | Not yet mapped                   | the MIME round                                                                      |                |
| 6522 | multipart/report                       | Not yet mapped                   | the MIME round                                                                      |                |
| 8098 | Message disposition notifications      | Not yet mapped                   | the MIME round                                                                      |                |
| 2369 | List-* header fields                   | Not yet mapped                   | the MIME round                                                                      |                |
| 8058 | One-click unsubscribe                  | Not yet mapped                   | the MIME round                                                                      |                |
| 3834 | Automatic responses                    | Not yet mapped                   | the MIME round                                                                      |                |
| 6068 | mailto: URIs                           | Not yet mapped                   | the MIME round                                                                      |                |
| 5321 | SMTP                                   | The gateway's job                | the SMTP gateway and the relay                                                      |                |
| 3463 | Enhanced status codes                  | The gateway's job                | the SMTP gateway and the relay                                                      |                |
| 7208 | SPF                                    | The gateway's job                | the gateway checks it; the canister relies on it (D21)                              |                |
| 6376 | DKIM                                   | The gateway's job                | the gateway                                                                         |                |
| 7489 | DMARC                                  | The gateway's job                | the gateway; not checked for invitations (D21)                                      |                |
| 8601 | Authentication-Results                 | The gateway's job                | the gateway                                                                         |                |
| 8617 | ARC                                    | The gateway's job                | the gateway                                                                         |                |
| 9110 | HTTP semantics                         | Not yet mapped                   | the feed's `http_request` in `src/api/calendar_api.cpp`                             |                |
| 9111 | HTTP caching                           | Not yet mapped                   | the feed's `Cache-Control: no-cache`                                                |                |

## RFC 5545, iCalendar

Three writers and readers share it: the canister reads invitations (`invitation.cpp`), the canister stores and serves blocks (`calendar_store.cpp`), and the webmail writes and reads member events with ical.js (`ical.ts`).

| Section     | Rule                                             | Where                                                     | Covering test                                                                                                      |
|-------------|--------------------------------------------------|-----------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------|
| 3.1         | Content lines end in CRLF                        | `clean_lines`, `lines_of`; `parse` also takes LF          | `test_calendar.py::test__a_block_that_is_not_one_event_is_refused`                                                 |
| 3.1         | Unfolding: CRLF and one space or tab             | `unfolded`; `parse`                                       | `test_calendar.py::test__a_block_that_is_not_one_event_is_refused`                                                 |
| 3.1         | Folding at 75 octets, not inside a character     | `append_line`, `block_of`; ical.js in the webmail         | `test_invitation.py::test__a_line_without_a_character_start_is_folded`, `test__a_long_title_makes_a_short_subject` |
| 3.1, 3.2    | Names and parameters, quoted values              | `parse_line`, `parts_of`                                  | `test_invitation.py::test__only_the_listed_properties_are_kept`                                                    |
| 3.2.12      | PARTSTAT                                         | `with_answers`, `reply_of`; `answerOf` in `ical.ts`       | `test_invitation.py::test__a_guest_s_answer_marks_them_in_the_event`                                               |
| 3.2.19      | TZID names a VTIMEZONE in the same object        | `add_zone`; `zones_to_serve`                              | `test_invitation.py::test__anything_else_is_mail_like_any_other`, `test__zones_of_the_same_name_are_kept_apart`    |
| 3.3.3       | CAL-ADDRESS, as `mailto:`                        | `address_of`; `addressOf` in `ical.ts`                    | `test_invitation.py::test__another_sender_organizer_or_domain_changes_nothing`                                     |
| 3.3.4–3.3.5 | DATE and DATE-TIME: UTC, floating, with TZID     | `parse_time`, `when_of`, `time_line`                      | `test_invitation.py::test__all_day_and_other_spans`                                                                |
| 3.3.6       | DURATION                                         | `parse_duration`                                          | `test_invitation.py::test__all_day_and_other_spans`                                                                |
| 3.3.10      | RECUR: the rules that always reach a next date   | `read_repeat`, `is_weekdays`                              | `test_invitation.py::test__a_repeat_is_kept`, `test__anything_else_is_mail_like_any_other`                         |
| 3.3.11      | TEXT escaping                                    | `text_value`, `plain_text`, `clean_text`                  | `test_invitation.py::test__accepting_sends_the_answer_to_the_organizer`                                            |
| 3.3.14      | UTC-OFFSET; here at most 14 hours (D28)          | `is_offset`                                               | `test_invitation.py::test__anything_else_is_mail_like_any_other`                                                   |
| 3.4         | One VCALENDAR, components nest                   | `parse`, `invalid_block`                                  | `test_calendar.py::test__a_block_that_is_not_one_event_is_refused`                                                 |
| 3.6.1       | VEVENT: UID, DTSTAMP, DTSTART, DTEND or DURATION | `read_times`, `read_event`, `invalid_event`; `buildEvent` | `test_invitation.py::test__all_day_and_other_spans`                                                                |
| 3.6.5       | VTIMEZONE: STANDARD and DAYLIGHT, yearly rules   | `zone_of`, `read_yearly`, `day_in_1970`                   | `test_invitation.py::test__a_time_zone_is_kept_with_its_event`, `test__a_zone_is_written_anew`                     |
| 3.6.6       | VALARM: kept in member events, dropped from mail | `invalid_block`, `read_event`                             | `test_calendar.py::test__an_event_may_hold_an_alarm`                                                               |
| 3.7.1–3.7.4 | CALSCALE, METHOD, PRODID, VERSION                | `calendar_head`, `feed`, `read_calendar`                  | `test_calendar.py::test__a_shared_calendar_is_one_icalendar_file`                                                  |
| 3.8.4.4     | RECURRENCE-ID: one date of a repeat              | `read_event`, `add_exceptions`                            | `test_invitation.py::test__a_changed_date_is_an_event_of_its_own`                                                  |
| 3.8.4.7     | UID                                              | `invalid_block`, `read_event`, `invitation_uid`           | `test_calendar.py::test__a_block_that_is_not_one_event_is_refused`                                                 |
| 3.8.5.1     | EXDATE, in the start's form                      | `read_repeats`, `add_exceptions`                          | `test_invitation.py::test__a_cancelled_date_leaves_the_repeat`                                                     |
| 3.8.5.2     | RDATE: refused                                   | `read_repeats`, `zone_of`                                 | `test_invitation.py::test__anything_else_is_mail_like_any_other`                                                   |
| 3.8.5.3     | RRULE: one per event                             | `read_repeats`                                            | `test_invitation.py::test__anything_else_is_mail_like_any_other`                                                   |
| 3.8.7.2     | DTSTAMP, in UTC                                  | `read_event`, `reply_of`, `answer_of`, `invite_of`        | `test_invitation.py::test__an_update_changes_the_event_and_an_older_one_does_not`                                  |
| 3.8.7.4     | SEQUENCE                                         | `read_event`, `invite_of`                                 | `test_invitation.py::test__an_update_changes_the_event_and_an_older_one_does_not`                                  |
| 8.1         | Media type `text/calendar; charset=utf-8`        | `http_request` (feed)                                     | `test_calendar.py::test__a_shared_calendar_is_one_icalendar_file`                                                  |

## RFC 5546, iTIP

The canister is an attendee for invitations that come by mail, and an organizer for a member's event with guests.

| Section  | Rule                                                                          | Where                                                           | Covering test                                                                                                                            |
|----------|-------------------------------------------------------------------------------|-----------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------|
| 1.4      | The METHOD names what a message does                                          | `read_calendar`                                                 | `test_invitation.py::test__anything_else_is_mail_like_any_other`                                                                         |
| 2.1.4    | SEQUENCE goes up with each change                                             | `invite_of` (CANCEL); `buildEvent` raises it                    | `test_invitation.py::test__guests_taken_off_are_told_it_is_cancelled`                                                                    |
| 2.1.5    | UID and RECURRENCE-ID key it; SEQUENCE, then DTSTAMP, order it                | `invitation_uid`, `apply_one`, `call_off`, `apply_reply`        | `test_invitation.py::test__an_update_changes_the_event_and_an_older_one_does_not`, `test__a_called_off_date_stays_called_off`            |
| 3.2.1    | PUBLISH: not built                                                            | `read_calendar` ignores it                                      | `test_invitation.py::test__anything_else_is_mail_like_any_other`                                                                         |
| 3.2.2    | REQUEST received: the event, its update, its dates                            | `invitation_of`, `read_event`, `apply_invitation`               | `test_invitation.py::test__an_invitation_is_added_and_accepted_into_the_feed`                                                            |
| 3.2.2    | REQUEST sent: the stored event, to its attendees                              | `invite_of`                                                     | `test_invitation.py::test__guests_are_sent_the_event_as_an_invitation`                                                                   |
| 3.2.3    | REPLY received: one attendee's own answer                                     | `reply_of`, `apply_reply`, `with_answers`                       | `test_invitation.py::test__a_guest_s_answer_marks_them_in_the_event`                                                                     |
| 3.2.3    | REPLY sent: ORGANIZER, ATTENDEE, UID, SEQUENCE, DTSTAMP, times                | `answer_of`                                                     | `test_invitation.py::test__accepting_sends_the_answer_to_the_organizer`                                                                  |
| 3.2.4    | ADD: not built                                                                | `read_calendar` ignores it                                      | none                                                                                                                                     |
| 3.2.5    | CANCEL received: the event, or one date of it                                 | `invitation_of`, `call_off`, `apply_one`                        | `test_invitation.py::test__a_cancellation_deletes_the_event`, `test__a_cancelled_date_leaves_the_repeat`                                 |
| 3.2.5    | CANCEL sent: whole event with STATUS, a removed guest without                 | `invite_of`                                                     | `test_invitation.py::test__guests_taken_off_are_told_it_is_cancelled`                                                                    |
| 3.2.6    | REFRESH: not built                                                            | `read_calendar` ignores it                                      | none                                                                                                                                     |
| 3.2.7    | COUNTER: not built                                                            | `read_calendar` ignores it                                      | none                                                                                                                                     |
| 3.2.8    | DECLINECOUNTER: not built                                                     | `read_calendar` ignores it                                      | none                                                                                                                                     |
| 6.1, 6.2 | Spoofing: only the organizer changes, only an attendee answers for themselves | `invitation_uid`, `reply_of`, `delivered_by_own`, `apply_reply` | `test_invitation.py::test__another_sender_organizer_or_domain_changes_nothing`, `test__an_answer_the_guest_did_not_send_changes_nothing` |

## RFC 6047, iMIP

| Section | Rule                                                             | Where                                  | Covering test                                                                  |
|---------|------------------------------------------------------------------|----------------------------------------|--------------------------------------------------------------------------------|
| 2.2     | Originator: ORGANIZER for REQUEST and CANCEL, ATTENDEE for REPLY | `invitation_uid`, `reply_of`           | `test_invitation.py::test__another_sender_organizer_or_domain_changes_nothing` |
| 2.3     | Addresses as `mailto:` URIs                                      | `address_of`, `answer_of`, `invite_of` | `test_invitation.py::test__accepting_sends_the_answer_to_the_organizer`        |
| 2.4     | The `text/calendar` part, UTF-8 by default, in any multipart     | `text_kind`, `read_single`             | `test_invitation.py::test__an_invitation_is_added_and_accepted_into_the_feed`  |
| 2.5     | Content-Transfer-Encoding                                        | `read_single`                          | `test_invitation.py::test__an_invitation_is_added_and_accepted_into_the_feed`  |
| 3       | Security: the originator is checked                              | `calendar_in`, `delivered_by_own`      | `test_invitation.py::test__an_empty_envelope_sender_brings_no_invitation`      |

## RFC 7986, new properties

| Section | Rule                                                                     | Where        | Covering test                                                     |
|---------|--------------------------------------------------------------------------|--------------|-------------------------------------------------------------------|
| 5.1     | NAME of the feed's calendar                                              | `feed`       | `test_calendar.py::test__a_shared_calendar_is_one_icalendar_file` |
| 5.7     | REFRESH-INTERVAL, with `VALUE=DURATION`                                  | `feed`       | `test_calendar.py::test__a_shared_calendar_is_one_icalendar_file` |
| 5.x     | COLOR, IMAGE, CONFERENCE and the rest: read and dropped from invitations | `read_event` | none yet                                                          |

## Known deviations

| ID  | RFC section  | Deviation                                                                                                                          | Reason                                                                                    |
|-----|--------------|------------------------------------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------|
| D1  | 5545 3.3.10  | Of an invitation's RRULE only the rules that always reach a next date are kept; others refuse the invitation                       | A rule that never reaches a next date, or one each second, would hang its reader          |
| D2  | 5545 3.8.5.2 | RDATE and EXRULE refuse the invitation; RDATE refuses a VTIMEZONE                                                                  | Not built; the readers follow one rule                                                    |
| D3  | 5545 3.6.5   | A VTIMEZONE keeps only yearly nth-weekday rules, at most 8 observances; one starting before 1970 starts in 1970                    | Each year of a rule costs its reader                                                      |
| D4  | 5545 3.6.1   | Of an invitation only UID, DTSTAMP, SEQUENCE, the times, SUMMARY, LOCATION and DESCRIPTION are kept                                | It is a stranger's text: the calendar stores a known shape                                |
| D5  | 5545 3.3.5   | Times from 1970 to 2100 only                                                                                                       | The span is kept in UTC seconds from 1970                                                 |
| D6  | 5545 3.1     | The webmail's ical.js folds a continuation line at 76 octets, its leading space included                                           | ical.js counts the 75 octets after the space; a SHOULD NOT                                |
| D7  | 5546 2.1.5   | Answers are ordered by DTSTAMP alone, not by SEQUENCE and then DTSTAMP                                                             | `guest_answers` keeps no SEQUENCE; a guest's later answer has the later DTSTAMP           |
| D8  | 5546 3.2.2   | An invitation without ORGANIZER is kept, as one that cannot be answered                                                            | Lenient receiver; its updates must name no organizer either                               |
| D9  | 5546 3.2.2.4 | A REQUEST that replaces the ORGANIZER is a new invitation; the old one stays                                                       | The organizer is part of what an update must match, so no third party takes an event over |
| D10 | 5546 3.2.2.3 | Delegation is not built: a REPLY with PARTSTAT=DELEGATED, or with the delegate's line too, changes nothing                         | Not built                                                                                 |
| D11 | 5546 3.2.3   | A REPLY without ORGANIZER is taken                                                                                                 | Lenient receiver: the event is found by its UID                                           |
| D12 | 5546 3.2.3   | `apply_reply` takes an answer to an event whose ORGANIZER is not the mailbox's own address                                         | Decided follow-up: stricter answer acceptance                                             |
| D13 | 5546 3.2.3   | An answer for one date of a repeat (RECURRENCE-ID) is ignored; a member answers an invitation for the whole event                  | One answer per guest and event                                                            |
| D14 | 5546 3.2.3   | A REPLY carries every VTIMEZONE its times name, where the table allows one                                                         | RFC 5545 3.2.19 asks for each; the two rules meet only for an event in two zones          |
| D15 | 5546 3.2.2   | A REQUEST sent carries the event's DTSTAMP, the time of its last save, not the time it is sent                                     | It orders the event's versions for the guests, as the save made them                      |
| D16 | 5546 3.2.5   | A CANCEL received is applied to the mailbox's event whatever its ATTENDEE lines say                                                | An organizer sends an uninvite only to those it removes                                   |
| D17 | 5546 3.2.5   | A whole-event CANCEL sent lists the guests it is sent to, which the webmail makes all of them                                      | The API sends to the guests it names                                                      |
| D18 | 5546 3.2.2.1 | A change keeps each guest's PARTSTAT; nothing sets it back to NEEDS-ACTION                                                         | A MAY; the guests' answers are kept apart from the event                                  |
| D19 | 6047 2.4     | The relay sends `invite.ics` without the `method=` parameter                                                                       | The gateway's `/send` takes no content type                                               |
| D20 | 6047 2.4     | A received part's `method=` parameter is not compared with its METHOD                                                              | The METHOD inside is what is read                                                         |
| D21 | 6047 3       | No S/MIME: the originator is the `From` address, delivered by the envelope sender's domain, whose SPF the gateway checks; no DMARC | The gateway checks SPF; see `docs/design.md`, Invitations by mail                         |
| D22 | 6047 3       | `delivered_by_own` takes any domain under the `From` domain as the guest's own                                                     | Decided follow-up: stricter answer acceptance                                             |
| D23 | 6047 2.2     | The From address need not be the ORGANIZER; the pair is bound to the event                                                         | Calendar services send from an address of their own                                       |
| D24 | 7986 5       | Only NAME and REFRESH-INTERVAL are written; COLOR and the rest are not                                                             | Not needed                                                                                |
| D25 | 6868         | Parameter values are kept as written, `^` encoding and all                                                                         | Only addresses and PARTSTAT are read from parameters                                      |
| D26 | 5545 3.2.19  | A member's event may name a TZID it sends no VTIMEZONE for; the feed and a REQUEST then lack that zone                             | `mail_cal_put` checks the block's shape, not its zones; the webmail writes UTC times only |
| D27 | 5545 3.6.1   | A member's event may lack DTSTAMP or DTSTART, which the feed (no METHOD) and a REQUEST require                                     | `mail_cal_put` checks the block's shape; the webmail always writes both                   |
| D28 | 5545 3.3.14  | A UTC-OFFSET of more than 14 hours refuses the invitation's VTIMEZONE, though the grammar allows up to 23                          | No zone is further from UTC: a larger offset is an error                                  |
