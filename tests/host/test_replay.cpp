#include "check.hpp"
#include "signals.hpp"
#include "core/replay.hpp"

#include <memory>
#include <span>
#include <string>
#include <vector>

using namespace po::core;
using namespace po::test;

namespace {

// A deleter struct, not decltype(&std::fclose): GCC rejects glibc's nonnull
// attribute on a template argument under -Werror=ignored-attributes.
struct FileCloser {
  void operator()(std::FILE* f) const noexcept {
    if (f) std::fclose(f);
  }
};
using File = std::unique_ptr<std::FILE, FileCloser>;

File temp_file() {
  File file(std::tmpfile());
  REQUIRE(file);
  return file;
}

void bytes(std::FILE* file, const char* value, std::size_t count) {
  REQUIRE(std::fwrite(value, 1, count, file) == count);
}

void little_endian(std::FILE* file, std::uint32_t number, unsigned size) {
  for (unsigned i = 0; i < size; ++i) {
    REQUIRE(std::fputc(static_cast<int>((number >> (8 * i)) & 255), file) != EOF);
  }
}

struct Format {
  unsigned rate = kSampleRate;
  unsigned channels = 1;
  unsigned bits = 16;
  unsigned codec = 1;
  unsigned subtype = 1;
  bool data_first = false;
  bool truncated = false;
};

File wave(std::span<const std::int16_t> samples, Format format = {}) {
  auto file = temp_file();
  auto* wav = file.get();
  const auto size = static_cast<std::uint32_t>(samples.size() * 2);
  const unsigned format_size = format.codec == 0xfffe ? 40 : 16;
  bytes(wav, "RIFF", 4);
  little_endian(wav, 4 + 8 + format_size + 10 + 8 + size, 4);
  bytes(wav, "WAVEJUNK", 8);
  little_endian(wav, 1, 4);
  bytes(wav, "x\0", 2);
  const auto write_data = [&] {
    bytes(wav, "data", 4);
    little_endian(wav, size, 4);
    if (!format.truncated) {
      for (const auto sample : samples) {
        little_endian(wav, static_cast<std::uint16_t>(sample), 2);
      }
    }
  };
  if (format.data_first) {
    write_data();
  }
  bytes(wav, "fmt ", 4);
  little_endian(wav, format_size, 4);
  little_endian(wav, format.codec, 2);
  little_endian(wav, format.channels, 2);
  little_endian(wav, format.rate, 4);
  little_endian(wav, format.rate * format.channels * 2, 4);
  little_endian(wav, format.channels * 2, 2);
  little_endian(wav, format.bits, 2);
  if (format.codec == 0xfffe) {
    little_endian(wav, 22, 2);
    little_endian(wav, format.bits, 2);
    little_endian(wav, format.channels == 1 ? 4 : 3, 4);
    little_endian(wav, format.subtype, 4);
    bytes(wav, "\0\0\x10\0\x80\0\0\xaa\0\x38\x9b\x71", 12);
  }
  if (!format.data_first) {
    write_data();
  }
  REQUIRE(std::fflush(wav) == 0);
  return file;
}

std::string read_text(std::FILE* file) {
  REQUIRE(std::fseek(file, 0, SEEK_SET) == 0);
  std::string output;
  char buffer[256];
  while (const auto count = std::fread(buffer, 1, sizeof(buffer), file)) {
    output.append(buffer, count);
  }
  REQUIRE(std::ferror(file) == 0);
  return output;
}

struct Run {
  int code;
  std::string events;
  std::string errors;
};

Run run(const File& mic, Expect expect, const File* ref = nullptr) {
  auto events = temp_file();
  auto errors = temp_file();
  const auto code = replay(mic.get(), ref ? ref->get() : nullptr, events.get(), errors.get(), expect);
  return {code, read_text(events.get()), read_text(errors.get())};
}

void detection_and_exit_codes() {
  constexpr std::size_t onset = 12 * kBlockSamples;
  constexpr std::size_t offset = 32 * kBlockSamples;
  std::vector<std::int16_t> signal(offset);
  std::mt19937 rng(2812);
  Siren siren{Shape::Sweep, 4.2, 630, 1430, 0.17};
  for (std::size_t i = 0; i < signal.size(); ++i) {
    signal[i] = pcm(0.01 * uniform(rng) + (i >= onset ? siren.next() : 0));
  }
  std::vector<std::int16_t> stereo;
  for (const auto sample : signal) {
    stereo.push_back(static_cast<std::int16_t>(sample * 2));
    stereo.push_back(0);
  }
  const auto detected = wave(stereo, {.channels = 2, .data_first = true});
  const auto active = run(detected, Expect::SIREN);
  CHECK(active.code == 0);
  CHECK(active.errors.empty());
  CHECK(active.events.starts_with("{\"seq\":0,\"state\":\"INCONCLUSIVE\",\"score\":"));
  CHECK(active.events.find("{\"seq\":7,\"state\":\"LISTENING\"") != std::string::npos);
  CHECK(active.events.find("{\"seq\":17,\"state\":\"SIREN\"") != std::string::npos);
  CHECK(active.events.find("\"pattern\":\"WAIL\",\"ref\":\"NONE\"}") != std::string::npos);
  CHECK(std::count(active.events.begin(), active.events.end(), '\n') == 3);
  CHECK(run(detected, Expect::CLEAR).code == 1);
  const auto extensible = run(wave(stereo, {.channels = 2, .codec = 0xfffe}), Expect::SIREN);
  CHECK(extensible.code == 0);
  CHECK(extensible.events == active.events);

  const auto full_reference = wave(signal);
  const auto suppressed = run(detected, Expect::CLEAR, &full_reference);
  CHECK(suppressed.code == 0);
  CHECK(suppressed.events.find("\"state\":\"SIREN\"") == std::string::npos);
  const auto short_reference = wave(std::span(signal).first(onset - 13));
  const auto failed_open = run(detected, Expect::SIREN, &short_reference);
  CHECK(failed_open.code == 0);
  CHECK(failed_open.events.find("\"ref\":\"LOST\"") != std::string::npos);

  signal.resize(offset + 15 * kBlockSamples + 1, 97);
  const auto ended = run(wave(signal), Expect::CLEAR);
  CHECK(ended.code == 0);
  CHECK(ended.events.find("{\"seq\":39,\"state\":\"CLEARING\"") != std::string::npos);  // 8th miss (hold)
  CHECK(ended.events.find("{\"seq\":47,\"state\":\"LISTENING\"") != std::string::npos);  // 16th miss
  CHECK(run(wave(std::span(signal).first(offset + 15 * kBlockSamples)), Expect::SIREN).code == 0);

  CHECK(run(wave({}), Expect::CLEAR).code == 3);
  const std::vector<std::int16_t> silence(16 * kBlockSamples, 0);
  const auto silent = run(wave(silence), Expect::CLEAR);
  CHECK(silent.code == 3);
  CHECK(silent.events.find("{\"seq\":15,\"state\":\"NO_SOUND\"") != std::string::npos);
  CHECK(run(wave(silence), Expect::NONE).code == 0);
  CHECK(run(wave(std::span(signal).first(7 * kBlockSamples)), Expect::SIREN).code == 2);
}

void invalid_inputs() {
  const std::array<std::int16_t, 4> samples{1, -2, 3, -4};
  const auto wrong_rate = wave(samples, {.rate = 44100});
  const auto bad_mic = run(wrong_rate, Expect::SIREN);
  CHECK(bad_mic.code == 1);
  CHECK(bad_mic.events.empty());
  CHECK(bad_mic.errors.find("16000 Hz") != std::string::npos);
  const auto bad_ref = run(wave(samples), Expect::CLEAR, &wrong_rate);
  CHECK(bad_ref.code == 1);
  CHECK(bad_ref.events.empty());
  CHECK(bad_ref.errors.find("Reference WAV error (expected 16000 Hz audio)") != std::string::npos);
  for (const Format format : {Format{.channels = 3}, Format{.bits = 8}, Format{.codec = 3},
                              Format{.codec = 0xfffe, .subtype = 3}}) {
    const auto unsupported = run(wave(samples, format), Expect::NONE);
    CHECK(unsupported.code == 1);
    CHECK(unsupported.errors.find("mono or stereo 16-bit PCM") != std::string::npos);
  }
  const auto bad_frame = run(wave(std::span(samples).first(3), {.channels = 2}), Expect::NONE);
  CHECK(bad_frame.code == 1);
  CHECK(bad_frame.errors.find("frame boundary") != std::string::npos);
  const auto truncated = run(wave(samples, {.truncated = true}), Expect::NONE);
  CHECK(truncated.code == 1);
  CHECK(truncated.errors.find("truncated RIFF size") != std::string::npos);
}

} // namespace

int main() {
  detection_and_exit_codes();
  invalid_inputs();
  return result();
}
