#pragma once

#include <cstdio>
#include <cstdlib>

namespace po::test {

inline int failures = 0;

inline bool check(bool passed, const char* expression, const char* file, int line) {
  if (!passed) {
    std::fprintf(stderr, "%s:%d: %s\n", file, line, expression);
    ++failures;
  }
  return passed;
}

inline int result() { return failures == 0 ? EXIT_SUCCESS : EXIT_FAILURE; }

} // namespace po::test

#define CHECK(expression) ((void)::po::test::check(static_cast<bool>(expression), #expression, __FILE__, __LINE__))
#define REQUIRE(expression) \
  do { \
    if (!::po::test::check(static_cast<bool>(expression), #expression, __FILE__, __LINE__)) { \
      std::exit(EXIT_FAILURE); \
    } \
  } while (false)
