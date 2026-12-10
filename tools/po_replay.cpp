#include "core/replay.hpp"

#include <memory>
#include <string_view>

namespace {

void usage(std::FILE* output) {
  std::fprintf(output, "Usage: po_replay <mic.wav> [--ref <stereo.wav>] [--expect SIREN|CLEAR]\n");
}

} // namespace

int main(int argc, char** argv) {
  using po::core::Expect;
  const char* mic_path = nullptr;
  const char* ref_path = nullptr;
  Expect expect = Expect::NONE;
  if (argc == 2 && std::string_view(argv[1]) == "--help") {
    usage(stdout);
    return 0;
  }
  for (int i = 1; i < argc; ++i) {
    const std::string_view arg = argv[i];
    if (arg == "--ref" && !ref_path && i + 1 < argc) {
      ref_path = argv[++i];
    } else if (arg == "--expect" && expect == Expect::NONE && i + 1 < argc) {
      const std::string_view value = argv[++i];
      if (value == "SIREN") {
        expect = Expect::SIREN;
      } else if (value == "CLEAR") {
        expect = Expect::CLEAR;
      } else {
        usage(stderr);
        return 1;
      }
    } else if (!arg.starts_with('-') && !mic_path) {
      mic_path = argv[i];
    } else {
      usage(stderr);
      return 1;
    }
  }
  if (!mic_path) {
    usage(stderr);
    return 1;
  }
  // A deleter struct, not decltype(&std::fclose): glibc marks fclose nonnull, and GCC
  // rejects that attribute on a template argument under -Werror=ignored-attributes.
  struct FileCloser {
    void operator()(std::FILE* f) const noexcept {
      if (f) std::fclose(f);
    }
  };
  const std::unique_ptr<std::FILE, FileCloser> mic(std::fopen(mic_path, "rb"));
  if (!mic) {
    std::fprintf(stderr, "Could not open microphone WAV '%s'.\n", mic_path);
    return 1;
  }
  const std::unique_ptr<std::FILE, FileCloser> ref(ref_path ? std::fopen(ref_path, "rb") : nullptr);
  if (ref_path && !ref) {
    std::fprintf(stderr, "Could not open reference WAV '%s'.\n", ref_path);
    return 1;
  }
  return po::core::replay(mic.get(), ref.get(), stdout, stderr, expect);
}
