#include "core/replay.hpp"

#include "core/nlms.hpp"
#include "core/state.hpp"
#include "core/trend.hpp"

#include <algorithm>
#include <cstring>

namespace po::core {
namespace {

std::uint16_t u16(const unsigned char* data) noexcept {
  return static_cast<std::uint16_t>(data[0] | (static_cast<unsigned>(data[1]) << 8));
}

std::uint32_t u32(const unsigned char* data) noexcept {
  return u16(data) | (static_cast<std::uint32_t>(u16(data + 2)) << 16);
}

std::int16_t pcm16(const unsigned char* data) noexcept {
  // The PCM value is signed two's complement with little-endian byte order.
  return static_cast<std::int16_t>(u16(data));
}

bool uses_pcm16(std::FILE* file, const unsigned char* format, std::uint32_t size) noexcept {
  constexpr auto pcm = 1;
  constexpr auto extensible = 0xfffe;
  if (u16(format + 14) != 16) {
    return false;
  }
  if (u16(format) == pcm) {
    return true;
  }
  // The extension holds its size, valid bits, a channel mask, and the PCM subtype GUID.
  constexpr unsigned char pcm_guid[] = {
      0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x10, 0x00,
      0x80, 0x00, 0x00, 0xaa, 0x00, 0x38, 0x9b, 0x71};
  unsigned char extra[24];
  return u16(format) == extensible && size >= 16 + sizeof(extra) &&
         std::fread(extra, 1, sizeof(extra), file) == sizeof(extra) &&
         u16(extra) >= 22 && 18u + u16(extra) <= size && u16(extra + 2) == 16 &&
         std::memcmp(extra + 8, pcm_guid, sizeof(pcm_guid)) == 0;
}

class WavReader {
 public:
  const char* open(std::FILE* file) noexcept;
  bool read(Block& block, std::size_t& count) noexcept;

