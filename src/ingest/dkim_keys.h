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

// The key record at the name, empty when it has none, or nullopt when it is
// not known, or no longer
std::optional<std::string> cached(const KeyName &name, int64_t now_ns);

// What a fetch found: the record, or empty for none, or for a fetch that
// failed, which is tried again sooner
void remember(const KeyName &name, const std::string &record, int64_t now_ns);

// The key a parse is waiting for, once
void want(const KeyName &name);
std::optional<KeyName> take_wanted();

} // namespace dkim
