// The DKIM keys known to this canister, kept in its heap: an upgrade empties
// it, and the keys are fetched again as mail needs them. A parse that needs a
// key it does not know names it here; the ingest pump fetches it and records
// what it found, a key or none, so that the parse comes out the next time.

#pragma once

#include <cstdint>
#include <optional>
#include <string>

#include "dkim.h"

namespace dkim {

// The key records at the name, one to a line, empty when it has none, or
// nullopt when they are not known, or no longer
std::optional<std::string> cached(const KeyName &name, int64_t now_ns);

// What a fetch found: the records, or empty for none, or for a fetch that
// failed, which is tried again sooner
void remember(const KeyName &name, const std::string &record, int64_t now_ns);

// The key a parse is waiting for, once
void want(const KeyName &name);
std::optional<KeyName> take_wanted();

// The ingest pump fetches a few keys an hour for all mailboxes, in a window
// of an hour that starts when one is asked for after the last window ended:
// each fetch holds the pump up for every mailbox, and any sender can ask for
// one with a key name of their own. Past that, the pump's parse takes a key it
// does not know as none, for good for that message, and stores nothing, so
// that later mail gets the key once the hour's fetches are back. A member's
// add of an invitation fetches its key apart from these.
// Whether the pump may fetch a key now
bool may_fetch(int64_t now_ns);
// Counts the pump's fetch now, when it may fetch one
bool take_fetch(int64_t now_ns);

#ifdef EMAIL_CANISTER_TEST_HOOKS
// Sets the pump's fetches allowed in a window, when given, and starts a new
// window; returns the fetches counted in the current one
uint64_t fetch_budget(std::optional<uint64_t> budget, int64_t now_ns);
#endif

} // namespace dkim