 private:
  std::FILE* file_ = nullptr;
  std::size_t frame_bytes_ = 0;
  std::uint32_t frames_left_ = 0;
};

const char* WavReader::open(std::FILE* file) noexcept {
  file_ = file;
  if (std::fseek(file_, 0, SEEK_END) != 0) {
    return "expected a seekable WAV file";
  }
  const long length = std::ftell(file_);
  unsigned char header[12];
  if (length < static_cast<long>(sizeof(header)) || std::fseek(file_, 0, SEEK_SET) != 0 ||
      std::fread(header, 1, sizeof(header), file_) != sizeof(header) ||
      std::memcmp(header, "RIFF", 4) != 0 || std::memcmp(header + 8, "WAVE", 4) != 0) {
    return "expected a RIFF/WAVE header";
  }
  const std::uint64_t end = 8 + static_cast<std::uint64_t>(u32(header + 4));
  if (end < sizeof(header) || end > static_cast<std::uint64_t>(length)) {
    return "invalid or truncated RIFF size";
  }

  bool have_format = false;
  bool have_data = false;
  std::uint64_t data_offset = 0;
  std::uint32_t data_size = 0;
  for (std::uint64_t offset = sizeof(header); offset < end;) {
    unsigned char chunk[8];
    if (end - offset < sizeof(chunk) || std::fseek(file_, static_cast<long>(offset), SEEK_SET) != 0 ||
        std::fread(chunk, 1, sizeof(chunk), file_) != sizeof(chunk)) {
      return "truncated WAV chunk header";
    }
    const auto size = u32(chunk + 4);
    const auto payload = offset + sizeof(chunk);
    offset = payload + size + (size % 2);
    if (offset > end) {
      return "truncated WAV chunk";
    }
    if (std::memcmp(chunk, "fmt ", 4) == 0) {
      unsigned char format[16];
      if (have_format || size < sizeof(format) || std::fread(format, 1, sizeof(format), file_) != sizeof(format)) {
        return "invalid WAV format chunk";
      }
      const auto channels = u16(format + 2);
      if (u32(format + 4) != kSampleRate) {
        return "expected 16000 Hz audio";
      }
      if ((channels != 1 && channels != 2) || !uses_pcm16(file_, format, size)) {
        return "expected mono or stereo 16-bit PCM";
      }
      frame_bytes_ = 2 * channels;
      if (u16(format + 12) != frame_bytes_ || u32(format + 8) != kSampleRate * frame_bytes_) {
        return "invalid PCM frame size or byte rate";
      }
      have_format = true;
    } else if (std::memcmp(chunk, "data", 4) == 0) {
      if (have_data) {
        return "multiple WAV data chunks";
      }
      data_offset = payload;
      data_size = size;
      have_data = true;
    }
  }
  if (!have_format || !have_data) {
    return "WAV needs a format chunk and a data chunk";
  }
  if (data_size % frame_bytes_ != 0 || std::fseek(file_, static_cast<long>(data_offset), SEEK_SET) != 0) {
    return "invalid WAV data frame boundary";
  }
  frames_left_ = static_cast<std::uint32_t>(data_size / frame_bytes_);
  return nullptr;
}

bool WavReader::read(Block& block, std::size_t& count) noexcept {
  count = std::min<std::size_t>(frames_left_, kBlockSamples);
  unsigned char data[kBlockSamples * 4];
  if (count != 0 && std::fread(data, frame_bytes_, count, file_) != count) {
    return false;
  }
  frames_left_ -= static_cast<std::uint32_t>(count);
  for (std::size_t i = 0; i < count; ++i) {
    const unsigned char* frame = data + i * frame_bytes_;
    const std::int32_t left = pcm16(frame);
    block.samples[i] = static_cast<std::int16_t>(frame_bytes_ == 2 ? left : (left + pcm16(frame + 2)) / 2);
  }
  return true;
}

int verdict(Expect expect, AlertState state, bool had_audio) noexcept {
  if (expect == Expect::NONE) {
    return 0;
  }
  if (!had_audio || state == AlertState::NO_SOUND) {
    return 3;
  }
  if (state == AlertState::INCONCLUSIVE || state == AlertState::HELD) {
    return 2;
  }
  const bool active = state == AlertState::SIREN || state == AlertState::CLEARING;
  return active == (expect == Expect::SIREN) ? 0 : 1;
}

} // namespace

int replay(std::FILE* mic_file, std::FILE* ref_file, std::FILE* events, std::FILE* errors,
           Expect expect) noexcept {
  WavReader mic;
  WavReader ref;
  if (const char* error = mic.open(mic_file)) {
    std::fprintf(errors, "Microphone WAV error (%s).\n", error);
    return 1;
  }
  if (ref_file) {
    if (const char* error = ref.open(ref_file)) {
      std::fprintf(errors, "Reference WAV error (%s).\n", error);
      return 1;
    }
  }
  ResidualGate gate(ref_file != nullptr);
  AlertMemory alert;
  std::uint64_t seq = 0;
  for (;; ++seq) {
    Block block{seq, static_cast<std::int64_t>(seq) * kBlockPeriodNs, {}};
    Block reference{block.seq, block.stamp_ns, {}};
    std::size_t count = 0;
    std::size_t ref_count = 0;
    if (!mic.read(block, count)) {
      std::fprintf(errors, "Could not read the microphone WAV data.\n");
      return 1;
    }
    if (count == 0) {
      break;
    }
    if (ref_file && !ref.read(reference, ref_count)) {
      std::fprintf(errors, "Could not read the reference WAV data.\n");
      return 1;
    }
    const auto result = gate.process(block, ref_count >= count ? &reference : nullptr);
    const auto prior = alert.state;
    alert = step(alert, &block, block.stamp_ns,
                 {result.features.candidate, result.candidate_from_cabin, false, result.judged, result.removing});
    if ((seq == 0 || prior != alert.state) &&
        std::fprintf(events, "{\"seq\":%llu,\"state\":\"%s\",\"score\":%.6f,\"pattern\":\"%s\",\"ref\":\"%s\"}\n",
                     static_cast<unsigned long long>(seq), name(alert.state), result.features.score,
                     name(result.features.pattern), name(result.ref)) < 0) {
      std::fprintf(errors, "Could not write replay events.\n");
      return 1;
    }
  }
  if (std::fflush(events) != 0) {
    std::fprintf(errors, "Could not flush replay events.\n");
    return 1;
  }
  return verdict(expect, alert.state, seq != 0);
}

int replay_blocks(std::FILE* mic_file, std::FILE* out, std::FILE* errors, bool trend_on) noexcept {
  return replay_blocks(mic_file, out, errors, trend_on, TrendConfig{});
}

int replay_blocks(std::FILE* mic_file, std::FILE* out, std::FILE* errors, bool trend_on,
                  const TrendConfig& config) noexcept {
  WavReader mic;
  if (const char* error = mic.open(mic_file)) {
    std::fprintf(errors, "Microphone WAV error (%s).\n", error);
    return 1;
  }
  ResidualGate gate(false);
  AlertMemory alert;
  TrendEstimator trend(config);
  for (std::uint64_t seq = 0;; ++seq) {
    Block block{seq, static_cast<std::int64_t>(seq) * kBlockPeriodNs, {}};
    std::size_t count = 0;
    if (!mic.read(block, count)) {
      std::fprintf(errors, "Could not read the microphone WAV data.\n");
      return 1;
    }
    if (count == 0) {
      break;
    }
    const auto result = gate.process(block, nullptr);
    alert = step(alert, &block, block.stamp_ns,
                 {result.features.candidate, result.candidate_from_cabin, false, result.judged, result.removing});
    const Trend t = trend_on ? trend.update(seq, result.features, alert.state) : Trend::UNKNOWN;
    if (std::fprintf(out, "%llu %s %d %.2f %s\n", static_cast<unsigned long long>(seq), name(alert.state),
                     result.features.candidate ? 1 : 0, result.features.band_dbfs, name(t)) < 0) {
      std::fprintf(errors, "Could not write the block lines.\n");
      return 1;
    }
  }
  return std::fflush(out) == 0 ? 0 : 1;
}

} // namespace po::core
