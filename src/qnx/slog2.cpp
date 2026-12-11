#include "qnx/qnx.hpp"

#include <cstdarg>
#include <cstdio>

namespace po::qnx {

int Log::init(const char* set_name) noexcept {
  slog2_buffer_set_config_t cfg{};
  cfg.num_buffers = 1;
  cfg.buffer_set_name = set_name;
  cfg.verbosity_level = SLOG2_INFO;
  cfg.buffer_config[0].buffer_name = "main";
  cfg.buffer_config[0].num_pages = 4;
  ok_ = slog2_register(&cfg, buf_, 0) == 0;
  return ok_ ? 0 : -1;
}

namespace {
void emit(slog2_buffer_t b, bool ok, std::uint8_t sev, const char* fmt, std::va_list ap) noexcept {
  char line[256];
  std::vsnprintf(line, sizeof line, fmt, ap);
  if (ok) slog2c(b, 0, sev, line);
  // Also to stderr, which SLM sends to the component's log file.
  std::fprintf(stderr, "%s\n", line);
}
} // namespace

void Log::info(const char* fmt, ...) noexcept {
  std::va_list ap;
  va_start(ap, fmt);
  emit(buf_[0], ok_, SLOG2_INFO, fmt, ap);
  va_end(ap);
}

void Log::error(const char* fmt, ...) noexcept {
  std::va_list ap;
  va_start(ap, fmt);
  emit(buf_[0], ok_, SLOG2_ERROR, fmt, ap);
  va_end(ap);
}

} // namespace po::qnx
