// What a swipe across a message row does in each person's webmail, to the
// left and to the right, kept by principal in control.db: each member of a
// mailbox chooses their own. Without a row a swipe left moves to Trash and a
// swipe right to Spam.

#pragma once

#include <cstdint>
#include <string>

namespace store {

// In the order the webmail names them
enum class SwipeAction : int64_t {
  k_trash = 0,
  k_spam = 1,
  k_keep = 2, // Keep for ever
  k_read = 3, // Mark read or unread
  k_none = 4,
};
constexpr SwipeAction k_last_swipe_action = SwipeAction::k_none;

struct Swipes {
  SwipeAction left = SwipeAction::k_trash;
  SwipeAction right = SwipeAction::k_spam;
};

// The principal's choice into `chosen`, the defaults when they made none.
// False when it could not be read.
bool swipes(const std::string &principal, Swipes &chosen);

// Stores the principal's choice; the defaults delete their row
bool set_swipes(const std::string &principal, const Swipes &swipes);

// Deletes the choice of each principal who is no longer a member of any
// mailbox, after a member's removal or a mailbox's purge
bool drop_orphan_swipes();

} // namespace store
