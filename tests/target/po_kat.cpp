// Known-answer test for the int8 siren classifier (ml/export/KAT.md), built for the Mac
// (tests/target/run.py host-kat) and for the guest (tests/target/kat.sh) from the same
// source as the running classifier (src/classifier/sirennet.hpp).
//
//   po_kat <kat.bin> [<clips dir>]
//
// Required, exact: for all 32 records the network on `input` gives `logits`; quantising
// `logmel` gives `input`; and the three constant inputs in KAT.md give their logits.
// Also required: no heap allocation inside the inference calls (operator new is counted).
// With a clips dir: the three test clips are the KAT's own source mixes, so our front end
// runs on them and its log-mel is compared with the KAT's (close, not exact: target
// 1e-3), and the whole audio-to-logits path is reported per clip.
// Prints counts and differences only; no timing figures (QNX licence 4.6(i)).
#include "classifier/sirennet.hpp"
#include "common/wav.h"
#include "../host/kat_constants.hpp"

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <new>
#include <string_view>
#include <vector>

namespace {

std::size_t g_allocs = 0;

void* counted(std::size_t size) {
  ++g_allocs;
  if (void* p = std::malloc(size == 0 ? 1 : size)) return p;
  throw std::bad_alloc();
}

} // namespace

void* operator new(std::size_t size) { return counted(size); }
void* operator new[](std::size_t size) { return counted(size); }
void operator delete(void* p) noexcept { std::free(p); }
void operator delete[](void* p) noexcept { std::free(p); }
void operator delete(void* p, std::size_t) noexcept { std::free(p); }
void operator delete[](void* p, std::size_t) noexcept { std::free(p); }

namespace {

namespace pc = po::classifier;
namespace nm = pullover::model;

constexpr std::size_t kHeader = 32;
constexpr std::size_t kRecords = 32;
constexpr std::size_t kLogmelBytes = nm::kFrames * nm::kMels * 4;
constexpr std::size_t kInputBytes = nm::kFrames * nm::kMels;
constexpr std::size_t kRecordBytes = kLogmelBytes + kInputBytes + 2 + 2;
constexpr std::size_t kFileBytes = kHeader + kRecords * kRecordBytes;
constexpr double kLogmelTarget = 1e-3;  // KAT.md item 3: "about 1e-3"

unsigned char g_kat[kFileBytes];
pc::Net g_net;
pc::FrontEnd g_fe;
pc::LogMelFrame g_frames[kRecords][nm::kFrames];
const pc::LogMelFrame* g_order[nm::kFrames];
pc::Input g_input;
pc::Logits g_out;

std::uint32_t u32(const unsigned char* p) { return po::wav::u32(p); }

const unsigned char* record(std::size_t i) { return g_kat + kHeader + i * kRecordBytes; }

void load_logmel(std::size_t i, pc::LogMelFrame* frames) {
  const unsigned char* r = record(i);
  for (int f = 0; f < nm::kFrames; ++f) std::memcpy(frames[f].data(), r + f * nm::kMels * 4, nm::kMels * 4);
}

bool same(const pc::Logits& a, const signed char* b) { return a[0] == b[0] && a[1] == b[1]; }

// The pushed test clips and the KAT records cut from them (KAT.md, "Records").
struct Clip {
  const char* file;
  std::size_t rec;
  int window;
};
constexpr Clip kClips[] = {
    {"siren.wav", 0, 1},    // siren_alone__sound_668.wav
    {"traffic.wav", 17, 3}, // traffic_alone__sound_650.wav
    {"song.wav", 19, 2},    // song_alone__late-drive_take2_seg05.wav
};

int run_clips(const char* dir) {
  int bad = 0;
  std::vector<std::int16_t> pcm;
  static pc::LogMelFrame frames[nm::kFrames];
  for (const Clip& c : kClips) {
    char path[512];
    std::snprintf(path, sizeof path, "%s/%s", dir, c.file);
    if (const char* err = po::wav::load(path, pcm, po::wav::kClipMaxBytes)) {
      std::printf("clip %s: %s\n", c.file, err);
      ++bad;
      continue;
    }
    const std::size_t first = static_cast<std::size_t>(c.window) * 16;
    if (pcm.size() < (first + nm::kFrames - 1) * 512 + 1024) {
      std::printf("clip %s: too short (%zu samples)\n", c.file, pcm.size());
      ++bad;
      continue;
    }
    const std::size_t before = g_allocs;
    for (int f = 0; f < nm::kFrames; ++f) g_fe.frame(pcm.data() + (first + f) * 512, frames[f]);
    load_logmel(c.rec, g_frames[0]);
    double maxd = 0;
    int over = 0;
    for (int f = 0; f < nm::kFrames; ++f) {
      for (int b = 0; b < nm::kMels; ++b) {
        const double d = std::fabs(double{frames[f][b]} - double{g_frames[0][f][b]});
        if (d > maxd) maxd = d;
        if (d > kLogmelTarget) ++over;
      }
    }
    for (int f = 0; f < nm::kFrames; ++f) g_order[f] = &frames[f];
    pc::quantize(g_order, g_input);
    const unsigned char* r = record(c.rec);
    int qdiff = 0;
    for (std::size_t k = 0; k < kInputBytes; ++k) qdiff += g_input[k] != static_cast<std::int8_t>(r[kLogmelBytes + k]);
    g_net.forward(g_input, g_out);
    const auto* want = reinterpret_cast<const signed char*>(r + kLogmelBytes + kInputBytes);
    const std::size_t allocs = g_allocs - before;
    std::printf("clip %s window %d (KAT #%zu): logmel max_abs_diff=%.3g values_over_1e-3=%d of %d; "
                "int8 input differs in %d of %zu; logits %d %d (KAT %d %d)%s; allocations=%zu\n",
                c.file, c.window, c.rec, maxd, over, nm::kFrames * nm::kMels, qdiff, kInputBytes, g_out[0], g_out[1],
                want[0], want[1], same(g_out, want) ? " same" : " differ", allocs);
    if (maxd > kLogmelTarget || allocs != 0) ++bad;
  }
  return bad;
}

} // namespace

