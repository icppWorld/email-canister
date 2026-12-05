// Whether each person's webmail is light or dark, kept by principal in
// control.db: a mailbox can have several members, and each chooses their own.
// Without a row the webmail follows the system's setting.

#pragma once

#include <cstdint>
#include <string>

namespace store {

enum class Theme : int64_t { k_system = 0, k_light = 1, k_dark = 2 };

// The principal's choice into `chosen`, the system's setting when they made
// none. False when it could not be read.
bool theme(const std::string &principal, Theme &chosen);

// Stores the principal's choice; the system's setting deletes their row
bool set_theme(const std::string &principal, Theme theme);

// Deletes the choice of each principal who is no longer a member of any
// mailbox, after a member's removal or a mailbox's purge
bool drop_orphan_themes();

} // namespace store
