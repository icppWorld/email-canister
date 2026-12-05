// The picture behind each person's webmail: theirs alone, kept only for a
// member, checked as a picture, and gone with their last mailbox.

#include <string>
#include <vector>

#include "api.h"
#include "background_store.h"
#include "support.h"

using namespace native;

namespace {

// Candid text shows a blob's bytes as hex escapes: " a photo" here
const std::string k_photo = "\\20\\61\\20\\70\\68\\6f\\74\\6f";
const std::string k_jpeg = "blob \"\\ff\\d8\\ff\\e0 a photo\"";

std::string choice(int kind, const std::string &mime = "",
                   const std::string &data = "blob \"\"") {
  return "(record { kind = " + std::to_string(kind) + "; mime = \"" + mime +
         "\"; data = " + data + " })";
}

// How many rows control.db keeps for USER_C
int64_t rows_of_c() {
  return control_integer("SELECT count(*) FROM backgrounds WHERE principal "
                         "= '" +
                         USER_C + "'");
}

void member(const std::string &test, const std::string &local, bool add) {
  const std::string who = "\"" + local + "\", principal \"" + USER_C + "\"";
  // Adding takes the mailbox's uidvalidity to check too: none here
  if (add) CALL(test, admin_add_member, "(" + who + ", null)", CONTROLLER);
  else CALL(test, admin_remove_member, "(" + who + ")", CONTROLLER);
}

} // namespace

void test_background(MockIC &mock_ic) {
  (void)mock_ic;
  {
    const std::string test = "without a mailbox: the default, and no choice";
    expect(test, CALL(test, mail_background, "()", USER_C), "kind = 0");
    TRAPS(test, mail_background_set, choice(1), USER_C,
          "only a member of a mailbox has a background");
    TRAPS(test, mail_background_set, choice(2, "image/jpeg", k_jpeg), ANONYMOUS,
          "only a member of a mailbox has a background");
  }
  add_mailbox("heron's mailbox", USER_C, "heron");
  {
    const std::string test = "a member keeps their own picture";
    CALL(test, mail_background_set, choice(2, "image/jpeg", k_jpeg), USER_C);
    const std::string mine = CALL(test, mail_background, "()", USER_C);
    expect(test, mine, "kind = 2");
    expect(test, mine, "mime = \"image/jpeg\"");
    expect(test, mine, k_photo);
    // Another member of another mailbox still has the default
    expect(test, CALL(test, mail_background, "()", USER_A), "kind = 0");
    CALL(test, mail_background_set, choice(1), USER_C);
    const std::string none = CALL(test, mail_background, "()", USER_C);
    expect(test, none, "kind = 1");
    expect(test, none, "data = blob \"\"");
    CALL(test, mail_background_set, choice(0), USER_C);
    expect(test, CALL(test, mail_background, "()", USER_C), "kind = 0");
    check(test, rows_of_c() == 0, "the default kept a row");
  }
  {
    const std::string test = "a background is a JPEG, PNG or WebP picture";
    CALL(test, mail_background_set,
         choice(2, "image/png", "blob \"\\89PNG\\0d\\0a\\1a\\0a...\""), USER_C);
    CALL(test, mail_background_set,
         choice(2, "image/webp", "blob \"RIFF\\00\\00\\00\\00WEBPVP8 \""),
         USER_C);
    TRAPS(test, mail_background_set,
          choice(2, "image/svg+xml", "blob \"<svg onload='x'/>\""), USER_C,
          "a background is a JPEG, PNG or WebP picture");
    TRAPS(test, mail_background_set,
          choice(2, "image/jpeg", "blob \"\\89PNG\\0d\\0a\\1a\\0a\""), USER_C,
          "the bytes are not of type image/jpeg");
    TRAPS(test, mail_background_set, choice(2, "image/webp", k_jpeg), USER_C,
          "the bytes are not of type image/webp");
    TRAPS(test, mail_background_set, choice(2, "image/jpeg"), USER_C,
          "the bytes are not of type image/jpeg");
    TRAPS(test, mail_background_set, choice(1, "image/jpeg", k_jpeg), USER_C,
          "only a picture has a type and bytes");
    TRAPS(test, mail_background_set, choice(3), USER_C,
          "no such kind of background");
    // The WebP above is still the one kept, bytes and type
    const std::string kept = CALL(test, mail_background, "()", USER_C);
    expect(test, kept, "\\57\\45\\42\\50"); // WEBP
    expect(test, kept, "mime = \"image/webp\"");
  }
  {
    const std::string test = "a picture holds at most 1 MiB";
    store::Background b{store::BackgroundKind::k_image, "image/jpeg",
                        std::vector<uint8_t>(store::k_max_background_bytes)};
    b.data[0] = 0xFF;
    b.data[1] = 0xD8;
    b.data[2] = 0xFF;
    check(test, store::background_problem(b).empty(),
          "a picture of exactly 1 MiB was refused");
    b.data.push_back(0);
    expect(test, store::background_problem(b), "at most 1048576 bytes");
  }
  {
    const std::string test = "it goes with the member's last mailbox";
    add_mailbox(test, USER_A, "egret");
    member(test, "egret", true);
    CALL(test, mail_background_set, choice(2, "image/jpeg", k_jpeg), USER_C);
    member(test, "heron", false);
    check(test, rows_of_c() == 1, "it went while they had another mailbox");
    member(test, "egret", false);
    check(test, rows_of_c() == 0, "it stayed after their last mailbox");
    expect(test, CALL(test, mail_background, "()", USER_C), "kind = 0");
  }
  {
    const std::string test = "it goes with a purged last mailbox";
    member(test, "egret", true);
    CALL(test, mail_background_set, choice(1), USER_C);
    CALL(test, admin_set_disabled, "(\"egret\", true)", CONTROLLER);
    expect(test, CALL(test, admin_purge, "(\"egret\")", CONTROLLER),
           "remaining = 0");
    check(test, rows_of_c() == 0, "it stayed after the purge");
  }
}
