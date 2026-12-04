#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <string>

// The SHA-256 of the data
std::array<uint8_t, 32> sha256(const uint8_t *data, size_t size);

// The same, in lower-case hex
std::string sha256_hex(const uint8_t *data, size_t size);
