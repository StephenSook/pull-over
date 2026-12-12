#include "check.hpp"
#include "signals.hpp"
#include "core/nlms.hpp"
#include "core/state.hpp"
#include "core/trend.hpp"

#include <new>

namespace {
std::size_t calls = 0;

void* allocate(std::size_t size) {
  ++calls;
  if (void* ptr = std::malloc(size == 0 ? 1 : size)) {
    return ptr;
  }
  throw std::bad_alloc();
}

void* allocate_aligned(std::size_t size, std::align_val_t alignment) {
  ++calls;
  void* result = nullptr;
  if (posix_memalign(&result, static_cast<std::size_t>(alignment), size == 0 ? 1 : size) == 0) {
    return result;
  }
  throw std::bad_alloc();
}
} // namespace

void* operator new(std::size_t size) { return allocate(size); }
void* operator new[](std::size_t size) { return allocate(size); }
void* operator new(std::size_t size, std::align_val_t alignment) { return allocate_aligned(size, alignment); }
void* operator new[](std::size_t size, std::align_val_t alignment) { return allocate_aligned(size, alignment); }
void operator delete(void* ptr) noexcept { std::free(ptr); }
void operator delete[](void* ptr) noexcept { std::free(ptr); }
void operator delete(void* ptr, std::size_t) noexcept { std::free(ptr); }
void operator delete[](void* ptr, std::size_t) noexcept { std::free(ptr); }
void operator delete(void* ptr, std::align_val_t) noexcept { std::free(ptr); }
void operator delete[](void* ptr, std::align_val_t) noexcept { std::free(ptr); }
void operator delete(void* ptr, std::size_t, std::align_val_t) noexcept { std::free(ptr); }
void operator delete[](void* ptr, std::size_t, std::align_val_t) noexcept { std::free(ptr); }

int main() {
  using namespace po::core;
  using namespace po::test;
  ResidualGate gate;
  AlertMemory alert;
  TrendEstimator trend;
  Trend shown = Trend::UNKNOWN;
  Siren signal{Shape::Sweep, 0.25, 620, 1500, 0.2};
  void* (*volatile probe)(std::size_t) = ::operator new;
  void (*volatile release)(void*) noexcept = ::operator delete;
  const auto before_probe = calls;
  release(probe(8));
  REQUIRE(calls == before_probe + 1);
  const auto before = calls;
  // 200 blocks: long enough for the reference delay search to run (DelayFinder) as well.
  for (std::uint64_t seq = 0; seq < 200; ++seq) {
    auto mic = new_block(seq);
    auto reference = new_block(seq);
    for (std::size_t i = 0; i < kBlockSamples; ++i) {
      reference.samples[i] = pcm(0.07 * chord(seq * kBlockSamples + i));
      mic.samples[i] = pcm(reference.samples[i] / kPcmFullScale + signal.next());
    }
    const auto gated = gate.process(mic, seq >= 25 && seq < 30 ? nullptr : &reference);
    alert = step(alert, &mic, mic.stamp_ns, {gated.features.candidate, gated.candidate_from_cabin, true, gated.judged, gated.removing});
    shown = trend.update(seq, gated.features, alert.state);
  }
  CHECK(calls == before);
  CHECK(alert.state == AlertState::SIREN);
  CHECK(shown != Trend::UNKNOWN);  // the trend ran its full path (a word shown), still with no allocation
  return result();
}
