#include "background_store.h"

#include <cstring>

#include "db.h"

namespace {

bool starts_with(const std::vector<uint8_t> &data, size_t at, const char *with,
                 size_t length) {
  return data.size() >= at + length &&
         std::memcmp(data.data() + at, with, length) == 0;
}

// Whether the bytes are of the type their mime names, by the signature each
// format begins with
bool signed_as(const std::string &mime, const std::vector<uint8_t> &data) {
  if (mime == "image/jpeg") return starts_with(data, 0, "\xFF\xD8\xFF", 3);
  if (mime == "image/png") return starts_with(data, 0, "\x89PNG\r\n\x1A\n", 8);
  if (mime == "image/webp")
    return starts_with(data, 0, "RIFF", 4) && starts_with(data, 8, "WEBP", 4);
  return false;
}

} // namespace

namespace store {

std::string background_problem(const Background &b) {
  if (b.kind != BackgroundKind::k_image)
    return b.mime.empty() && b.data.empty()
               ? ""
               : "only a picture has a type and bytes";
  if (b.mime != "image/jpeg" && b.mime != "image/png" && b.mime != "image/webp")
    return "a background is a JPEG, PNG or WebP picture";
  if (b.data.size() > k_max_background_bytes)
    return "a background holds at most " +
           std::to_string(k_max_background_bytes) + " bytes";
  if (!signed_as(b.mime, b.data)) return "the bytes are not of type " + b.mime;
  return "";
}

Background background(const std::string &principal) {
  Background b;
  db::Stmt select(db::control(), "SELECT kind, mime, data FROM backgrounds "
                                 "WHERE principal = ?");
  if (!select || !select.text(1, principal).row()) return b;
  b.kind = static_cast<BackgroundKind>(select.column_integer(0));
  b.mime = select.column_text(1);
  const auto *bytes = static_cast<const uint8_t *>(select.column_blob(2));
  b.data.assign(bytes, bytes + select.column_bytes(2));
  return b;
}

bool set_background(const std::string &principal, const Background &b) {
  if (b.kind == BackgroundKind::k_default) {
    db::Stmt remove(db::control(),
                    "DELETE FROM backgrounds WHERE principal = ?");
    return remove && remove.text(1, principal).done();
  }
  db::Stmt put(db::control(), "INSERT OR REPLACE INTO backgrounds(principal, "
                              "kind, mime, data) VALUES(?, ?, ?, ?)");
  return put && put.text(1, principal)
                    .integer(2, static_cast<int64_t>(b.kind))
                    .text(3, b.mime)
                    .blob(4, b.data.data(), b.data.size())
                    .done();
}

bool drop_orphan_backgrounds() {
  db::Stmt drop(db::control(), "DELETE FROM backgrounds WHERE principal NOT IN "
                               "(SELECT principal FROM members)");
  return drop && drop.done();
}

} // namespace store
