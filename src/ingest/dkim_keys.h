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

// Whether the ingest pump may fetch a key now: a few fetches an hour for all
// mailboxes. A key wanted past that is recorded as none, as for a failed
// fetch, so that no sender can hold the pump up for everyone else.
bool may_fetch(int64_t now_ns);

// Counts a fetch, by the pump or a member's add, toward the hour's
void count_fetch(int64_t now_ns);

#ifdef EMAIL_CANISTER_TEST_HOOKS
// Sets the fetches allowed in a window, when given, and starts a new window;
// returns the fetches counted in the current one
uint64_t fetch_budget(std::optional<uint64_t> budget);
#endif

} // namespace dkim
