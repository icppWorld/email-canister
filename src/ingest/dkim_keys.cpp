#include "dkim_keys.h"

#include <map>

namespace dkim {

namespace {

const int64_t k_hour_ns = 3'600'000'000'000;
const int64_t k_found_ns = 24 * k_hour_ns; // as long as a key is kept
const int64_t k_none_ns = k_hour_ns;       // none, or a failed fetch
const size_t k_max_keys = 1000;
// Fetches the ingest pump makes for all mailboxes in a window: each holds the
// pump for up to four outcalls, and any sender can ask for one
const int64_t k_fetch_window_ns = k_hour_ns;
uint64_t g_fetch_budget = 12;

struct Known {
  std::string record;
  int64_t until_ns;
};

std::map<KeyName, Known> g_keys;
std::optional<KeyName> g_wanted;
int64_t g_window_start_ns = 0;
uint64_t g_fetches = 0; // in the window that started then

} // namespace

std::optional<std::string> cached(const KeyName &name, int64_t now_ns) {
  const auto found = g_keys.find(name);
  if (found == g_keys.end() || found->second.until_ns <= now_ns)
    return std::nullopt;
  return found->second.record;
}

void remember(const KeyName &name, const std::string &record, int64_t now_ns) {
  // Full: the expired go, or else the one that expires first
  if (g_keys.size() >= k_max_keys && g_keys.find(name) == g_keys.end()) {
    std::erase_if(g_keys,
                  [&](const auto &k) { return k.second.until_ns <= now_ns; });
    if (g_keys.size() >= k_max_keys) {
      auto first = g_keys.begin();
      for (auto k = g_keys.begin(); k != g_keys.end(); ++k) {
        if (k->second.until_ns < first->second.until_ns) first = k;
      }
      g_keys.erase(first);
    }
  }
  g_keys[name] = {record, now_ns + (record.empty() ? k_none_ns : k_found_ns)};
}

void want(const KeyName &name) { g_wanted = name; }

std::optional<KeyName> take_wanted() {
  std::optional<KeyName> out = std::move(g_wanted);
  g_wanted.reset();
  return out;
}

namespace {
// The fetches counted in the window that holds now, which starts then if the
// last one has ended
uint64_t &fetches_now(int64_t now_ns) {
  if (now_ns - g_window_start_ns >= k_fetch_window_ns) {
    g_window_start_ns = now_ns;
    g_fetches = 0;
  }
  return g_fetches;
}
} // namespace

bool may_fetch(int64_t now_ns) { return fetches_now(now_ns) < g_fetch_budget; }

bool take_fetch(int64_t now_ns) {
  uint64_t &fetches = fetches_now(now_ns);
  if (fetches >= g_fetch_budget) return false;
  ++fetches;
  return true;
}

#ifdef EMAIL_CANISTER_TEST_HOOKS
uint64_t fetch_budget(std::optional<uint64_t> budget, int64_t now_ns) {
  if (budget) {
    g_fetch_budget = *budget;
    g_window_start_ns = 0;
    g_fetches = 0;
  }
  return fetches_now(now_ns);
}
#endif

} // namespace dkim
