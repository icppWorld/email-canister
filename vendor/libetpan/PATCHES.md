# Local changes to libetpan

libetpan casts one-argument `free` functions to callback types with a different
signature. On native targets that is harmless. WebAssembly checks the signature
of every indirect call, so the call traps with "function invocation does not
match its signature". An LTO build hides it only where the optimizer happens to
inline the callback.

- `clist.c`: `clist_foreach` calls its callback with the item only. Every caller
  here passes a one-argument callback and `NULL`, so `data` is ignored.
- `mailimf.c`: `mailimf_struct_destructor` returns `void`, like the functions it
  points to. No caller used the return value.
- `mailmime_rfc2231.c`: its two callbacks take one argument, like all the others.

A message comes from anyone, so a parse must end after a bounded amount of
work, and a header must not take in what follows it:

- `mailimf.h`, `mailimf.c`: `mailimf_work_start()` sets how many steps a parse may
  take, and `mailimf_work()` counts them. `mime_extract.c` sets the limit.
  `MAILIMF_ERROR_WORK` in `mailimf_types.h` is the error past it.
- The steps are counted where text can be read again and again: white space,
  comments and quoted strings (`mailimf_fws_parse`), atoms, addresses and names
  in `mailimf.c`, encoded words in `mailmime_decode.c`, parameter names in
  `mailmime_rfc2231.c`, and boundaries in `mailmime_content.c`.
- `mailmime_decode.c`: an encoded word without its `?=` ends with its header
  field, and is then read as plain text.
- `mailimf.c`: a backslash does not quote the line break that ends its header
  field.
- `mailmime_types.c`: `mailmime_fields_free` takes `NULL`, which a part without
  MIME fields passes when its body ends with an error.
- `mailmime.c`: `mailmime_content_parse` and `mailmime_language_parse` free
  their list when they end with an error.

To audit after updating libetpan, compile with `-Wcast-function-type`. Casts that
differ only in pointer types are safe, because WebAssembly sees `i32` for each.
