// The picture behind each person's webmail, kept by principal in control.db:
// a mailbox can have several members, and each chooses their own. Without a
// row the webmail shows the deployment's default picture.

#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace store {

enum class BackgroundKind : int64_t { k_default = 0, k_none = 1, k_image = 2 };

struct Background {
  BackgroundKind kind{BackgroundKind::k_default};
  std::string mime;          // image/jpeg, image/png or image/webp; else empty
  std::vector<uint8_t> data; // the picture; empty unless kind is k_image
};

// The most a picture may hold: the webmail scales and encodes it to fit
const size_t k_max_background_bytes = 1024 * 1024;

// Why `b` cannot be stored, or empty: a picture must be one of the three
// types, its bytes must start as that type's do, and it must fit
std::string background_problem(const Background &b);

// The principal's choice, the default when they made none
Background background(const std::string &principal);

// Stores the principal's choice; the default deletes their row
bool set_background(const std::string &principal, const Background &b);

// Deletes the choice of each principal who is no longer a member of any
// mailbox, after a member's removal or a mailbox's purge
bool drop_orphan_backgrounds();

} // namespace store
