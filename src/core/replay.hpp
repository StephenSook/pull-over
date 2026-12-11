#pragma once

#include <cstdio>

namespace po::core {

enum class Expect { NONE, SIREN, CLEAR };

// Borrows seekable WAV streams. A null reference disables the residual gate.
int replay(std::FILE* mic, std::FILE* reference, std::FILE* events, std::FILE* errors,
           Expect expect = Expect::NONE) noexcept;

} // namespace po::core