int main(int argc, char** argv) {
  if (argc < 2) {
    std::fprintf(stderr, "usage: po_kat <kat.bin> [<clips dir>]\n");
    return 2;
  }
  std::FILE* f = std::fopen(argv[1], "rb");
  if (!f) {
    std::printf("cannot open %s\n", argv[1]);
    return 2;
  }
  const std::size_t got = std::fread(g_kat, 1, kFileBytes, f);
  const bool extra = std::fgetc(f) != EOF;
  std::fclose(f);
  if (got != kFileBytes || extra || std::memcmp(g_kat, "POKAT001", 8) != 0 || u32(g_kat + 8) != 1 ||
      u32(g_kat + 12) != kRecords || u32(g_kat + 16) != nm::kFrames || u32(g_kat + 20) != nm::kMels ||
      u32(g_kat + 24) != nm::kClasses || u32(g_kat + 28) != kRecordBytes) {
    std::printf("kat.bin: wrong size or header (read %zu bytes)\n", got);
    return 2;
  }
  std::printf("model %s, kat.bin %zu bytes, %zu records\n", nm::kModelId, kFileBytes, kRecords);

  for (std::size_t i = 0; i < kRecords; ++i) load_logmel(i, g_frames[i]);
  // Positive control: the counter must see an allocation, or "0 allocations" means nothing.
  void* (*volatile probe)(std::size_t) = ::operator new;
  void (*volatile release)(void*) noexcept = ::operator delete;
  const std::size_t probe_before = g_allocs;
  release(probe(8));
  if (g_allocs != probe_before + 1) {
    std::printf("allocation counter does not count (control failed)\n");
    return 2;
  }
  const std::size_t before = g_allocs;
  int logits_ok = 0, input_ok = 0, chain_ok = 0;
  for (std::size_t i = 0; i < kRecords; ++i) {
    const unsigned char* r = record(i);
    const auto* want = reinterpret_cast<const signed char*>(r + kLogmelBytes + kInputBytes);
    std::memcpy(g_input.data(), r + kLogmelBytes, kInputBytes);
    g_net.forward(g_input, g_out);
    const bool lok = same(g_out, want);
    const int got0 = g_out[0], got1 = g_out[1];
    for (int k = 0; k < nm::kFrames; ++k) g_order[k] = &g_frames[i][k];
    pc::quantize(g_order, g_input);
    const bool qok = std::memcmp(g_input.data(), r + kLogmelBytes, kInputBytes) == 0;
    g_net.forward(g_input, g_out);
    const bool cok = same(g_out, want);
    logits_ok += lok;
    input_ok += qok;
    chain_ok += cok;
    std::printf("#%02zu label=%u want %4d %4d got %4d %4d margin=%d siren=%d logits=%s input=%s\n", i,
                unsigned{r[kRecordBytes - 2]}, want[0], want[1], got0, got1, got1 - got0,
                got1 - got0 > nm::kSirenMarginThreshold, lok ? "EXACT" : "DIFF", qok ? "EXACT" : "DIFF");
  }
  static_assert(std::string_view(nm::kModelId) == pullover::kat::kModelId);
  int const_ok = 0;
  for (const auto& [value, l0, l1] : pullover::kat::kConstants) {
    g_input.fill(static_cast<std::int8_t>(value));
    g_net.forward(g_input, g_out);
    const bool ok = g_out[0] == l0 && g_out[1] == l1;
    const_ok += ok;
    std::printf("constant input %d: want %d %d got %d %d %s\n", value, l0, l1, g_out[0], g_out[1],
                ok ? "EXACT" : "DIFF");
  }
  const std::size_t allocs = g_allocs - before;
  std::printf("KAT logits %d/32 exact; input quantisation %d/32 exact; logmel->logits %d/32 exact; "
              "constant inputs %d/3; allocations during inference %zu\n",
              logits_ok, input_ok, chain_ok, const_ok, allocs);
  int clip_bad = 0;
  if (argc > 2) clip_bad = run_clips(argv[2]);
  const bool pass = logits_ok == 32 && input_ok == 32 && chain_ok == 32 && const_ok == 3 && allocs == 0 && clip_bad == 0;
  std::printf("KAT verdict logits=%d/32 input=%d/32 const=%d/3 allocs=%zu clips_bad=%d rc=%d\n", logits_ok, input_ok,
              const_ok, allocs, clip_bad, pass ? 0 : 1);
  return pass ? 0 : 1;
}
