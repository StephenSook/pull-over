#include "qnx/qnx.hpp"

#include <cstdarg>
#include <cstdio>
#include <sys/stat.h>

namespace po::qnx {

int Log::init(const char* set_name) noexcept {
  slog2_buffer_set_config_t cfg{};
  cfg.num_buffers = 1;
  cfg.buffer_set_name = set_name;
  cfg.verbosity_level = SLOG2_INFO;
  cfg.buffer_config[0].buffer_name = "main";
  cfg.buffer_config[0].num_pages = 4;
  ok_ = slog2_register(&cfg, buf_, 0) == 0;
  // A copy goes to stderr only when stderr is a regular file (the tests' log files). A pipe
  // or a terminal can fill up and block the writer, and these writers include the warning
  // path; under SLM the console is not a file, so the log is in slog2 only (slog2info).
  struct stat st {};
  to_stderr_ = fstat(2, &st) == 0 && S_ISREG(st.st_mode);
  return ok_ ? 0 : -1;
}

namespace {
void emit(slog2_buffer_t b, bool ok, bool to_stderr, std::uint8_t sev, const char* fmt, std::va_list ap) noexcept {
  char line[256];
  std::vsnprintf(line, sizeof line, fmt, ap);
  if (ok) slog2c(b, 0, sev, line);
  if (to_stderr) std::fprintf(stderr, "%s\n", line);
}
} // namespace

void Log::info(const char* fmt, ...) noexcept {
  std::va_list ap;
  va_start(ap, fmt);
  emit(buf_[0], ok_, to_stderr_, SLOG2_INFO, fmt, ap);
  va_end(ap);
}

void Log::error(const char* fmt, ...) noexcept {
  std::va_list ap;
  va_start(ap, fmt);
  emit(buf_[0], ok_, to_stderr_, SLOG2_ERROR, fmt, ap);
  va_end(ap);
}

} // namespace po::qnx
